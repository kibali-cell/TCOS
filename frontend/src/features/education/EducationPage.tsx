import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import type { ChildBasic } from '../children/types'
import { GradingSection } from './GradingSection'
import { ATTENTION_LABEL, LEVELS, type AttentionItem, type School } from './types'

export function EducationPage() {
  const can = useCan()
  const [items, setItems] = useState<AttentionItem[] | null>(null)
  const [schools, setSchools] = useState<School[]>([])
  const [error, setError] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [found, setFound] = useState<ChildBasic[]>([])

  const load = useCallback(() => {
    api<{ results: AttentionItem[] }>('/education/attention/')
      .then((r) => setItems(r.results))
      .catch((e) => setError(describeError(e)))
    api<{ results: School[] }>('/education/schools/')
      .then((r) => setSchools(r.results))
      .catch((e) => setError(describeError(e)))
  }, [])
  useEffect(load, [load])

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
      <h1>Education</h1>
      <p className="muted">
        Education records stay on the server and are never saved on this device. Every time you open
        one, TCOS logs who and when.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <div className="card">
        <div className="field">
          <label htmlFor="edu-search">Find a child</label>
          <input
            id="edu-search"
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
                <Link to={`/education/${c.id}`}>
                  {c.first_name} {c.last_name}
                </Link>{' '}
                · {c.admission_number}
              </li>
            ))}
          </ul>
        )}
      </div>

      <section aria-labelledby="att-h">
        <h2 id="att-h">Needs attention</h2>
        {items === null && !error && <p>Loading…</p>}
        {items && items.length === 0 && <div className="card">Nothing needs attention.</div>}
        {items && items.length > 0 && (
          <table className="audit-table">
            <thead>
              <tr>
                <th>What</th>
                <th>Child</th>
              </tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={`${i.child_id}-${i.kind}`}>
                  <td data-label="What">
                    {ATTENTION_LABEL[i.kind]}: {i.detail}
                  </td>
                  <td data-label="Child">
                    <Link to={`/education/${i.child_id}`}>{i.name}</Link> · {i.admission_number}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section aria-labelledby="sch-h">
        <h2 id="sch-h">Schools</h2>
        {schools.length === 0 && <div className="card">No schools added yet.</div>}
        {schools.map((s) => (
          <div className="card" key={s.id}>
            <strong>{s.name}</strong> · {s.level_label}
            {s.location ? ` · ${s.location}` : ''}
          </div>
        ))}
        {can('education', 'CREATE') && (
          <PostForm
            title="Add a school"
            path="/education/schools/"
            button="Add school"
            initial={{ name: '', level: 'PRIMARY', location: '' }}
            build={(v) => v}
            onDone={load}
          >
            {(v, set) => (
              <>
                <Field id="s-name" label="School name">
                  <input
                    id="s-name"
                    value={v.name}
                    onChange={(e) => set('name', e.target.value)}
                    required
                  />
                </Field>
                <Field id="s-level" label="Level">
                  <select
                    id="s-level"
                    value={v.level}
                    onChange={(e) => set('level', e.target.value)}
                  >
                    {LEVELS.map(([code, label]) => (
                      <option key={code} value={code}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field id="s-loc" label="Location (optional)">
                  <input
                    id="s-loc"
                    value={v.location}
                    onChange={(e) => set('location', e.target.value)}
                  />
                </Field>
              </>
            )}
          </PostForm>
        )}
      </section>
      <GradingSection />
    </>
  )
}
