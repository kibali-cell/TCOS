/**
 * The device's proof-of-possession key (Slice 8).
 *
 * An ECDSA P-256 key pair is generated with Web Crypto as NON-EXTRACTABLE: the private key can
 * sign but can never be read out, even by this page's own code. Only the public half is sent to
 * the server. The CryptoKey object itself is kept in IndexedDB (structured clone keeps it
 * non-extractable). It carries no institutional data; the encrypted data store arrives in Slice 10.
 */

const DB = 'tcos-device'
const STORE = 'key'
const SLOT = 'device'

export interface StoredDeviceKey {
  deviceId?: string
  privateKey: CryptoKey
  publicKey: string
}

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1)
    request.onupgradeneeded = () => request.result.createObjectStore(STORE)
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

async function run<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>) {
  const db = await open()
  try {
    return await new Promise<T>((resolve, reject) => {
      const request = fn(db.transaction(STORE, mode).objectStore(STORE))
      request.onsuccess = () => resolve(request.result)
      request.onerror = () => reject(request.error)
    })
  } finally {
    db.close()
  }
}

export function toBase64(bytes: ArrayBuffer | Uint8Array): string {
  const view = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes)
  let text = ''
  view.forEach((byte) => (text += String.fromCharCode(byte)))
  return btoa(text)
}

export async function loadDeviceKey(): Promise<StoredDeviceKey | null> {
  try {
    return ((await run('readonly', (s) => s.get(SLOT))) as StoredDeviceKey | undefined) ?? null
  } catch {
    return null
  }
}

export async function createDeviceKey(): Promise<StoredDeviceKey> {
  const pair = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, [
    'sign',
    'verify',
  ])
  const spki = await crypto.subtle.exportKey('spki', pair.publicKey)
  return { privateKey: pair.privateKey, publicKey: toBase64(spki) }
}

export async function saveDeviceKey(key: StoredDeviceKey): Promise<void> {
  await run('readwrite', (s) => s.put(key, SLOT))
}

/** Remove the key (a wipe instruction, or a revoked device). */
export async function clearDeviceKey(): Promise<void> {
  try {
    await run('readwrite', (s) => s.delete(SLOT))
  } catch {
    // Nothing to clear.
  }
}

export async function sign(key: StoredDeviceKey, message: string): Promise<string> {
  const signature = await crypto.subtle.sign(
    { name: 'ECDSA', hash: 'SHA-256' },
    key.privateKey,
    new TextEncoder().encode(message),
  )
  return toBase64(signature) // raw r||s, the format the server expects
}

export function normaliseCode(code: string): string {
  return code.toUpperCase().replace(/[^A-Z0-9]/g, '')
}

export function checkinMessage(deviceId: string, nonce: string): string {
  return `tcos-device-proof:${deviceId}:${nonce}`
}
