/**
 * The local repository: reads and writes go through the vault's key, never around it.
 * Whatever the UI shows while offline comes from here; whatever it changes goes to the outbox
 * with a mutation id and a client-made UUID, and is sent by sync.ts.
 */

import { newId, open, seal } from './crypto'
import { tx, wrap, type KvRow, type OutboxRow, type RecordRow } from './db'
import * as vault from './vault'

const recordKey = (user: string, type: string, id: string) => `${user}|${type}|${id}`

export interface LocalRecord<T = Record<string, unknown>> {
  type: string
  id: string
  version: number
  data: T
  pending: boolean // a change of mine is waiting to be sent
  base: { version: number; data: unknown } | null
}

interface Stored {
  version: number
  data: unknown
  pending: boolean
  /** What the server last sent, kept while I have unsent edits so a discard can restore it. */
  base?: { version: number; data: unknown } | null
}

export async function putRecord(
  type: string,
  id: string,
  version: number,
  data: unknown,
  pending = false,
  base: { version: number; data: unknown } | null = null,
): Promise<void> {
  const user = vault.userId()
  const sealed = await seal(vault.key(), user, type, id, {
    version,
    data,
    pending,
    base,
  } as Stored)
  const row: RecordRow = { key: recordKey(user, type, id), userId: user, type, id, ...sealed }
  await tx(['records'], 'readwrite', (s) => wrap(s.records.put(row)))
}

async function openRecord(row: RecordRow): Promise<LocalRecord | null> {
  const stored = await open<Stored>(vault.key(), row.userId, row.type, row.id, row)
  if (!stored) return null
  return {
    type: row.type,
    id: row.id,
    version: stored.version,
    data: stored.data as Record<string, unknown>,
    pending: stored.pending,
    base: stored.base ?? null,
  }
}

export async function getRecord(type: string, id: string): Promise<LocalRecord | null> {
  const user = vault.userId()
  const row = await tx(
    ['records'],
    'readonly',
    (s) => wrap(s.records.get(recordKey(user, type, id))) as Promise<RecordRow | undefined>,
  )
  return row ? openRecord(row) : null
}

export async function listRecords(type: string): Promise<LocalRecord[]> {
  const user = vault.userId()
  const rows = await tx(
    ['records'],
    'readonly',
    (s) => wrap(s.records.index('byUserType').getAll([user, type])) as Promise<RecordRow[]>,
  )
  const opened = await Promise.all(rows.map(openRecord))
  return opened.filter((r): r is LocalRecord => r !== null)
}

export async function deleteRecord(type: string, id: string): Promise<void> {
  const user = vault.userId()
  await tx(['records'], 'readwrite', (s) => wrap(s.records.delete(recordKey(user, type, id))))
}

export async function deleteSyncedOfType(type: string): Promise<void> {
  // Used on a fresh snapshot: forget what the server previously sent, keep my pending work.
  for (const record of await listRecords(type)) {
    if (!record.pending) await deleteRecord(type, record.id)
  }
}

// --- key-value (sync cursor, history, issues) --------------------------------------------

export async function kvGet<T>(name: string): Promise<T | null> {
  const user = vault.userId()
  const row = await tx(
    ['kv'],
    'readonly',
    (s) => wrap(s.kv.get(`${user}|${name}`)) as Promise<KvRow | undefined>,
  )
  return row ? open<T>(vault.key(), user, 'kv', name, row) : null
}

export async function kvSet(name: string, value: unknown): Promise<void> {
  const user = vault.userId()
  const sealed = await seal(vault.key(), user, 'kv', name, value)
  const row: KvRow = { key: `${user}|${name}`, userId: user, name, ...sealed }
  await tx(['kv'], 'readwrite', (s) => wrap(s.kv.put(row)))
}

// --- outbox ------------------------------------------------------------------------------

export type MutationState = 'PENDING' | 'REJECTED' | 'REQUIRES_ONLINE' | 'CONFLICT' | 'QUARANTINED'

export interface QueuedMutation {
  seq: number
  mutationId: string
  entityType: string
  entityId: string
  operation: 'CREATE' | 'UPDATE' | 'ARCHIVE'
  baseVersion: number | null
  changedFields: Record<string, unknown>
  clientCreatedAt: string
  state: MutationState
  reason: string
  conflictId: string | null
}

type OutboxBody = Omit<QueuedMutation, 'seq' | 'mutationId' | 'entityType' | 'entityId'>

async function sealOutbox(m: Omit<QueuedMutation, 'seq'>): Promise<Omit<OutboxRow, 'seq'>> {
  const user = vault.userId()
  const body: OutboxBody = {
    operation: m.operation,
    baseVersion: m.baseVersion,
    changedFields: m.changedFields,
    clientCreatedAt: m.clientCreatedAt,
    state: m.state,
    reason: m.reason,
    conflictId: m.conflictId,
  }
  const sealed = await seal(vault.key(), user, 'outbox', m.mutationId, body)
  return {
    userId: user,
    mutationId: m.mutationId,
    entityType: m.entityType,
    entityId: m.entityId,
    ...sealed,
  }
}

async function openOutbox(row: OutboxRow): Promise<QueuedMutation | null> {
  const body = await open<OutboxBody>(vault.key(), row.userId, 'outbox', row.mutationId, row)
  if (!body) return null
  return {
    seq: row.seq as number,
    mutationId: row.mutationId,
    entityType: row.entityType,
    entityId: row.entityId,
    ...body,
  }
}

export async function listOutbox(): Promise<QueuedMutation[]> {
  const user = vault.userId()
  const rows = await tx(
    ['outbox'],
    'readonly',
    (s) => wrap(s.outbox.index('byUser').getAll(user)) as Promise<OutboxRow[]>,
  )
  const opened = await Promise.all(rows.map(openOutbox))
  return opened.filter((m): m is QueuedMutation => m !== null).sort((a, b) => a.seq - b.seq)
}

export async function addMutation(
  m: Omit<
    QueuedMutation,
    'seq' | 'mutationId' | 'state' | 'reason' | 'conflictId' | 'clientCreatedAt'
  >,
): Promise<QueuedMutation> {
  const full = {
    ...m,
    mutationId: newId(),
    state: 'PENDING' as MutationState,
    reason: '',
    conflictId: null,
    clientCreatedAt: new Date().toISOString(),
  }
  const row = await sealOutbox(full)
  const seq = await tx(['outbox'], 'readwrite', (s) => wrap(s.outbox.add(row)))
  return { ...full, seq: seq as number }
}

export async function updateMutation(m: QueuedMutation): Promise<void> {
  const row = { ...(await sealOutbox(m)), seq: m.seq }
  await tx(['outbox'], 'readwrite', (s) => wrap(s.outbox.put(row)))
}

export async function removeMutation(seq: number): Promise<void> {
  await tx(['outbox'], 'readwrite', (s) => wrap(s.outbox.delete(seq)))
}

export async function pendingCount(): Promise<number> {
  return (await listOutbox()).filter((m) => m.state === 'PENDING').length
}

/** True while any unsent or unresolved change of mine concerns this record. */
export async function hasOutstanding(entityId: string): Promise<boolean> {
  return (await listOutbox()).some((m) => m.entityId === entityId)
}
