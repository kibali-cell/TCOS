/**
 * The sync engine (HYBRID_ARCHITECTURE 6). Pull, then push, then pull again to pick up the
 * versions the server gave. Safe to interrupt at any point: the cursor is saved only after a
 * page has been stored, a queued change leaves the outbox only after the server answered it,
 * and a resent change gets the same stored answer (mutation ids), so nothing is lost or doubled.
 *
 * Only one sync runs at a time across tabs (Web Locks). The server decides everything; this
 * file only carries the changes and applies what the server says.
 */

import { ApiError, api } from '../lib/api'
import { acknowledgeWipe } from '../lib/deviceLink'
import { clearDeviceKey } from '../lib/deviceKey'
import {
  deleteRecord,
  deleteSyncedOfType,
  getRecord,
  hasOutstanding,
  kvGet,
  kvSet,
  listOutbox,
  putRecord,
  removeMutation,
  updateMutation,
  type QueuedMutation,
} from './repo'
import * as vault from './vault'

export const PROTOCOL_VERSION = 1
export const APP_VERSION = '1.0'
const SYNCED_TYPES = [
  'organisation.Department',
  'organisation.Position',
  'organisation.StaffAssignment',
  'approvals.ApprovalRequest',
  'approvals.Notification',
]
const PAGE = 100
const PUSH_BATCH = 50
const HISTORY_KEEP = 50
const TIMER_MS = 60_000
const MAX_BACKOFF_MS = 5 * 60_000

export interface SyncRun {
  startedAt: string
  finishedAt: string
  reason: string
  received: number
  removed: number
  applied: number
  merged: number
  conflicts: number
  rejected: number
  requiresOnline: number
  quarantined: number
  error: string | null
}

export interface SyncStatus {
  online: boolean
  syncing: boolean
  pending: number
  issues: number
  lastSyncAt: string | null
  lastError: string | null
  wiped: boolean
  signInNeeded: boolean
  updateNeeded: boolean
  deviceBlocked: string | null
  storageFull: boolean
  backoffUntil: number
}

let status: SyncStatus = {
  online: typeof navigator === 'undefined' ? true : navigator.onLine,
  syncing: false,
  pending: 0,
  issues: 0,
  lastSyncAt: null,
  lastError: null,
  wiped: false,
  signInNeeded: false,
  updateNeeded: false,
  deviceBlocked: null,
  storageFull: false,
  backoffUntil: 0,
}
const listeners = new Set<() => void>()
let failures = 0

function set(change: Partial<SyncStatus>): void {
  status = { ...status, ...change }
  listeners.forEach((l) => l())
}

export function subscribeStatus(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}
export const getStatus = (): SyncStatus => status

export function resetStatus(): void {
  failures = 0
  set({
    syncing: false,
    pending: 0,
    issues: 0,
    lastSyncAt: null,
    lastError: null,
    wiped: false,
    signInNeeded: false,
    updateNeeded: false,
    deviceBlocked: null,
    storageFull: false,
    backoffUntil: 0,
  })
}

export async function refreshCounts(): Promise<void> {
  if (!vault.isUnlocked()) {
    set({ pending: 0, issues: 0 })
    return
  }
  const outbox = await listOutbox()
  set({
    pending: outbox.filter((m) => m.state === 'PENDING').length,
    issues: outbox.filter((m) => m.state !== 'PENDING').length,
  })
}

function blank(reason: string): SyncRun {
  return {
    startedAt: new Date().toISOString(),
    finishedAt: '',
    reason,
    received: 0,
    removed: 0,
    applied: 0,
    merged: 0,
    conflicts: 0,
    rejected: 0,
    requiresOnline: 0,
    quarantined: 0,
    error: null,
  }
}

interface PullAnswer {
  snapshot: boolean
  cursor: string
  has_more: boolean
  records: Array<{ entity_type: string; entity_id: string; version: number; data: unknown }>
  tombstones: Array<{ entity_type: string; entity_id: string }>
  purge: Array<{ entity_type: string; entity_id: string }>
  device: { lease_expires_at: string | null; lock_after_seconds: number }
}

async function pullAll(run: SyncRun): Promise<void> {
  let cursor = (await kvGet<string>('cursor')) ?? null
  for (;;) {
    const page = await api<PullAnswer>('/sync/pull/', {
      method: 'POST',
      body: { protocol_version: PROTOCOL_VERSION, cursor, limit: PAGE, app_version: APP_VERSION },
    })
    if (page.snapshot) {
      // The server is starting me afresh: forget what it sent before, keep my own pending work.
      for (const type of SYNCED_TYPES) await deleteSyncedOfType(type)
    }
    for (const item of page.records) {
      const existing = await getRecord(item.entity_type, item.entity_id)
      if (existing?.pending) continue // my unsent change stays on screen until the server rules on it
      await putRecord(item.entity_type, item.entity_id, item.version, item.data, false)
      run.received++
    }
    for (const item of [...page.tombstones, ...page.purge]) {
      await deleteRecord(item.entity_type, item.entity_id)
      run.removed++
    }
    cursor = page.cursor
    await kvSet('cursor', cursor)
    if (page.device?.lease_expires_at) {
      await vault.setLease(vault.userId(), Date.parse(page.device.lease_expires_at))
    }
    if (!page.has_more) return
  }
}

