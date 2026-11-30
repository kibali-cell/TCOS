import { useEffect, useState } from 'react'

import { api } from '../lib/api'
import { formatDateTime } from '../lib/format'
import { useSyncStatus, useVault } from './hooks'
import { localHistory, syncNow, type SyncRun } from './sync'

interface ServerEvent {
  id: number
  occurred_at: string
  direction: string
  sent: number
  purged: number
  applied: number
  merged: number
  conflicts: number
  rejected: number
  requires_online: number
  quarantined: number
  error_message: string
}

function summary(run: SyncRun): string {
  const parts = [
    run.received && `${run.received} received`,
    run.removed && `${run.removed} removed`,
    run.applied && `${run.applied} sent and accepted`,
    run.merged && `${run.merged} merged`,
    run.conflicts && `${run.conflicts} conflict${run.conflicts === 1 ? '' : 's'}`,
    run.rejected && `${run.rejected} refused`,
    run.requiresOnline && `${run.requiresOnline} must be done online`,
    run.quarantined && `${run.quarantined} held for review`,
  ].filter(Boolean)
  return parts.length ? parts.join(', ') : 'Nothing to send or receive'
}

/** What happened on each synchronisation: from this device, and (online) from the server. */
export function SyncHistoryPage() {
  const vault = useVault()
  const status = useSyncStatus()
  const [local, setLocal] = useState<SyncRun[] | null>(null)
  const [server, setServer] = useState<ServerEvent[] | null>(null)

  useEffect(() => {
    if (vault.status !== 'unlocked') return
    void localHistory().then(setLocal)
  }, [vault.status, status.lastSyncAt, status.syncing])

  useEffect(() => {
    if (!status.online) return
    api<{ results: ServerEvent[] }>('/sync/history/')
      .then((data) => setServer(data.results))
      .catch(() => setServer(null))
  }, [status.online, status.lastSyncAt])

  return (
    <>
      <h1>Sync history</h1>
      <div className="button-row">
        <button
          type="button"
          className="button primary"
          disabled={status.syncing || !status.online || vault.status !== 'unlocked'}
          onClick={() => void syncNow('manual', { force: true })}
        >
          {status.syncing ? 'Syncing…' : 'Sync now'}
        </button>
        <span className="muted">
          {status.lastSyncAt
            ? `Last synced ${formatDateTime(status.lastSyncAt)}`
            : 'Not synced yet'}
        </span>
      </div>
      {status.lastError && (
        <p role="alert" className="form-error">
          {status.lastError}
        </p>
      )}
      <h2>On this device</h2>
      {vault.status !== 'unlocked' && <p className="muted">Nothing is kept on this device.</p>}
      {local?.length === 0 && <p>No synchronisation has run yet.</p>}
      <ul className="plain">
        {local?.map((run) => (
          <li key={run.startedAt} className="card">
            <strong>{formatDateTime(run.startedAt)}</strong> · {run.reason}
            <div>{summary(run)}</div>
            {run.error && (
              <div role="alert" className="form-error">
                {run.error}
              </div>
            )}
          </li>
        ))}
      </ul>
      <h2>Recorded by the server</h2>
      {!status.online && (
        <p className="muted">Offline: the server's record shows when you are online.</p>
      )}
      {server?.length === 0 && <p>Nothing recorded yet.</p>}
      <ul className="plain">
        {server?.map((e) => (
          <li key={e.id} className="card">
            <strong>{formatDateTime(e.occurred_at)}</strong> ·{' '}
            {e.direction === 'PULL' ? 'Received' : 'Sent'}
            <div>
              {e.direction === 'PULL'
                ? `${e.sent} records, ${e.purged} removed`
                : `${e.applied} accepted, ${e.merged} merged, ${e.conflicts} conflicts, ${e.rejected} refused, ${e.requires_online} must be done online, ${e.quarantined} held`}
            </div>
            {e.error_message && <div className="form-error">{e.error_message}</div>}
          </li>
        ))}
      </ul>
    </>
  )
}
