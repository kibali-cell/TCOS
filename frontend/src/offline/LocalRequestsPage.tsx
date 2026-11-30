import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { describeError } from '../features/approvals/describeError'
import { useSyncStatus, useVault } from './hooks'
import {
  REQUEST_TYPE,
  createDraft,
  editDraft,
  listMine,
  submitDraft,
  type LocalRequest,
} from './requests'
import { getRecord } from './repo'
import { refreshCounts, syncNow } from './sync'

const KINDS = [
  ['', 'None of these'],
  ['PAYROLL', 'Payroll'],
  ['STAFF_LOAN', 'Staff loan'],
  ['PAYEE_CHANGE', 'Bank or payee change'],
  ['ASSET_DISPOSAL', 'Asset disposal'],
  ['WRITE_OFF', 'Write-off'],
  ['DONOR_REFUND', 'Donor refund'],
]

export function LossWarning() {
  return (
    <p className="muted small" role="note">
      Changes that have not been synchronised exist only on this device. They are lost if you forget
      your password, clear this device, or the device is erased.
    </p>
  )
}

function Unavailable() {
  return (
    <p className="muted">
      Working offline needs a registered device and an unlocked app. Ask an Administrator to
      register this device, then sign in on it.
    </p>
  )
}

export function LocalRequestsPage() {
  const vault = useVault()
  const status = useSyncStatus()
  const [rows, setRows] = useState<Awaited<ReturnType<typeof listMine>> | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      setRows(await listMine())
    } catch (e) {
      setError(describeError(e))
    }
  }, [])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (vault.status === 'unlocked') void load()
  }, [vault.status, status.lastSyncAt, status.pending, load])

  if (vault.status !== 'unlocked') return <Unavailable />

  return (
    <>
      <h1>Requests on this device</h1>
      <p className="muted">
        You can raise, edit and submit requests without a connection. Approving or rejecting is done
        online only.
      </p>
      <LossWarning />
      <p>
        <Link className="button primary" to="/offline/requests/new">
          New request
        </Link>
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {rows === null && !error && <p role="status">Loading…</p>}
      {rows?.length === 0 && <p>No requests on this device yet.</p>}
      <ul className="plain">
        {rows?.map(({ id, request, pending }) => (
          <li key={id} className="card">
            <Link to={`/offline/requests/${id}`}>
              <strong>{request.title}</strong>
            </Link>{' '}
            {request.request_number && <span className="muted">{request.request_number}</span>}
            <div>
              {request.submit_queued
                ? 'Waiting to be submitted'
                : request.status === 'DRAFT'
                  ? 'Draft'
                  : request.status.replace('_', ' ').toLowerCase()}
              {pending && (
                <span className="badge pending-badge" aria-label="Waiting to sync">
                  Waiting to sync
                </span>
              )}
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

export function LocalRequestFormPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const vault = useVault()
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [amount, setAmount] = useState('')
  const [kind, setKind] = useState('')
  const [readOnly, setReadOnly] = useState(false)
  const [loaded, setLoaded] = useState(!id)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!id || vault.status !== 'unlocked') return
    void getRecord(REQUEST_TYPE, id).then((record) => {
      if (!record) {
        setError('That request is not on this device.')
        return
      }
      const r = record.data as unknown as LocalRequest
      setTitle(r.title)
      setDescription(r.description ?? '')
      setAmount(r.amount_tzs === null || r.amount_tzs === undefined ? '' : String(r.amount_tzs))
      setKind(r.kind ?? '')
      setReadOnly(r.status !== 'DRAFT' || Boolean(r.submit_queued))
      setLoaded(true)
    })
  }, [id, vault.status])

  if (vault.status !== 'unlocked') return <Unavailable />

  async function save(event: FormEvent, submit: boolean) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    const input = {
      title,
      description,
      kind,
      amount_tzs: amount.trim() === '' ? null : Number(amount),
    }
    try {
      if (id) await editDraft(id, input, submit)
      else await createDraft(input, submit)
      await refreshCounts()
      void syncNow('saved') // sends now if there is a connection; otherwise it waits
      navigate('/offline/requests')
    } catch (e) {
      setError(describeError(e))
      setBusy(false)
    }
  }

  async function submitOnly() {
    if (!id) return
    setBusy(true)
    try {
      await submitDraft(id)
      await refreshCounts()
      void syncNow('submitted')
      navigate('/offline/requests')
    } catch (e) {
      setError(describeError(e))
      setBusy(false)
    }
  }

  return (
    <>
      <p>
        <Link to="/offline/requests">← Requests on this device</Link>
      </p>
      <h1>{id ? 'Edit request' : 'New request'}</h1>
      {!loaded && !error && <p role="status">Loading…</p>}
      {readOnly && (
        <p className="muted">This request has been submitted, so it can no longer be edited.</p>
      )}
      <form
        className="card"
        aria-label="Request on this device"
        onSubmit={(e) => void save(e, true)}
      >
        <div className="field">
          <label htmlFor="off-title">Title</label>
          <input
            id="off-title"
            value={title}
            required
            disabled={readOnly}
            onChange={(e) => setTitle(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="off-description">Details</label>
          <textarea
            id="off-description"
            rows={5}
            value={description}
            disabled={readOnly}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="off-amount">Amount in TZS (if money is involved)</label>
          <input
            id="off-amount"
            inputMode="numeric"
            value={amount}
            disabled={readOnly}
            onChange={(e) => setAmount(e.target.value.replace(/[^0-9]/g, ''))}
          />
        </div>
        <div className="field">
          <label htmlFor="off-kind">Kind of request</label>
          <select
            id="off-kind"
            value={kind}
            disabled={readOnly}
            onChange={(e) => setKind(e.target.value)}
          >
            {KINDS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <p className="muted small">
          When this reaches the server it chooses the approvers and the risk level. Nothing is
          approved from a device.
        </p>
        <LossWarning />
        {error && (
          <p role="alert" className="form-error">
            {error}
          </p>
        )}
        {!readOnly && (
          <div className="button-row">
            <button type="submit" className="button primary" disabled={busy}>
              Save and submit
            </button>
            <button
              type="button"
              className="button"
              disabled={busy}
              onClick={(e) => void save(e, false)}
            >
              Save as draft
            </button>
            {id && (
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={() => void submitOnly()}
              >
                Submit as it is
              </button>
            )}
          </div>
        )}
      </form>
    </>
  )
}
