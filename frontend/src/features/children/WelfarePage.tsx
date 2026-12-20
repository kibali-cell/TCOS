import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { describeError } from '../approvals/describeError'

const LABELS: [string, string][] = [
  ['PENDING_ADMISSION', 'Waiting for admission approval'],
  ['RESIDENTIAL', 'In residential care'],
  ['OUTREACH', 'In outreach'],
  ['REINTEGRATED', 'Reintegrated with family'],
  ['EXITED', 'Exited'],
]

/** Social welfare work list: real counts by status, each linking to the matching list. */
export function WelfarePage() {
  const [counts, setCounts] = useState<Record<string, number> | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api<Record<string, number>>('/children/summary/')
      .then(setCounts)
      .catch((e) => setError(describeError(e)))
  }, [])
  return (
    <>
      <h1>Social Welfare Management</h1>
      <p className="muted">
        Children, family contacts, placements, case notes, care plans and safeguarding are kept on
        each child's record.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {counts && (
        <div className="figures">
          {LABELS.map(([status, label]) => (
            <Link key={status} className="card figure" to={`/children?status=${status}`}>
              <span className="figure-value">{counts[status] ?? 0}</span>
              <span>{label}</span>
            </Link>
          ))}
        </div>
      )}
      <p>
        <Link to="/children">Open the list of children</Link>
      </p>
    </>
  )
}