interface PushResult {
  mutation_id: string
  status: 'APPLIED' | 'MERGED' | 'CONFLICT' | 'REJECTED' | 'REQUIRES_ONLINE' | 'QUARANTINED'
  version: number | null
  reason: string
  conflict_id: string | null
}

async function settle(m: QueuedMutation, result: PushResult, run: SyncRun): Promise<void> {
  if (result.status === 'APPLIED' || result.status === 'MERGED') {
    if (result.status === 'APPLIED') run.applied++
    else run.merged++
    await removeMutation(m.seq)
    const record = await getRecord(m.entityType, m.entityId)
    if (record) {
      const outstanding = await hasOutstanding(m.entityId)
      const version = result.version ?? record.version
      const data = record.data as Record<string, unknown>
      // If a later queued change still concerns it, keep it marked; otherwise the next pull
      // brings the server's own copy.
      await putRecord(
        m.entityType,
        m.entityId,
        version,
        data,
        outstanding,
        outstanding ? record.base : null,
      )
    }
    return
  }
  if (result.status === 'CONFLICT') run.conflicts++
  else if (result.status === 'REJECTED') run.rejected++
  else if (result.status === 'REQUIRES_ONLINE') run.requiresOnline++
  else run.quarantined++
  await updateMutation({
    ...m,
    state: result.status,
    reason: result.reason,
    conflictId: result.conflict_id,
  })
}

async function pushAll(run: SyncRun): Promise<number> {
  let sent = 0
  for (;;) {
    const outbox = await listOutbox()
    const blocked = new Set(outbox.filter((m) => m.state !== 'PENDING').map((m) => m.entityId))
    const batch = outbox
      .filter((m) => m.state === 'PENDING' && !blocked.has(m.entityId))
      .slice(0, PUSH_BATCH)
    if (batch.length === 0) return sent
    const answer = await api<{
      results: PushResult[]
      device: { wipe: boolean; locked: boolean; can_sync: boolean; status: string }
    }>('/sync/push/', {
      method: 'POST',
      body: {
        protocol_version: PROTOCOL_VERSION,
        app_version: APP_VERSION,
        mutations: batch.map((m) => ({
          mutation_id: m.mutationId,
          entity_type: m.entityType,
          entity_id: m.entityId,
          operation: m.operation,
          base_version: m.baseVersion,
          changed_fields: m.changedFields,
          client_created_at: m.clientCreatedAt,
        })),
      },
    })
    for (const result of answer.results) {
      const m = batch.find((b) => b.mutationId === result.mutation_id)
      if (m) await settle(m, result, run)
    }
    sent += batch.length
    if (!answer.device.can_sync) {
      if (answer.device.wipe) await wipeDevice('This device was told to erase its data.')
      else set({ deviceBlocked: 'This device is suspended. Your changes are held for review.' })
      return sent
    }
    // Anything refused stays in the outbox as an issue and is not sent again. If the server
    // did not answer one of them, stop rather than ask forever.
    const answered = new Set(answer.results.map((r) => r.mutation_id))
    if (batch.some((m) => !answered.has(m.mutationId))) return sent
  }
}

/** A revoked or expired device: erase everything, tell the server, forget the device key. */
export async function wipeDevice(reason: string): Promise<void> {
  await vault.eraseEverything()
  await acknowledgeWipe()
  await clearDeviceKey()
  set({ wiped: true, lastError: reason, pending: 0, issues: 0 })
}

async function pushHistory(run: SyncRun): Promise<void> {
  if (!vault.isUnlocked()) return
  try {
    const history = (await kvGet<SyncRun[]>('history')) ?? []
    await kvSet('history', [run, ...history].slice(0, HISTORY_KEEP))
  } catch {
    // History is a convenience; a full disk must not hide the real result.
  }
}

export async function localHistory(): Promise<SyncRun[]> {
  return (await kvGet<SyncRun[]>('history')) ?? []
}

function classify(error: unknown, run: SyncRun): void {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      run.error = 'You need to sign in again before this device can synchronise.'
      set({ signInNeeded: true })
    } else if (error.status === 426) {
      run.error = 'This app is out of date. Reload it to update before synchronising.'
      set({ updateNeeded: true })
    } else if (error.status === 403 && error.code === 'device_blocked') {
      const details = (error.details ?? {}) as { wipe?: boolean }
      run.error = 'This device is not allowed to synchronise.'
      if (details.wipe) void wipeDevice('This device was told to erase its data.')
      else set({ deviceBlocked: 'This device is not allowed to synchronise.' })
    } else if (error.code === 'network_error') {
      run.error = 'Could not reach the server. Your changes are kept and will be sent later.'
      failures++
    } else if (error.status === 429 || error.status >= 500) {
      run.error = 'The server is busy. Trying again shortly.'
      failures++
    } else {
      run.error = error.message
      failures++
    }
    return
  }
  if (error instanceof Error && error.name === 'StorageFullError') {
    run.error = error.message
    set({ storageFull: true })
    return
  }
  if (error instanceof Error && error.name === 'LockedError') {
    run.error = 'Unlock the app to synchronise.'
    return
  }
  run.error = 'Something went wrong while synchronising.'
  failures++
}

