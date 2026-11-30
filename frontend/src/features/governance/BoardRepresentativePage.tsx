import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import type { Paged } from '../organisation/types'
import type { DirectoryPerson, Designation } from './types'

const STATE_LABEL: Record<Designation['state'], string> = {
  ACTIVE: 'In force',
  SCHEDULED: 'Starts later',
  EXPIRED: 'Expired',
  ENDED: 'Ended',
}

export function BoardRepresentativePage() {
  const [rows, setRows] = useState<Designation[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [people, setPeople] = useState<DirectoryPerson[]>([])
  const [user, setUser] = useState('')
  const [kind, setKind] = useState('PRIMARY')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState<{ id: string; number: string } | null>(null)

  const load = useCallback(
    () =>
      api<{ results: Designation[] }>('/approvals/board-representative/')
        .then((data) => {
          setRows(data.results)
          setFailed(false)
        })
        .catch(() => setFailed(true)),
    [],
  )
  useEffect(() => {
    void load()
    api<Paged<DirectoryPerson>>('/organisation/people/?q=')
      .then((page) => setPeople(page.results))
      .catch(() => setPeople([]))
  }, [load])

  async function ask(body: Record<string, unknown>) {
    setError(null)
    try {
      const result = await api<{ id: string; request_number: string }>(
        '/approvals/board-representative/',
        { method: 'POST', body },
      )
      setSent({ id: result.id, number: result.request_number })
    } catch (e) {
      setError(describeError(e))
    }
  }

  function designate(event: FormEvent) {
    event.preventDefault()
    void ask({
      action: 'DESIGNATE',
      user,
      kind,
      effective_from: from || null,
      effective_to: to || null,
      reason,
    })
  }

  return (
    <>
      <h1>Board representative</h1>
      <p className="muted">
        The Board representative (normally the Chair) approves the Executive Director&apos;s own
        two-factor reset. Only the Board decides who it is: a request is made by an Administrator or
        a Board Member and approved by a different Board Member. The Executive Director cannot make,
        approve or change it.
      </p>
      {failed && (
        <p role="alert" className="form-error">
          Could not load the designations.
        </p>
      )}
      {rows === null && !failed && <p role="status">Loading…</p>}
      {rows?.length === 0 && <p>No Board representative has been designated yet.</p>}
      <ul className="plain">
        {rows?.map((row) => (
          <li key={row.id} className="card">
            <strong>{row.person.full_name}</strong> · {row.kind_label} · {STATE_LABEL[row.state]}
            <div className="muted small">
              From {formatDate(row.effective_from)}
              {row.effective_to ? ` to ${formatDate(row.effective_to)}` : ', no end date'}. Approved
              by {row.approved_by} ({row.request_number}).
              {row.end_reason ? ` Ended: ${row.end_reason}` : ''}
            </div>
            {(row.state === 'ACTIVE' || row.state === 'SCHEDULED') && (
              <button
                type="button"
                className="button danger"
                onClick={() =>
                  void ask({
                    action: 'END',
                    designation: row.id,
                    reason: `Ending the designation of ${row.person.full_name}.`,
                  })
                }
              >
                Ask to end the designation of {row.person.full_name}
              </button>
            )}
          </li>
        ))}
      </ul>

      <form className="card" onSubmit={designate} aria-label="Designate a Board representative">
        <h2>Ask the Board to designate a representative</h2>
        <label htmlFor="br-user">Board Member</label>
        <select id="br-user" required value={user} onChange={(e) => setUser(e.target.value)}>
          <option value="">Choose…</option>
          {people.map((p) => (
            <option key={p.id} value={p.id}>
              {p.full_name}
            </option>
          ))}
        </select>
        <label htmlFor="br-kind">Kind</label>
        <select id="br-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="PRIMARY">Board representative (normally the Chair)</option>
          <option value="ALTERNATE">Alternate Board representative</option>
        </select>
        <label htmlFor="br-from">Effective from</label>
        <input id="br-from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        <label htmlFor="br-to">Effective until (optional)</label>
        <input id="br-to" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        <label htmlFor="br-reason">Reason</label>
        <input id="br-reason" required value={reason} onChange={(e) => setReason(e.target.value)} />
        <button type="submit" className="button primary">
          Send for Board approval
        </button>
      </form>
      {sent && (
        <p role="status" className="status-ok">
          Sent as {sent.number}. <Link to={`/approvals/${sent.id}`}>Open the request</Link>
        </p>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
    </>
  )
}
