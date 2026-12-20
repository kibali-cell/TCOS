import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import type { Paged } from '../organisation/types'
import { STATUS_OPTIONS, type ChildBasic, type ChildDetail } from './types'

function NewChildForm({ onCancel }: { onCancel: () => void }) {
  const navigate = useNavigate()
  const [form, setForm] = useState({
    first_name: '',
    last_name: '',
    date_of_birth: '',
    sex: 'F',
    dob_estimated: false,
    background: '',
  })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (name: string, value: string | boolean) => setForm((f) => ({ ...f, [name]: value }))

  async function save(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const child = await api<ChildDetail>('/children/', { method: 'POST', body: form })
      navigate(`/children/${child.id}`)
    } catch (e) {
      setError(describeError(e))
      setBusy(false)
    }
  }

  return (
    <form className="card" onSubmit={(e) => void save(e)} aria-label="New child">
      <h2>New child record</h2>
      <p className="muted small">
        The child waits for admission until the Executive Director approves it.
      </p>
      <div className="field">
        <label htmlFor="c-first">First name</label>
        <input
          id="c-first"
          value={form.first_name}
          onChange={(e) => set('first_name', e.target.value)}
          required
        />
      </div>
      <div className="field">
        <label htmlFor="c-last">Last name</label>
        <input
          id="c-last"
          value={form.last_name}
          onChange={(e) => set('last_name', e.target.value)}
          required
        />
      </div>
      <div className="field">
        <label htmlFor="c-dob">Date of birth</label>
        <input
          id="c-dob"
          type="date"
          value={form.date_of_birth}
          onChange={(e) => set('date_of_birth', e.target.value)}
          required
        />
      </div>
      <div className="field">
        <label>
          <input
            type="checkbox"
            checked={form.dob_estimated}
            onChange={(e) => set('dob_estimated', e.target.checked)}
          />{' '}
          The date of birth is an estimate
        </label>
      </div>
      <div className="field">
        <label htmlFor="c-sex">Sex</label>
        <select id="c-sex" value={form.sex} onChange={(e) => set('sex', e.target.value)}>
          <option value="F">Female</option>
          <option value="M">Male</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="c-background">Background</label>
        <textarea
          id="c-background"
          rows={4}
          value={form.background}
          onChange={(e) => set('background', e.target.value)}
        />
      </div>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <div className="button-row">
        <button type="submit" className="button primary" disabled={busy}>
          Save child record
        </button>
        <button type="button" className="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}

export function ChildrenPage() {
  const can = useCan()
  const [params, setParams] = useSearchParams()
  const [rows, setRows] = useState<Paged<ChildBasic> | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const q = params.get('q') ?? ''
  const status = params.get('status') ?? ''

  const load = useCallback(() => {
    const query = new URLSearchParams()
    if (q) query.set('q', q)
    if (status) query.set('status', status)
    api<Paged<ChildBasic>>(`/children/?${query.toString()}`)
      .then((page) => {
        setRows(page)
        setError(null)
      })
      .catch((e) => setError(describeError(e)))
  }, [q, status])

  useEffect(load, [load])

  const update = (name: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(name, value)
    else next.delete(name)
    setParams(next, { replace: true })
  }

  return (
    <>
      <h1>Children</h1>
      <p className="muted">
        Every time you open a child's record, TCOS logs who and when. Child records stay on the
        server and are never saved on this device.
      </p>
      {can('children', 'CREATE') && !adding && (
        <p>
          <button type="button" className="button primary" onClick={() => setAdding(true)}>
            New child
          </button>
        </p>
      )}
      {adding && <NewChildForm onCancel={() => setAdding(false)} />}
      <div className="card">
        <div className="field">
          <label htmlFor="child-search">Search</label>
          <input
            id="child-search"
            placeholder="Name or admission number"
            value={q}
            onChange={(e) => update('q', e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="child-status">Status</label>
          <select
            id="child-status"
            value={status}
            onChange={(e) => update('status', e.target.value)}
          >
            {STATUS_OPTIONS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
      </div>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {rows === null && !error && <p>Loading…</p>}
      {rows && rows.results.length === 0 && <div className="card">No children to show.</div>}
      {rows && rows.results.length > 0 && (
        <table className="audit-table">
          <thead>
            <tr>
              <th>Admission no.</th>
              <th>Name</th>
              <th>Date of birth</th>
              <th>Sex</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.results.map((child) => (
              <tr key={child.id}>
                <td data-label="Admission no.">{child.admission_number}</td>
                <td data-label="Name">
                  <Link to={`/children/${child.id}`}>
                    {child.first_name} {child.last_name}
                  </Link>
                </td>
                <td data-label="Date of birth">
                  {formatDate(child.date_of_birth)}
                  {child.dob_estimated ? ' (estimate)' : ''}
                </td>
                <td data-label="Sex">{child.sex === 'F' ? 'Female' : 'Male'}</td>
                <td data-label="Status">{child.status_label}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
