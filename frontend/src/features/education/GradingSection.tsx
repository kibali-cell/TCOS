import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import type { AssessmentType, GradeScale } from './types'

interface Row {
  grade: string
  min_percent: string
  meaning: string
}
const BLANK: Row = { grade: '', min_percent: '', meaning: '' }

function NewScale({
  current,
  onDone,
}: {
  current: GradeScale | undefined
  onDone: (sent: { id: string; number: string } | null) => void
}) {
  const [name, setName] = useState(current?.name ?? '')
  const [reason, setReason] = useState('')
  const [rows, setRows] = useState<Row[]>(
    current ? current.bands.map((b) => ({ ...b })) : [{ ...BLANK, min_percent: '0' }, { ...BLANK }],
  )
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (i: number, key: keyof Row, value: string) =>
    setRows((all) => all.map((r, n) => (n === i ? { ...r, [key]: value } : r)))

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const made = await api<{ request_id?: string; request_number?: string }>(
        '/education/grade-scales/',
        { method: 'POST', body: { name, reason, bands: rows } },
      )
      onDone(made.request_id ? { id: made.request_id, number: made.request_number ?? '' } : null)
    } catch (e) {
      setError(describeError(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card" onSubmit={(e) => void submit(e)} aria-label="New grading scale">
      <h3>{current ? 'Change the grading scale' : 'Set the grading scale'}</h3>
      <p className="muted small">
        Each grade starts at a percentage and lasts until the next grade starts. The lowest grade
        must start at 0. Saving sends the scale to the Executive Director for approval. It is not
        used until approved, and grades already given are never changed.
      </p>
      <Field id="gs-name" label="Scale name">
        <input id="gs-name" value={name} onChange={(e) => setName(e.target.value)} required />
      </Field>
      {rows.map((r, i) => (
        <fieldset key={i}>
          <legend>Grade {i + 1}</legend>
          <Field id={`gb-grade-${i}`} label="Grade">
            <input
              id={`gb-grade-${i}`}
              value={r.grade}
              onChange={(e) => set(i, 'grade', e.target.value)}
              required
            />
          </Field>
          <Field id={`gb-min-${i}`} label="Starts at (%)">
            <input
              id={`gb-min-${i}`}
              inputMode="decimal"
              value={r.min_percent}
              onChange={(e) => set(i, 'min_percent', e.target.value)}
              required
            />
          </Field>
          <Field id={`gb-meaning-${i}`} label="Meaning (optional)">
            <input
              id={`gb-meaning-${i}`}
              value={r.meaning}
              onChange={(e) => set(i, 'meaning', e.target.value)}
            />
          </Field>
          {rows.length > 2 && (
            <button
              type="button"
              className="button"
              onClick={() => setRows((all) => all.filter((_, n) => n !== i))}
            >
              Remove this grade
            </button>
          )}
        </fieldset>
      ))}
      <p>
        <button
          type="button"
          className="button"
          onClick={() => setRows((a) => [...a, { ...BLANK }])}
        >
          Add a grade
        </button>
      </p>
      {current && (
        <Field id="gs-reason" label="Why is the scale changing?">
          <input
            id="gs-reason"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            required
          />
        </Field>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <button type="submit" className="button primary" disabled={busy}>
        Send for approval
      </button>
    </form>
  )
}

export function GradingSection() {
  const can = useCan()
  const [scales, setScales] = useState<GradeScale[] | null>(null)
  const [kinds, setKinds] = useState<AssessmentType[]>([])
  const [editing, setEditing] = useState(false)
  const [sent, setSent] = useState<{ id: string; number: string } | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api<{ results: GradeScale[] }>('/education/grade-scales/')
      .then((r) => setScales(r.results))
      .catch((e) => setError(describeError(e)))
    api<{ results: AssessmentType[] }>('/education/assessment-types/')
      .then((r) => setKinds(r.results))
      .catch((e) => setError(describeError(e)))
  }, [])
  useEffect(load, [load])

  const active = scales?.find((s) => s.is_active)
  const pending = scales?.find((s) => s.state === 'PROPOSED')
  const earlier = scales?.filter((s) => !s.is_active && s.state !== 'PROPOSED') ?? []

  return (
    <section aria-labelledby="grd-h">
      <h2 id="grd-h">Grading</h2>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {scales && !active && (
        <div className="card">
          No grading scale is set, so results are saved with a score only until one is added.
        </div>
      )}
      {active && (
        <div className="card">
          <strong>{active.name}</strong> · version {active.version_number}
          <ul>
            {active.bands.map((b) => (
              <li key={b.grade}>
                {b.grade}: from {b.min_percent}%{b.meaning ? ` · ${b.meaning}` : ''}
              </li>
            ))}
          </ul>
        </div>
      )}
      {sent && (
        <p role="status" className="card">
          Sent to the Executive Director as {sent.number}. The scale is not in use until it is
          approved. <Link to={`/approvals/${sent.id}`}>Open the request</Link>
        </p>
      )}
      {pending && (
        <div className="card">
          <strong>Waiting for approval:</strong> {pending.name} · version {pending.version_number}.
          The current scale stays in use until the Executive Director approves.{' '}
          <Link to="/approvals">Approval Centre</Link>
        </div>
      )}
      {earlier.length > 0 && (
        <details className="card">
          <summary>Earlier scales ({earlier.length})</summary>
          {earlier.map((s) => (
            <p key={s.id}>
              <strong>
                {s.name} v{s.version_number}
              </strong>{' '}
              (from {formatDate(s.created_at)}
              {s.state === 'REJECTED' ? ', not approved' : ''}):{' '}
              {s.bands.map((b) => `${b.grade} ${b.min_percent}%`).join(', ')}
            </p>
          ))}
        </details>
      )}
      {can('education', 'EDIT') && !editing && !pending && (
        <p>
          <button type="button" className="button" onClick={() => setEditing(true)}>
            {active ? 'Change the grading scale' : 'Set the grading scale'}
          </button>
        </p>
      )}
      {editing && (
        <NewScale
          current={active}
          onDone={(made) => {
            setEditing(false)
            setSent(made)
            load()
          }}
        />
      )}
      <h3>Assessment types</h3>
      <div className="card">{kinds.map((k) => k.name).join(', ') || 'None yet.'}</div>
      {can('education', 'CREATE') && (
        <PostForm
          title="Add an assessment type"
          path="/education/assessment-types/"
          button="Add type"
          initial={{ name: '' }}
          build={(v) => v}
          onDone={load}
        >
          {(v, set) => (
            <Field id="at-name" label="Type name">
              <input
                id="at-name"
                value={v.name}
                onChange={(e) => set('name', e.target.value)}
                required
              />
            </Field>
          )}
        </PostForm>
      )}
    </section>
  )
}
