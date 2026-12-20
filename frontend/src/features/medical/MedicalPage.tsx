import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import type { ChildBasic } from '../children/types'
import { DUE_LABEL, type DueItem } from './types'

export function MedicalPage() {
  const [due, setDue] = useState<DueItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [found, setFound] = useState<ChildBasic[]>([])

  useEffect(() => {
    api<{ results: DueItem[] }>('/medical/due/')
      .then((r) => setDue(r.results))
      .catch((e) => setError(describeError(e)))
  }, [])

  useEffect(() => {
    if (q.trim().length < 2) return
    const timer = setTimeout(() => {
      api<{ results: ChildBasic[] }>(`/children/?q=${encodeURIComponent(q.trim())}`)
        .then((r) => setFound(r.results))
        .catch((e) => setError(describeError(e)))
    }, 250)
    return () => clearTimeout(timer)
  }, [q])

  return (
    <>
      <h1>Medical</h1>
      <p className="muted">
        Medical records stay on the server and are never saved on this device. Every time you open
        one, TCOS logs who and when.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <div className="card">
        <div className="field">
          <label htmlFor="med-search">Find a child</label>
          <input
            id="med-search"
            placeholder="Name or admission number"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              if (e.target.value.trim().length < 2) setFound([])
            }}
          />
        </div>
        {found.length > 0 && (
          <ul>
            {found.map((c) => (
              <li key={c.id}>
                <Link to={`/medical/${c.id}`}>
                  {c.first_name} {c.last_name}
                </Link>{' '}
                · {c.admission_number}
              </li>
            ))}
          </ul>
        )}
      </div>
      <section aria-labelledby="due-h">
        <h2 id="due-h">Needs attention in the next 30 days</h2>
        {due === null && !error && <p>Loading…</p>}
        {due && due.length === 0 && <div className="card">Nothing is due.</div>}
        {due && due.length > 0 && (
          <table className="audit-table">
            <thead>
              <tr>
                <th>Due</th>
                <th>What</th>
                <th>Child</th>
              </tr>
            </thead>
            <tbody>
              {due.map((d, i) => (
                <tr key={`${d.child_id}-${d.kind}-${i}`}>
                  <td data-label="Due">{formatDate(d.due_on)}</td>
                  <td data-label="What">
                    {DUE_LABEL[d.kind]}: {d.detail}
                  </td>
                  <td data-label="Child">
                    <Link to={`/medical/${d.child_id}`}>{d.name}</Link> · {d.admission_number}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  )
}
