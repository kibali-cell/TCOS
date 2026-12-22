import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import { today } from '../children/today'
import { EMPLOYER_INITIATED, END_REASONS, type Employee, type Personal } from './types'

const PERSONAL_FIELDS: [keyof Personal, string, string?][] = [
  ['date_of_birth', 'Date of birth', 'date'],
  ['national_id', 'National ID number'],
  ['home_address', 'Home address'],
  ['emergency_contact_name', 'Emergency contact name'],
  ['emergency_contact_phone', 'Emergency contact phone'],
  ['bank_name', 'Bank'],
  ['bank_account', 'Bank account number'],
]

function PersonalSection({ id }: { id: string }) {
  const [data, setData] = useState<Personal | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)

  async function open() {
    setError(null)
    try {
      setData(await api<Personal>(`/hr/employees/${id}/personal/`))
    } catch (e) {
      setError(describeError(e))
    }
  }
  async function save(event: FormEvent) {
    event.preventDefault()
    if (!data) return
    try {
      setData(
        await api<Personal>(`/hr/employees/${id}/personal/`, {
          method: 'PATCH',
          body: { ...data, date_of_birth: data.date_of_birth || null },
        }),
      )
      setSaved(true)
    } catch (e) {
      setError(describeError(e))
    }
  }

  return (
    <section className="card" aria-label="Personal details">
      <h2>Personal details</h2>
      {!data ? (
        <>
          <p className="muted">
            Opening these details is recorded in the audit log (who and when, never the details).
          </p>
          <button type="button" className="button" onClick={() => void open()}>
            Open personal details
          </button>
        </>
      ) : (
        <form onSubmit={(e) => void save(e)}>
          {PERSONAL_FIELDS.map(([key, label, type]) => (
            <Field key={key} id={`p-${key}`} label={label}>
              <input
                id={`p-${key}`}
                type={type ?? 'text'}
                value={data[key] ?? ''}
                onChange={(e) => {
                  setSaved(false)
                  setData({ ...data, [key]: e.target.value })
                }}
              />
            </Field>
          ))}
          <button type="submit" className="button primary">
            Save personal details
          </button>
          {saved && <p role="status">Saved.</p>}
        </form>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
    </section>
  )
}

export function EmployeePage() {
  const { id = '' } = useParams()
  const can = useCan()
  const [e, setE] = useState<Employee | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [title, setTitle] = useState('')
  const [phone, setPhone] = useState('')
  const [sent, setSent] = useState<{ id: string; number: string } | null>(null)

  const load = useCallback(() => {
    api<Employee>(`/hr/employees/${id}/`)
      .then((row) => {
        setE(row)
        setTitle(row.job_title)
        setPhone(row.phone)
      })
      .catch((err) => setError(describeError(err)))
  }, [id])
  useEffect(load, [load])

  async function saveBasics(event: FormEvent) {
    event.preventDefault()
    try {
      await api(`/hr/employees/${id}/`, { method: 'PATCH', body: { job_title: title, phone } })
      load()
    } catch (err) {
      setError(describeError(err))
    }
  }

  if (error && !e)
    return (
      <p role="alert" className="form-error">
        {error}
      </p>
    )
  if (!e) return <p className="muted">Loading…</p>
  const canEdit = can('hr', 'EDIT')

  return (
    <>
      <p>
        <Link to="/hr">← Human Resources</Link>
      </p>
      <h1>
        {e.name} <span className="muted">({e.number})</span>
      </h1>
      <p>
        <span className="badge">{e.status_label}</span> {e.job_title}, {e.department.name} ·{' '}
        {e.employment_type_label} · since {formatDate(e.start_date)}
        {e.end_date && (
          <>
            {' '}
            · ended {formatDate(e.end_date)} ({e.end_reason_label})
          </>
        )}
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {sent && (
        <p role="status" className="card">
          Sent to the Executive Director as {sent.number}. Employment continues until it is
          approved. <Link to={`/approvals/${sent.id}`}>Open the request</Link>
        </p>
      )}

      <section className="card" aria-label="Leave balances">
        <h2>Leave this cycle</h2>
        <ul className="plain-list">
          {(e.balances ?? []).map((b) => (
            <li key={b.leave_type_id}>
              {b.leave_type}: {b.used_days} working days used or requested
              {b.remaining_days !== null && (
                <>
                  , {b.remaining_days} left of {b.annual_days}
                </>
              )}
            </li>
          ))}
        </ul>
        <p className="muted small">
          Weekends are not counted. Public holidays are not known to the system yet.
        </p>
      </section>

      {canEdit && e.status === 'ACTIVE' && (
        <>
          <form className="card" onSubmit={(ev) => void saveBasics(ev)} aria-label="Change details">
            <h2>Change details</h2>
            <Field id="x-title" label="Job title">
              <input
                id="x-title"
                value={title}
                onChange={(ev) => setTitle(ev.target.value)}
                required
              />
            </Field>
            <Field id="x-phone" label="Phone">
              <input id="x-phone" value={phone} onChange={(ev) => setPhone(ev.target.value)} />
            </Field>
            <button type="submit" className="button primary">
              Save
            </button>
          </form>
          {e.termination_request_id ? (
            <p role="status" className="card">
              A termination request is waiting for approval.{' '}
              <Link to={`/approvals/${e.termination_request_id}`}>Open the request</Link>
            </p>
          ) : (
            <PostForm
              title="End employment"
              path={`/hr/employees/${id}/end/`}
              button="End employment"
              onDone={(r) => {
                const x = r as { request_id?: string; request_number?: string }
                setSent(x.request_id ? { id: x.request_id, number: x.request_number ?? '' } : null)
                load()
              }}
              initial={{ end_date: today(), reason: 'RESIGNED', procedure_note: '' }}
              build={(v) => v}
            >
              {(v, set) => (
                <>
                  <p className="muted small">
                    The record is kept. A dismissal, redundancy or other employer-initiated ending
                    only takes effect when the Executive Director approves it (the Board's
                    designated representative if the employee is the Executive Director). It must
                    follow employment law and a fair procedure.
                  </p>
                  <Field id="end-date" label="Last day">
                    <input
                      id="end-date"
                      type="date"
                      value={v.end_date}
                      onChange={(ev) => set('end_date', ev.target.value)}
                      required
                    />
                  </Field>
                  <Field id="end-reason" label="Reason">
                    <select
                      id="end-reason"
                      value={v.reason}
                      onChange={(ev) => set('reason', ev.target.value)}
                    >
                      {END_REASONS.map(([code, name]) => (
                        <option key={code} value={code}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </Field>
                  {EMPLOYER_INITIATED.includes(v.reason) && (
                    <Field id="end-note" label="Grounds and the fair procedure followed">
                      <textarea
                        id="end-note"
                        rows={4}
                        value={v.procedure_note}
                        onChange={(ev) => set('procedure_note', ev.target.value)}
                        required
                      />
                    </Field>
                  )}
                </>
              )}
            </PostForm>
          )}
        </>
      )}

      {e.can_see_personal ? (
        <PersonalSection id={id} />
      ) : (
        <p className="muted card">Personal details are only available to HR staff.</p>
      )}
    </>
  )
}
