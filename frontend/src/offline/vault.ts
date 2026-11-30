/**
 * The vault: who can read the local data right now.
 *
 * The data key exists in memory only, as a non-extractable key, while the vault is unlocked.
 * Locking (inactivity, sign-out, a lease that ran out) simply drops it. These rules run in the
 * browser, so a tampered client could ignore them; they reduce risk, they are not a guarantee
 * (HYBRID_ARCHITECTURE 5.5).
 */

import { PBKDF2_ITERATIONS, createWrappedDek, rewrapDek, unwrapDek } from './crypto'
import { getVault, listVaults, putVault, wipeAll, wipeUser, type VaultRow } from './db'

export interface VaultConfig {
  maxFailures: number // wipe after this many wrong passwords in a row
  iterations: number
  now: () => number
}

const config: VaultConfig = {
  maxFailures: 10,
  iterations: PBKDF2_ITERATIONS,
  now: () => Date.now(),
}

/** For tests and administrators' settings; never loosened by the page itself. */
export function configureVault(change: Partial<VaultConfig>): void {
  Object.assign(config, change)
}

export class LockedError extends Error {
  constructor() {
    super('The local data is locked.')
    this.name = 'LockedError'
  }
}

export type VaultStatus = 'none' | 'locked' | 'unlocked'

interface Snapshot {
  status: VaultStatus
  userId: string | null
  failures: number
  lockedUntil: number
}

let dek: CryptoKey | null = null
let currentUser: string | null = null
let timer: ReturnType<typeof setTimeout> | null = null
let lockAfterMs = 300_000
let snapshot: Snapshot = { status: 'none', userId: null, failures: 0, lockedUntil: 0 }
const listeners = new Set<() => void>()

