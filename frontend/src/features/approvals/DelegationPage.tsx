import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { describeError } from './describeError'
import { tzs, type RequestDetail } from './types'

interface Delegation {
  id: string
  version_number: number
  state: string
  state_label: string
  tier1_max: number
  tier2_max: number
  tier3_max: number
  reason: string
  ratified_by: { name: string } | null
  ratified_at: string | null
  ratified_authority?: string
  request_id: string | null
}
interface DelegationView {
  active: Delegation | null
  pending: Delegation | null
  history: Delegation[]
  can_propose: boolean
  explanation: string
}

function Structure({ d, title }: { d: Delegation; title: string }) {
  return (
    <section className="card" aria-label={title}>
      <h2>
        {title} (version {d.version_number})
      </h2>
      <ul className="plain-list">
        <li>Up to {tzs(d.tier1_max)}: Head of the department</li>
        <li>
          {tzs(d.tier1_max + 1)} to {tzs(d.tier2_max)}: Head of the department and a Finance
          Approver
        </li>
        <li>
          {tzs(d.tier2_max + 1)} to {tzs(d.tier3_max)}: Executive Director and a Finance Approver
        </li>
        <li>Above {tzs(d.tier3_max)}: the Board</li>
      </ul>
      <p className="muted small">
        Nobody approves their own request. Spending outside the budget moves up one level.
      </p>
      {d.ratified_at && (
        <p>
          <span className="badge">
            Ratified by {d.ratified_by?.name}
            {d.ratified_authority === 'BOARD' && ' (Board)'} on {formatDateTime(d.ratified_at)}
          </span>
        </p>
      )}
    </section>
  )
}

export function DelegationPage() {
  const navigate = useNavigate()
  const [view, setView] = useState<DelegationView | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [t1, setT1] = useState('200000')
  const [t2, setT2] = useState('2000000')
  const [t3, setT3] = useState('10000000')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    api<DelegationView>('/approvals/delegation/')
      .then(setView)
      .catch((e) => setError(describeError(e)))
  }, [])
  useEffect(load, [load])

  async function propose(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const created = await api<RequestDetail>('/approvals/delegation/propose/', {
        method: 'POST',
        body: {
          tier1_max: Number(t1),
          tier2_max: Number(t2),
          tier3_max: Number(t3),
          reason,
        },
      })
      navigate(`/approvals/${created.id}`)
    } catch (e) {
      setError(describeError(e))
      setBusy(false)
    }
  }

  if (error && !view)
    return (
      <p role="alert" className="form-error">
        {error}
      </p>
    )
  if (!view) return <p className="muted">Loading…</p>

  const num = (set: (v: string) => void) => (e: { target: { value: string } }) =>
    set(e.target.value.replace(/[^0-9]/g, ''))

  return (
    <>
      <p>
        <Link to="/approvals">← Approval Centre</Link>
      </p>
      <h1>Payment approval route</h1>
      <p className="muted">{view.explanation}</p>
      {view.active ? (
        <Structure d={view.active} title="In force" />
      ) : (
        <p role="note" className="card">
          <span className="badge warn">Provisional: not yet ratified by the Board</span> No
          structure is in force. Payments follow the department chain with the Executive Director as
          fallback, and all are high risk.
        </p>
      )}
      {view.pending && (
        <>
          <Structure d={view.pending} title="Waiting for the Board" />
          {view.pending.request_id && (
            <p>
              <Link to={`/approvals/${view.pending.request_id}`}>Open the approval request</Link>
            </p>
          )}
        </>
      )}
      {view.can_propose && !view.pending && (
        <form className="card" onSubmit={propose} aria-label="Propose an approval route">
          <h2>Propose a structure for the Board</h2>
          <p className="muted small">
            Proposing changes nothing. Only the Board can make it active.
          </p>
          <div className="field">
            <label htmlFor="d-t1">Head of department up to (TZS)</label>
            <input id="d-t1" inputMode="numeric" value={t1} onChange={num(setT1)} required />
          </div>
          <div className="field">
            <label htmlFor="d-t2">Head of department and Finance Approver up to (TZS)</label>
            <input id="d-t2" inputMode="numeric" value={t2} onChange={num(setT2)} required />
          </div>
          <div className="field">
            <label htmlFor="d-t3">Executive Director and Finance Approver up to (TZS)</label>
            <input id="d-t3" inputMode="numeric" value={t3} onChange={num(setT3)} required />
          </div>
          <div className="field">
            <label htmlFor="d-reason">Why</label>
            <input
              id="d-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
            />
          </div>
          {error && (
            <p role="alert" className="form-error">
              {error}
            </p>
          )}
          <button type="submit" className="button primary" disabled={busy}>
            Send to the Board
          </button>
        </form>
      )}
    </>
  )
}