let inTab = false

async function exclusive<T>(work: () => Promise<T>): Promise<T | null> {
  const locks = (navigator as Navigator & { locks?: LockManager }).locks
  if (locks) {
    return locks.request('tcos-sync', { ifAvailable: true }, async (lock) => {
      if (!lock) return null // another tab is already synchronising
      return work()
    })
  }
  if (inTab) return null
  inTab = true
  try {
    return await work()
  } finally {
    inTab = false
  }
}

export async function syncNow(reason = 'manual', { force = false } = {}): Promise<SyncRun | null> {
  if (!vault.isUnlocked() || status.wiped) return null
  if (!navigator.onLine) {
    set({ online: false })
    return null
  }
  if (!force && Date.now() < status.backoffUntil) return null
  return exclusive(async () => {
    const run = blank(reason)
    set({ syncing: true, online: true, updateNeeded: false, storageFull: false })
    try {
      await pullAll(run)
      const sent = await pushAll(run)
      if (sent > 0) await pullAll(run)
      failures = 0
      set({
        lastSyncAt: new Date().toISOString(),
        lastError: null,
        backoffUntil: 0,
        signInNeeded: false,
      })
    } catch (error) {
      classify(error, run)
      const wait = Math.min(2 ** Math.max(failures - 1, 0) * 2000, MAX_BACKOFF_MS)
      set({ lastError: run.error, backoffUntil: failures > 0 ? Date.now() + wait : 0 })
    } finally {
      run.finishedAt = new Date().toISOString()
      set({ syncing: false })
      await pushHistory(run)
      await refreshCounts().catch(() => undefined)
    }
    return run
  })
}

/** Sync on open, on regaining the connection, on a timer, and when the tab returns. */
export function startAutoSync(): () => void {
  const online = () => {
    set({ online: true })
    void syncNow('reconnected', { force: true })
  }
  const offline = () => set({ online: false })
  const visible = () => {
    if (document.visibilityState === 'visible') void syncNow('app opened')
  }
  window.addEventListener('online', online)
  window.addEventListener('offline', offline)
  document.addEventListener('visibilitychange', visible)
  const timer = setInterval(() => void syncNow('timer'), TIMER_MS)
  void syncNow('app opened')
  return () => {
    window.removeEventListener('online', online)
    window.removeEventListener('offline', offline)
    document.removeEventListener('visibilitychange', visible)
    clearInterval(timer)
  }
}

// --- conflicts and issues ---------------------------------------------------------------------

export interface ConflictView {
  id: string
  entity_type: string
  entity_id: string
  reason: string
  server_version: number
  server_snapshot: Record<string, unknown>
  proposed_changes: Record<string, unknown>
}

export async function openConflicts(): Promise<ConflictView[]> {
  const page = await api<{ results: ConflictView[] }>('/sync/conflicts/')
  return page.results
}

/** Put my local copy back to what the server last sent, and drop my change. */
async function revertLocal(m: QueuedMutation): Promise<void> {
  await removeMutation(m.seq)
  if (await hasOutstanding(m.entityId)) return
  const record = await getRecord(m.entityType, m.entityId)
  if (!record) return
  if (record.base)
    await putRecord(m.entityType, m.entityId, record.base.version, record.base.data, false)
  else await deleteRecord(m.entityType, m.entityId) // never reached the server
}

export async function discardMutation(m: QueuedMutation): Promise<void> {
  // Everything I queued after it for the same record is pointless once it is dropped.
  for (const later of (await listOutbox()).filter(
    (x) => x.entityId === m.entityId && x.seq > m.seq,
  )) {
    await removeMutation(later.seq)
  }
  await revertLocal(m)
  await refreshCounts()
}

export type Resolution = 'KEEP_SERVER' | 'APPLY_MINE' | 'EDIT'

export async function resolveConflict(
  m: QueuedMutation,
  resolution: Resolution,
  changes?: Record<string, unknown>,
): Promise<{ resolved: boolean; reason: string }> {
  if (!m.conflictId) return { resolved: false, reason: 'This change has no open conflict.' }
  const answer = await api<{ resolved: boolean; result: { reason: string } | null }>(
    `/sync/conflicts/${m.conflictId}/resolve/`,
    {
      method: 'POST',
      body: {
        resolution,
        mutation_id: crypto.randomUUID(),
        ...(resolution === 'EDIT' ? { changes } : {}),
      },
    },
  )
  if (answer.resolved) {
    await discardMutation(m)
    await refreshCounts()
    void syncNow('conflict resolved', { force: true })
    return { resolved: true, reason: '' }
  }
  return { resolved: false, reason: answer.result?.reason ?? 'The server did not accept that.' }
}