function publish(next: Partial<Snapshot>): void {
  snapshot = { ...snapshot, ...next }
  listeners.forEach((listener) => listener())
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function getSnapshot(): Snapshot {
  return snapshot
}

export function key(): CryptoKey {
  if (!dek) throw new LockedError()
  return dek
}

export function userId(): string {
  if (!currentUser || !dek) throw new LockedError()
  return currentUser
}

export function isUnlocked(): boolean {
  return dek !== null
}

function startTimer(): void {
  if (timer) clearTimeout(timer)
  timer = null
  if (!dek) return
  timer = setTimeout(() => lock(), lockAfterMs)
}

/** Any sign of the person using the app keeps it unlocked a little longer. */
export function touch(): void {
  if (dek) startTimer()
}

export function lock(): void {
  dek = null
  if (timer) clearTimeout(timer)
  timer = null
  publish({ status: currentUser ? 'locked' : 'none' })
}

function open(user: string, key: CryptoKey, row: VaultRow): void {
  dek = key
  currentUser = user
  lockAfterMs = Math.max(row.lockAfterSeconds, 30) * 1000
  startTimer()
  publish({ status: 'unlocked', userId: user, failures: 0, lockedUntil: 0 })
}

/** On start: is there local data on this device, and whose? */
export async function discover(): Promise<{ userId: string; row: VaultRow } | null> {
  const rows = await listVaults()
  if (rows.length === 0) {
    currentUser = null
    publish({ status: 'none', userId: null })
    return null
  }
  const row = rows[0]
  currentUser = row.userId
  if (!dek) publish({ status: 'locked', userId: row.userId, failures: row.failures })
  return { userId: row.userId, row }
}

export type SetupResult = 'created' | 'unlocked' | 'replaced'

/**
 * After a successful ONLINE sign-in (the server just accepted the password). Creates the
 * vault the first time; later it unlocks. If the stored key cannot be opened with this
 * password (it was changed elsewhere), the old local data is unreadable: it is erased and a
 * fresh vault is made, and the caller is told so it can warn the person.
 */
export async function setup(
  user: string,
  deviceId: string,
  password: string,
  lockAfterSeconds: number,
  leaseExpiresAt: number | null = null,
): Promise<SetupResult> {
  const existing = await getVault(user)
  if (existing && existing.deviceId === deviceId) {
    const opened = await unwrapDek(existing.wrapped, password)
    if (opened) {
      const row = {
        ...existing,
        failures: 0,
        lockedUntil: 0,
        lockAfterSeconds,
        leaseExpiresAt: leaseExpiresAt ?? existing.leaseExpiresAt,
      }
      await putVault(row)
      open(user, opened, row)
      return 'unlocked'
    }
  }
  if (existing) await wipeAll() // someone else's data, another device's, or an unreadable key
  const { wrapped, dek: fresh } = await createWrappedDek(password, config.iterations)
  const row: VaultRow = {
    userId: user,
    deviceId,
    wrapped,
    failures: 0,
    lockedUntil: 0,
    leaseExpiresAt,
    lockAfterSeconds,
    createdAt: config.now(),
  }
  await putVault(row)
  open(user, fresh, row)
  // Ask the browser not to evict this data (iPhone Safari may anyway; see D-105).
  try {
    await navigator.storage?.persist?.()
  } catch {
    // Not available; the sync warnings cover this.
  }
  return existing ? 'replaced' : 'created'
}

export type UnlockResult =
  | { ok: true }
  | { ok: false; reason: 'wrong'; failures: number; waitMs: number; wiped: false }
  | { ok: false; reason: 'wiped' }
  | { ok: false; reason: 'throttled'; waitMs: number }
  | { ok: false; reason: 'lease_expired' }
  | { ok: false; reason: 'none' }

/** 0 for the first two wrong passwords, then 1 s, 2 s, 4 s ... up to a minute. */
export function delayAfter(failures: number): number {
  if (failures < 3) return 0
  return Math.min(2 ** (failures - 3) * 1000, 60_000)
}

export async function unlock(user: string, password: string): Promise<UnlockResult> {
  const row = await getVault(user)
  if (!row) return { ok: false, reason: 'none' }
  if (row.leaseExpiresAt !== null && config.now() > row.leaseExpiresAt) {
    await wipeAll()
    lock()
    currentUser = null
    publish({ status: 'none', userId: null })
    return { ok: false, reason: 'lease_expired' }
  }
  if (config.now() < row.lockedUntil) {
    return { ok: false, reason: 'throttled', waitMs: row.lockedUntil - config.now() }
  }
  const opened = await unwrapDek(row.wrapped, password)
  if (opened) {
    const next = { ...row, failures: 0, lockedUntil: 0 }
    await putVault(next)
    open(user, opened, next)
    return { ok: true }
  }
  const failures = row.failures + 1
  if (failures >= config.maxFailures) {
    await wipeAll()
    lock()
    currentUser = null
    publish({ status: 'none', userId: null })
    return { ok: false, reason: 'wiped' }
  }
  const waitMs = delayAfter(failures)
  await putVault({ ...row, failures, lockedUntil: config.now() + waitMs })
  publish({ failures, lockedUntil: config.now() + waitMs })
  return { ok: false, reason: 'wrong', failures, waitMs, wiped: false }
}

export async function setLease(user: string, leaseExpiresAt: number | null): Promise<void> {
  const row = await getVault(user)
  if (row) await putVault({ ...row, leaseExpiresAt })
}

/** True if this device's offline period has run out. Erases everything when it has. */
export async function enforceLease(): Promise<boolean> {
  const rows = await listVaults()
  const expired = rows.some((r) => r.leaseExpiresAt !== null && config.now() > r.leaseExpiresAt)
  if (!expired) return false
  await eraseEverything()
  return true
}

export async function eraseEverything(): Promise<void> {
  await wipeAll()
  dek = null
  currentUser = null
  if (timer) clearTimeout(timer)
  timer = null
  publish({ status: 'none', userId: null, failures: 0, lockedUntil: 0 })
}

export async function eraseUser(user: string): Promise<void> {
  await wipeUser(user)
  if (currentUser === user) {
    dek = null
    currentUser = null
    if (timer) clearTimeout(timer)
    timer = null
    publish({ status: 'none', userId: null })
  }
}

/** The password changed online: keep the same data key under the new password. */
export async function changePassword(
  user: string,
  oldPassword: string,
  newPassword: string,
): Promise<boolean> {
  const row = await getVault(user)
  if (!row) return true
  const wrapped = await rewrapDek(row.wrapped, oldPassword, newPassword, config.iterations)
  if (!wrapped) return false
  await putVault({ ...row, wrapped })
  return true
}
