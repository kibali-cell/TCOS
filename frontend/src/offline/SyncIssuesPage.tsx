import { useCallback, useEffect, useState } from 'react'

import { describeError } from '../features/approvals/describeError'
import { useSyncStatus, useVault } from './hooks'
import { listOutbox, type QueuedMutation } from './repo'
import {
  discardMutation,
  openConflicts,
  refreshCounts,
  resolveConflict,
  type ConflictView,
  type Resolution,
} from './sync'

const FIELD_LABEL: Record<string, string> = {
  title: 'Title',
  description: 'Details',
  amount_tzs: 'Amount (TZS)',
  kind: 'Kind',
  status: 'Status',
}

function show(value: unknown): string {
  if (value === null || value === undefined || value === '') return 'empty'
  return String(value)
}

function Issue({
  mutation,
  conflict,
  onChanged,
}: {
  mutation: QueuedMutation
  conflict: ConflictView | undefined
  onChanged: () => void
}) {
  const status = useSyncStatus()
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState<Record<string, string>>({})

  async function resolve(resolution: Resolution) {
    setError(null)
    try {
      const changes =
        resolution === 'EDIT'
          ? {
              ...(draft.title !== undefined && { title: draft.title }),
              ...(draft.description !== undefined && { description: draft.description }),
              ...(draft.amount_tzs !== undefined && {
                amount_tzs: draft.amount_tzs === '' ? null : Number(draft.amount_tzs),
              }),
            }
          : undefined
      const result = await resolveConflict(mutation, resolution, changes)
      if (!result.resolved) setError(result.reason)
      else onChanged()
    } catch (e) {
      setError(describeError(e))
    }
  }

  async function discard() {
    await discardMutation(mutation)
    onChanged()
  }

  const mine = mutation.changedFields
  return (
    <li className="card">
      <h2>
        {mutation.state === 'CONFLICT'
          ? 'Changed by someone else'
          : mutation.state === 'REQUIRES_ONLINE'
            ? 'Has to be done online'
            : mutation.state === 'QUARANTINED'
              ? 'Held for review'
              : 'The server did not accept this'}
      </h2>
      <p>{mutation.reason}</p>
      {conflict && (
        <div className="table-wrap">
          <table className="audit-table" aria-label="Your change and the server's version">
            <thead>
              <tr>
                <th>Field</th>
                <th>Your change</th>
                <th>On the server now</th>
              </tr>
            </thead>
            <tbody>
              {Object.keys(mine).map((field) => (
                <tr key={field}>
                  <td data-label="Field">{FIELD_LABEL[field] ?? field}</td>
                  <td data-label="Your change">{show(mine[field])}</td>
                  <td data-label="On the server now">{show(conflict.server_snapshot[field])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && (
        <div className="field-group">
          {['title', 'description', 'amount_tzs'].map((field) => (
            <div className="field" key={field}>
              <label htmlFor={`edit-${mutation.mutationId}-${field}`}>{FIELD_LABEL[field]}</label>
              <input
                id={`edit-${mutation.mutationId}-${field}`}
                value={
                  draft[field] ??
                  show(mine[field] ?? conflict?.server_snapshot[field]).replace(/^empty$/, '')
                }
                onChange={(e) => setDraft({ ...draft, [field]: e.target.value })}
              />
            </div>
          ))}
        </div>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <div className="button-row">
        {mutation.state === 'CONFLICT' && (
          <>
            <button
              type="button"
              className="button"
              disabled={!status.online}
              onClick={() => void resolve('KEEP_SERVER')}
            >
              Keep the server version
            </button>
            <button
              type="button"
              className="button"
              disabled={!status.online}
              onClick={() => void resolve('APPLY_MINE')}
            >
              Use my change
            </button>
            {editing ? (
              <button
                type="button"
                className="button primary"
                disabled={!status.online}
                onClick={() => void resolve('EDIT')}
              >
                Save my edit
              </button>
            ) : (
              <button type="button" className="button" onClick={() => setEditing(true)}>
                Edit it myself
              </button>
            )}
          </>
        )}
        {mutation.state !== 'CONFLICT' && (
          <button type="button" className="button danger" onClick={() => void discard()}>
            Discard my change
          </button>
        )}
      </div>
      {mutation.state === 'CONFLICT' && !status.online && (
        <p className="muted small">Resolving needs a connection to the server.</p>
      )}
    </li>
  )
}

/** Changes that need a person: conflicts, refusals, things that must be done online. */
export function SyncIssuesPage() {
  const vault = useVault()
  const status = useSyncStatus()
  const [issues, setIssues] = useState<QueuedMutation[] | null>(null)
  const [conflicts, setConflicts] = useState<ConflictView[]>([])

  const load = useCallback(async () => {
    if (vault.status !== 'unlocked') return
    const outbox = await listOutbox()
    setIssues(outbox.filter((m) => m.state !== 'PENDING'))
    await refreshCounts()
  }, [vault.status])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load()
  }, [load, status.lastSyncAt])

  useEffect(() => {
    if (!status.online || vault.status !== 'unlocked') return
    openConflicts()
      .then(setConflicts)
      .catch(() => setConflicts([]))
  }, [status.online, vault.status, issues])

  return (
    <>
      <h1>Sync issues</h1>
      <p className="muted">
        Nothing here was lost or overwritten. Each item waits for your decision.
      </p>
      {issues === null && <p role="status">Loading…</p>}
      {issues?.length === 0 && <p>Nothing needs your attention.</p>}
      <ul className="plain">
        {issues?.map((m) => (
          <Issue
            key={m.mutationId}
            mutation={m}
            conflict={conflicts.find((c) => c.id === m.conflictId)}
            onChanged={() => void load()}
          />
        ))}
      </ul>
    </>
  )
}
