import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import { today } from '../children/today'
import {
  EMPLOYMENT_TYPES,
  type DepartmentChoice,
  type Employee,
  type Leave,
  type LeaveType,
} from './types'

export function HrPage() {
  const can = useCan()
  const [people, setPeople] = useState<Employee[] | null>(null)
  const [departments, setDepartments] = useState<DepartmentChoice[]>([])
  const [types, setTypes] = useState<LeaveType[]>([])
  const [leave, setLeave] = useState<Leave[]>([])
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('ACTIVE')
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState<{ id: string; number: string } | null>(null)

  const load = useCallback(() => {
    const fail = (e: unknown) => setError(describeError(e))
    const query = new URLSearchParams({ status })
    if (q.trim()) query.set('q', q.trim())
    api<{ results: Employee[] }>(`/hr/employees/?${query.toString()}`)
      .then((r) => setPeople(r.results))
      .catch(fail)
    api<{ results: DepartmentChoice[] }>('/hr/departments/')
      .then((r) => setDepartments(r.results))
      .catch(fail)
    api<{ results: LeaveType[] }>('/hr/leave-types/')
      .then((r) => setTypes(r.results))
      .catch(fail)
    api<{ results: Leave[] }>('/hr/leave/?status=PENDING')
      .then((r) => setLeave(r.results))
      .catch(fail)
  }, [q, status])
  useEffect(load, [load])

  return (
    <>
      <h1>Human Resources</h1>
      <p className="muted">
        Staff directory and leave. Personal details (ID, address, next of kin, bank) are kept apart
        and every time they are opened it is recorded.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {sent && (
        <p role="status" className="card">
          Leave sent for approval. The head of the employee's department decides it.{' '}
          <Link to={`/approvals/${sent.id}`}>Open the request</Link>
        </p>
      )}

      <section className="card" aria-label="Staff directory">
        <h2>Staff</h2>
        <div className="filters">
          <label htmlFor="hr-q">Search</label>
          <input id="hr-q" value={q} onChange={(e) => setQ(e.target.value)} />
          <label htmlFor="hr-status">Show</label>
          <select id="hr-status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="ACTIVE">Currently employed</option>
            <option value="ENDED">Employment ended</option>
          </select>
        </div>
        {people === null ? (
          <p className="muted">Loading…</p>
        ) : people.length === 0 ? (
          <p className="muted">No employees match. Add the first one below.</p>
        ) : (
          <ul className="plain-list">
            {people.map((p) => (
              <li key={p.id}>
                <Link to={`/hr/${p.id}`}>
                  {p.name} <span className="muted">({p.number})</span>
                </Link>{' '}
                · {p.job_title}, {p.department.name} · since {formatDate(p.start_date)}
              </li>
            ))}
          </ul>
        )}
      </section>

      {leave.length > 0 && (
        <section className="card" aria-label="Leave waiting for approval">
          <h2>Leave waiting for approval</h2>
          <ul className="plain-list">
            {leave.map((l) => (
              <li key={l.id}>
                {l.employee.name} · {l.leave_type} · {formatDate(l.start_date)} to{' '}
                {formatDate(l.end_date)} ({l.days} working days)
                {l.request_id && (
                  <>
                    {' '}
                    <Link to={`/approvals/${l.request_id}`}>Open</Link>
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {can('hr', 'CREATE') && (
        <>
          <PostForm
            title="Add an employee"
            path="/hr/employees/"
            button="Add employee"
            onDone={load}
            initial={{
              first_name: '',
              last_name: '',
              phone: '',
              email: '',
              department: '',
              position: '',
              job_title: '',
              employment_type: 'PERMANENT',
              start_date: today(),
              username: '',
            }}
            build={(v) => ({ ...v, position: v.position || null })}
          >
            {(v, set) => (
              <>
                <Field id="e-first" label="First name">
                  <input
                    id="e-first"
                    value={v.first_name}
                    onChange={(e) => set('first_name', e.target.value)}
                    required
                  />
                </Field>
                <Field id="e-last" label="Last name">
                  <input
                    id="e-last"
                    value={v.last_name}
                    onChange={(e) => set('last_name', e.target.value)}
                    required
                  />
                </Field>
                <Field id="e-dept" label="Department">
                  <select
                    id="e-dept"
                    value={v.department}
                    onChange={(e) => {
                      set('department', e.target.value)
                      set('position', '')
                    }}
                    required
                  >
                    <option value="">Choose a department</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field id="e-post" label="Post (optional)">
                  <select
                    id="e-post"
                    value={v.position}
                    onChange={(e) => set('position', e.target.value)}
                  >
                    <option value="">No listed post</option>
                    {(departments.find((d) => d.id === v.department)?.positions ?? []).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.title}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field id="e-title" label="Job title">
                  <input
                    id="e-title"
                    value={v.job_title}
                    onChange={(e) => set('job_title', e.target.value)}
                    required
                  />
                </Field>
                <Field id="e-type" label="Employment type">
                  <select
                    id="e-type"
                    value={v.employment_type}
                    onChange={(e) => set('employment_type', e.target.value)}
                  >
                    {EMPLOYMENT_TYPES.map(([code, name]) => (
                      <option key={code} value={code}>
                        {name}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field id="e-start" label="Start date">
                  <input
                    id="e-start"
                    type="date"
                    value={v.start_date}
                    onChange={(e) => set('start_date', e.target.value)}
                    required
                  />
                </Field>
                <Field id="e-phone" label="Phone">
                  <input
                    id="e-phone"
                    value={v.phone}
                    onChange={(e) => set('phone', e.target.value)}
                  />
                </Field>
                <Field id="e-email" label="Email">
                  <input
                    id="e-email"
                    value={v.email}
                    onChange={(e) => set('email', e.target.value)}
                  />
                </Field>
                <Field id="e-user" label="Linked system username (optional)">
                  <input
                    id="e-user"
                    value={v.username}
                    onChange={(e) => set('username', e.target.value)}
                  />
                </Field>
              </>
            )}
          </PostForm>

          <PostForm
            title="Request leave for an employee"
            path="/hr/leave/"
            button="Send for approval"
            onDone={(r) => {
              const x = r as { request_id: string; id: string }
              setSent({ id: x.request_id, number: 'request' })
              load()
            }}
            initial={{
              employee: '',
              leave_type: '',
              start_date: today(),
              end_date: today(),
              reason: '',
            }}
            build={(v) => v}
          >
            {(v, set) => (
              <>
                <Field id="l-emp" label="Employee">
                  <select
                    id="l-emp"
                    value={v.employee}
                    onChange={(e) => set('employee', e.target.value)}
                    required
                  >
                    <option value="">Choose an employee</option>
                    {(people ?? [])
                      .filter((p) => p.status === 'ACTIVE')
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.number})
                        </option>
                      ))}
                  </select>
                </Field>
                <Field id="l-type" label="Type of leave">
                  <select
                    id="l-type"
                    value={v.leave_type}
                    onChange={(e) => set('leave_type', e.target.value)}
                    required
                  >
                    <option value="">Choose a type</option>
                    {types
                      .filter((t) => t.is_active)
                      .map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name}
                        </option>
                      ))}
                  </select>
                </Field>
                <Field id="l-from" label="First day">
                  <input
                    id="l-from"
                    type="date"
                    value={v.start_date}
                    onChange={(e) => set('start_date', e.target.value)}
                    required
                  />
                </Field>
                <Field id="l-to" label="Last day">
                  <input
                    id="l-to"
                    type="date"
                    value={v.end_date}
                    onChange={(e) => set('end_date', e.target.value)}
                    required
                  />
                </Field>
                <Field id="l-reason" label="Reason (kept in the HR record only)">
                  <input
                    id="l-reason"
                    value={v.reason}
                    onChange={(e) => set('reason', e.target.value)}
                  />
                </Field>
              </>
            )}
          </PostForm>
        </>
      )}
    </>
  )
}
