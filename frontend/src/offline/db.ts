/**
 * The local database (IndexedDB). Everything about people and records is sealed (crypto.ts)
 * before it is written. What is stored in the clear is only what cannot identify anyone or
 * reveal a record's content: the user's id, record type and id, the wrapped key, the salt, the
 * failed-unlock counter and the lease time.
 *
 * Stores:
 *   vault    one row per user: wrapped key, salt, counters, lease (no secrets in the clear)
 *   records  sealed copies of what the server sent, keyed userId|type|id
 *   outbox   sealed queued changes in the order they were made
 *   kv       sealed small values (sync cursor, history, issues), keyed userId|name
 */

import type { Sealed, WrappedKey } from './crypto'

const NAME = 'tcos-offline'

export interface VaultRow {
  userId: string
  deviceId: string
  wrapped: WrappedKey
  failures: number
  lockedUntil: number // epoch ms: no unlock attempt before this
  leaseExpiresAt: number | null // epoch ms
  lockAfterSeconds: number
  createdAt: number
}

export interface RecordRow extends Sealed {
  key: string // userId|type|id
  userId: string
  type: string
  id: string
}

export interface OutboxRow extends Sealed {
  seq?: number // auto-increment: the order the changes were made
  userId: string
  mutationId: string
  entityType: string
  entityId: string
}

export interface KvRow extends Sealed {
  key: string // userId|name
  userId: string
  name: string
}

export class StorageFullError extends Error {
  constructor() {
    super('There is not enough space on this device to save that.')
    this.name = 'StorageFullError'
  }
}

/** Migrations run in order from the stored version, never dropping rows (rule 4). */
type Migration = (db: IDBDatabase, tx: IDBTransaction) => void
const MIGRATIONS: Migration[] = [
  (db) => {
    db.createObjectStore('vault', { keyPath: 'userId' })
    const records = db.createObjectStore('records', { keyPath: 'key' })
    records.createIndex('byUserType', ['userId', 'type'])
    const outbox = db.createObjectStore('outbox', { keyPath: 'seq', autoIncrement: true })
    outbox.createIndex('byUser', 'userId')
    outbox.createIndex('byMutation', 'mutationId', { unique: true })
    db.createObjectStore('kv', { keyPath: 'key' })
  },
]

/** For tests of the upgrade path only: add a later migration, as a future release would. */
export function addMigrationForTest(migration: Migration): () => void {
  MIGRATIONS.push(migration)
  return () => {
    MIGRATIONS.pop()
  }
}

let opening: Promise<IDBDatabase> | null = null

function openDb(): Promise<IDBDatabase> {
  if (opening) return opening
  opening = new Promise((resolve, reject) => {
    const request = indexedDB.open(NAME, MIGRATIONS.length)
    request.onupgradeneeded = (event) => {
      const db = request.result
      const tx = request.transaction as IDBTransaction
      for (let v = event.oldVersion; v < MIGRATIONS.length; v++) MIGRATIONS[v](db, tx)
    }
    request.onsuccess = () => {
      const db = request.result
      db.onversionchange = () => {
        db.close()
        opening = null
      }
      resolve(db)
    }
    request.onerror = () => {
      opening = null
      reject(request.error)
    }
  })
  return opening
}

export async function closeDb(): Promise<void> {
  if (!opening) return
  const db = await opening
  db.close()
  opening = null
}

function asError(error: DOMException | null): Error {
  if (error && (error.name === 'QuotaExceededError' || error.code === 22)) {
    return new StorageFullError()
  }
  return error ?? new Error('The local database failed.')
}

export async function tx<T>(
  stores: string[],
  mode: IDBTransactionMode,
  work: (s: Record<string, IDBObjectStore>) => Promise<T> | T,
): Promise<T> {
  const db = await openDb()
  return new Promise<T>((resolve, reject) => {
    const transaction = db.transaction(stores, mode)
    const objects: Record<string, IDBObjectStore> = {}
    for (const name of stores) objects[name] = transaction.objectStore(name)
    let result: T
    transaction.oncomplete = () => resolve(result)
    transaction.onerror = () => reject(asError(transaction.error))
    transaction.onabort = () => reject(asError(transaction.error))
    const fail = (error: unknown) => {
      try {
        transaction.abort()
      } catch {
        // already finished
      }
      reject(error instanceof DOMException ? asError(error) : error)
    }
    let outcome: Promise<T>
    try {
      outcome = Promise.resolve(work(objects))
    } catch (error) {
      fail(error)
      return
    }
    outcome.then((value) => {
      result = value
    }, fail)
  })
}

export function wrap<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(asError(request.error))
  })
}

/** Erase everything on this device: every store, every row. */
export async function wipeAll(): Promise<void> {
  await tx(['vault', 'records', 'outbox', 'kv'], 'readwrite', async (s) => {
    await Promise.all(Object.values(s).map((store) => wrap(store.clear())))
  })
}

/** Erase one user's rows only. */
export async function wipeUser(userId: string): Promise<void> {
  await tx(['vault', 'records', 'outbox', 'kv'], 'readwrite', async (s) => {
    await wrap(s.vault.delete(userId))
    for (const [name, index] of [
      ['records', 'byUserType'],
      ['outbox', 'byUser'],
    ] as const) {
      const range = name === 'records' ? IDBKeyRange.bound([userId, ''], [userId, '￿']) : userId
      const keys = await wrap(s[name].index(index).getAllKeys(range))
      for (const key of keys) await wrap(s[name].delete(key))
    }
    const all = (await wrap(s.kv.getAll())) as KvRow[]
    for (const row of all) if (row.userId === userId) await wrap(s.kv.delete(row.key))
  })
}

export async function getVault(userId: string): Promise<VaultRow | undefined> {
  return tx(
    ['vault'],
    'readonly',
    (s) => wrap(s.vault.get(userId)) as Promise<VaultRow | undefined>,
  )
}

export async function putVault(row: VaultRow): Promise<void> {
  await tx(['vault'], 'readwrite', (s) => wrap(s.vault.put(row)))
}

export async function listVaults(): Promise<VaultRow[]> {
  return tx(['vault'], 'readonly', (s) => wrap(s.vault.getAll()) as Promise<VaultRow[]>)
}
