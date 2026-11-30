/**
 * Local encryption (HYBRID_ARCHITECTURE 5.1).
 *
 * - A random 256-bit data key (DEK) is made once per user per device.
 * - The DEK is wrapped (AES-GCM) with a key-encryption key (KEK) derived from the user's password
 *   and a random per-device salt with PBKDF2-SHA-256 (D-105). Only the wrapped DEK is stored.
 * - Once unwrapped, the DEK is a NON-EXTRACTABLE CryptoKey held in memory only (see vault.ts).
 * - Every record is encrypted on its own with a fresh random IV. The user id, record type and
 *   record id are bound in as authenticated data, so a ciphertext copied to another record or
 *   another user fails to decrypt.
 * - Nothing here ever sends a key or a password anywhere.
 */

export const PBKDF2_ITERATIONS = 600_000 // OWASP 2023 guidance for PBKDF2-HMAC-SHA-256

const enc = new TextEncoder()
const dec = new TextDecoder()

export interface Sealed {
  iv: ArrayBuffer
  data: ArrayBuffer
}

export interface WrappedKey {
  salt: ArrayBuffer
  iterations: number
  iv: ArrayBuffer
  wrapped: ArrayBuffer
}

function randomBytes(length: number): ArrayBuffer {
  const bytes = new Uint8Array(length)
  crypto.getRandomValues(bytes)
  return bytes.buffer
}

export async function deriveKek(
  password: string,
  salt: ArrayBuffer,
  iterations: number,
): Promise<CryptoKey> {
  const material = await crypto.subtle.importKey('raw', enc.encode(password), 'PBKDF2', false, [
    'deriveKey',
  ])
  return crypto.subtle.deriveKey(
    { name: 'PBKDF2', hash: 'SHA-256', salt, iterations },
    material,
    { name: 'AES-GCM', length: 256 },
    false,
    ['wrapKey', 'unwrapKey'],
  )
}

/** Make a new DEK and return it wrapped, together with the non-extractable working copy. */
export async function createWrappedDek(
  password: string,
  iterations = PBKDF2_ITERATIONS,
): Promise<{ wrapped: WrappedKey; dek: CryptoKey }> {
  const salt = randomBytes(16)
  const kek = await deriveKek(password, salt, iterations)
  // Extractable only for the instant it takes to wrap it; the copy kept is non-extractable.
  const temporary = await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, [
    'encrypt',
    'decrypt',
  ])
  const iv = randomBytes(12)
  const wrapped = await crypto.subtle.wrapKey('raw', temporary, kek, { name: 'AES-GCM', iv })
  const dek = await unwrapDek({ salt, iterations, iv, wrapped }, password)
  if (!dek) throw new Error('Could not set up local encryption.')
  return { wrapped: { salt, iterations, iv, wrapped }, dek }
}

/** Returns the working DEK, or null when the password is wrong (AES-GCM authentication fails). */
export async function unwrapDek(wrapped: WrappedKey, password: string): Promise<CryptoKey | null> {
  const kek = await deriveKek(password, wrapped.salt, wrapped.iterations)
  try {
    return await crypto.subtle.unwrapKey(
      'raw',
      wrapped.wrapped,
      kek,
      { name: 'AES-GCM', iv: wrapped.iv },
      { name: 'AES-GCM', length: 256 },
      false, // non-extractable
      ['encrypt', 'decrypt'],
    )
  } catch {
    return null
  }
}

/** Wrap the same DEK again under a new password (the old password was just proven). */
export async function rewrapDek(
  wrapped: WrappedKey,
  oldPassword: string,
  newPassword: string,
  iterations = wrapped.iterations,
): Promise<WrappedKey | null> {
  const oldKek = await deriveKek(oldPassword, wrapped.salt, wrapped.iterations)
  let extractable: CryptoKey
  try {
    extractable = await crypto.subtle.unwrapKey(
      'raw',
      wrapped.wrapped,
      oldKek,
      { name: 'AES-GCM', iv: wrapped.iv },
      { name: 'AES-GCM', length: 256 },
      true, // only for this instant, to wrap it under the new key
      ['encrypt', 'decrypt'],
    )
  } catch {
    return null
  }
  const salt = randomBytes(16)
  const iv = randomBytes(12)
  const newKek = await deriveKek(newPassword, salt, iterations)
  const next = await crypto.subtle.wrapKey('raw', extractable, newKek, { name: 'AES-GCM', iv })
  return { salt, iterations, iv, wrapped: next }
}

function aad(userId: string, type: string, id: string): ArrayBuffer {
  return enc.encode(`${userId}|${type}|${id}`).buffer as ArrayBuffer
}

export async function seal(
  dek: CryptoKey,
  userId: string,
  type: string,
  id: string,
  value: unknown,
): Promise<Sealed> {
  const iv = randomBytes(12)
  const data = await crypto.subtle.encrypt(
    { name: 'AES-GCM', iv, additionalData: aad(userId, type, id) },
    dek,
    enc.encode(JSON.stringify(value)),
  )
  return { iv, data }
}

/** Returns null when the ciphertext does not belong here or has been altered. */
export async function open<T>(
  dek: CryptoKey,
  userId: string,
  type: string,
  id: string,
  sealed: Sealed,
): Promise<T | null> {
  try {
    const plain = await crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: sealed.iv, additionalData: aad(userId, type, id) },
      dek,
      sealed.data,
    )
    return JSON.parse(dec.decode(plain)) as T
  } catch {
    return null
  }
}

export function newId(): string {
  return crypto.randomUUID()
}
