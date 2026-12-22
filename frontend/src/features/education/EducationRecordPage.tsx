import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { FileAttachments } from '../../components/FileAttachments'
import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import { today } from '../children/today'
import type { AssessmentType, EducationRecord, School } from './types'

const YEAR = new Date().getFullYear()

function ProfileForm({ record, onDone }: { record: EducationRecord; onDone: () => void }) {
  const p = record.profile
  const [v, setV] = useState({
    previous_schooling: p.previous_schooling,
    learning_needs: p.learning_needs,
    support_plan: p.support_plan,
    aspirations: p.aspirations,
  })
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const fields: [keyof typeof v, string][] = [
    ['previous_schooling', 'Schooling before admission'],
    ['learning_needs', 'Learning needs'],
    ['support_plan', 'Support plan'],
    ['aspirations', 'Hopes and interests'],
  ]
  return (
    <form
      className="card"
      aria-label="Education summary"
      onSubmit={(e) => {
        e.preventDefault()
        setError(null)
        setSaved(false)
        api(`/education/children/${record.child.id}/profile/`, {
          method: 'PATCH',
          body: { ...v, version: p.version || undefined },
        })
          .then(() => {
            setSaved(true)
            onDone()
          })
          .catch((err) => setError(describeError(err)))
      }}
    >
      {fields.map(([name, label]) => (
        <Field key={name} id={`p-${name}`} label={label}>
          <input
            id={`p-${name}`}
            value={v[name]}
            onChange={(e) => setV((s) => ({ ...s, [name]: e.target.value }))}
          />
        </Field>
      ))}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {saved && <p role="status">Saved.</p>}
      <button type="submit" className="button primary">
        Save education summary
      </button>
    </form>
  )
}

export function EducationRecordPage() {
  const { id } = useParams()
  const can = useCan()
  const [record, setRecord] = useState<EducationRecord | null>(null)
  const [schools, setSchools] = useState<School[]>([])
  const [kinds, setKinds] = useState<AssessmentType[]>([])
  const [error, setError] = useState<string | null>(null)
  const [ending, setEnding] = useState<string | null>(null)
  const load = useCallback(() => {
    api<EducationRecord>(`/education/children/${id}/`)
      .then((r) => {
        setRecord(r)
        setError(null)
      })
      .catch((e) => setError(describeError(e)))
  }, [id])
  useEffect(load, [load])
  useEffect(() => {
    api<{ results: School[] }>('/education/schools/')
      .then((r) => setSchools(r.results))
      .catch(() => setSchools([]))
    api<{ results: AssessmentType[] }>('/education/assessment-types/')
      .then((r) => setKinds(r.results))
      .catch(() => setKinds([]))
  }, [])

  if (error)
    return (
      <>
        <p>
          <Link to="/education">← Education</Link>
        </p>
        <p role="alert" className="form-error">
          {error}
        </p>
      </>
    )
  if (!record) return <p>Loading…</p>
  const c = record.child
  const base = `/education/children/${c.id}`
  const write = can('education', 'CREATE')
  const active = record.enrolments.filter((e) => e.status === 'ACTIVE')
  const termOptions = (
    <>
      <option value="1">Term 1</option>
      <option value="2">Term 2</option>
      <option value="3">Term 3</option>
    </>
  )
  const enrolmentOptions = (
    <>
      {record.enrolments.map((e) => (
        <option key={e.id} value={e.id}>
          {e.school}, {e.class_name} ({e.year})
        </option>
      ))}
    </>
  )

  return (
    <>
      <p>
        <Link to="/education">← Education</Link>
      </p>
      <h1>
        {c.first_name} {c.last_name}
      </h1>
      <div className="card">
        <p>
          <strong>{c.admission_number}</strong> · {c.status_label}
        </p>
        <p>
          Born {formatDate(c.date_of_birth)}
          {c.dob_estimated ? ' (estimate)' : ''} · {c.sex === 'F' ? 'Female' : 'Male'}
        </p>
      </div>

      <section aria-labelledby="sum-h">
        <h2 id="sum-h">Education summary</h2>
        {can('education', 'EDIT') ? (
          <ProfileForm key={record.profile.version} record={record} onDone={load} />
        ) : (
          <div className="card">
            <p>Learning needs: {record.profile.learning_needs || 'none recorded'}</p>
            <p>Support plan: {record.profile.support_plan || 'none recorded'}</p>
          </div>
        )}
      </section>

      <section aria-labelledby="enr-h">
        <h2 id="enr-h">Schools attended</h2>
        {record.enrolments.length === 0 && <div className="card">Not enrolled anywhere.</div>}
        {record.enrolments.map((e) => (
          <div className="card" key={e.id}>
            <strong>{e.school}</strong> · {e.class_name} · {e.year}{' '}
            <span className="badge">{e.status_label}</span>
            <p className="muted small">
              From {formatDate(e.started_on)}
              {e.ended_on ? ` to ${formatDate(e.ended_on)}: ${e.end_reason}` : ''}
            </p>
            {e.status === 'ACTIVE' && can('education', 'EDIT') && ending !== e.id && (
              <button type="button" className="button" onClick={() => setEnding(e.id)}>
                End this enrolment
              </button>
            )}
            {ending === e.id && (
              <PostForm
                title="End this enrolment"
                path={`/education/enrolments/${e.id}/end/`}
                button="Confirm"
                initial={{ status: 'COMPLETED', ended_on: today(), reason: '' }}
                build={(v) => v}
                onDone={() => {
                  setEnding(null)
                  load()
                }}
              >
                {(v, set) => (
                  <>
                    <Field id="end-status" label="Outcome">
                      <select
                        id="end-status"
                        value={v.status}
                        onChange={(x) => set('status', x.target.value)}
                      >
                        <option value="COMPLETED">Completed</option>
                        <option value="TRANSFERRED">Transferred to another school</option>
                        <option value="WITHDRAWN">Withdrawn</option>
                      </select>
                    </Field>
                    <Field id="end-date" label="Ended on">
                      <input
                        id="end-date"
                        type="date"
                        max={today()}
                        value={v.ended_on}
                        onChange={(x) => set('ended_on', x.target.value)}
                        required
                      />
                    </Field>
                    <Field id="end-reason" label="Reason">
                      <input
                        id="end-reason"
                        value={v.reason}
                        onChange={(x) => set('reason', x.target.value)}
                        required
                      />
                    </Field>
                  </>
                )}
              </PostForm>
            )}
          </div>
        ))}
        {write && active.length === 0 && (
          <PostForm
            title="Enrol in a school"
            path={`${base}/enrolments/`}
            button="Enrol"
            initial={{ school: '', class_name: '', year: String(YEAR), started_on: today() }}
            build={(v) => ({ ...v, year: Number(v.year) })}
            onDone={load}
          >
            {(v, set) => (
              <>
                <Field id="e-school" label="School">
                  <select
                    id="e-school"
                    value={v.school}
                    onChange={(x) => set('school', x.target.value)}
                    required
                  >
                    <option value="">Choose a school</option>
                    {schools.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field id="e-class" label="Class or grade">
                  <input
                    id="e-class"
                    value={v.class_name}
                    onChange={(x) => set('class_name', x.target.value)}
                    required
                  />
                </Field>
                <Field id="e-year" label="School year">
                  <input
                    id="e-year"
                    inputMode="numeric"
                    value={v.year}
                    onChange={(x) => set('year', x.target.value)}
                    required
                  />
                </Field>
                <Field id="e-start" label="Started on">
                  <input
                    id="e-start"
                    type="date"
                    max={today()}
                    value={v.started_on}
                    onChange={(x) => set('started_on', x.target.value)}
                    required
                  />
                </Field>
              </>
            )}
          </PostForm>
        )}
      </section>

      <section aria-labelledby="res-h">
        <h2 id="res-h">Results</h2>
        {record.assessments.length === 0 && <div className="card">No results recorded.</div>}
        {record.assessments.length > 0 && (
          <table className="audit-table">
            <thead>
              <tr>
                <th>Year and term</th>
                <th>Subject</th>
                <th>Type</th>
                <th>Score</th>
                <th>Teacher remarks</th>
              </tr>
            </thead>
            <tbody>
              {record.assessments.map((a) => (
                <tr key={a.id}>
                  <td data-label="Year and term">
                    {a.year}, term {a.term}
                  </td>
                  <td data-label="Subject">{a.subject}</td>
                  <td data-label="Type">{a.assessment_type ?? ''}</td>
                  <td data-label="Score">
                    {a.score}/{a.max_score}
                    {a.grade ? ` · grade ${a.grade}` : ''}
                    {a.grade_scale ? ` (${a.grade_scale})` : ''}
                    {a.corrects ? ' · correction' : ''}
                  </td>
                  <td data-label="Teacher remarks">{a.remarks}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {write && record.enrolments.length > 0 && (
          <PostForm
            title="Record a result"
            path={`${base}/assessments/`}
            button="Save result"
            initial={{
              enrolment: record.enrolments[0].id,
              year: String(YEAR),
              term: '1',
              assessment_type: kinds[0]?.id ?? '',
              subject: '',
              score: '',
              max_score: '100',
              remarks: '',
            }}
            build={(v) => ({ ...v, year: Number(v.year), term: Number(v.term) })}
            onDone={load}
          >
            {(v, set) => (
              <>
                <Field id="a-enr" label="School">
                  <select
                    id="a-enr"
                    value={v.enrolment}
                    onChange={(x) => set('enrolment', x.target.value)}
                  >
                    {enrolmentOptions}
                  </select>
                </Field>
                <Field id="a-year" label="Year">
                  <input
                    id="a-year"
                    inputMode="numeric"
                    value={v.year}
                    onChange={(x) => set('year', x.target.value)}
                    required
                  />
                </Field>
                <Field id="a-term" label="Term">
                  <select id="a-term" value={v.term} onChange={(x) => set('term', x.target.value)}>
                    {termOptions}
                  </select>
                </Field>
                <Field id="a-type" label="Assessment type">
                  <select
                    id="a-type"
                    value={v.assessment_type}
                    onChange={(x) => set('assessment_type', x.target.value)}
                    required
                  >
                    {kinds.map((k) => (
                      <option key={k.id} value={k.id}>
                        {k.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field id="a-subject" label="Subject">
                  <input
                    id="a-subject"
                    value={v.subject}
                    onChange={(x) => set('subject', x.target.value)}
                    required
                  />
                </Field>
                <Field id="a-score" label="Score">
                  <input
                    id="a-score"
                    inputMode="decimal"
                    value={v.score}
                    onChange={(x) => set('score', x.target.value)}
                    required
                  />
                </Field>
                <Field id="a-max" label="Out of">
                  <input
                    id="a-max"
                    inputMode="decimal"
                    value={v.max_score}
                    onChange={(x) => set('max_score', x.target.value)}
                    required
                  />
                </Field>
                <Field id="a-remarks" label="Teacher remarks (optional)">
                  <input
                    id="a-remarks"
                    value={v.remarks}
                    onChange={(x) => set('remarks', x.target.value)}
                  />
                </Field>
              </>
            )}
          </PostForm>
        )}
      </section>

      <section aria-labelledby="att-h">
        <h2 id="att-h">Attendance</h2>
        {record.attendance.length === 0 && <div className="card">None recorded.</div>}
        {record.attendance.map((a) => (
          <div className="card" key={a.id}>
            {a.year}, term {a.term}: present {a.days_present} of {a.days_open} days
            {a.percent !== null ? ` (${a.percent}%)` : ''}
          </div>
        ))}
        {write && record.enrolments.length > 0 && (
          <PostForm
            title="Record attendance for a term"
            path={`${base}/attendance/`}
            button="Save attendance"
            initial={{
              enrolment: record.enrolments[0].id,
              year: String(YEAR),
              term: '1',
              days_open: '',
              days_present: '',
            }}
            build={(v) => ({
              enrolment: v.enrolment,
              year: Number(v.year),
              term: Number(v.term),
              days_open: Number(v.days_open),
              days_present: Number(v.days_present),
            })}
            onDone={load}
          >
            {(v, set) => (
              <>
                <Field id="t-enr" label="School">
                  <select
                    id="t-enr"
                    value={v.enrolment}
                    onChange={(x) => set('enrolment', x.target.value)}
                  >
                    {enrolmentOptions}
                  </select>
                </Field>
                <Field id="t-year" label="Year">
                  <input
                    id="t-year"
                    inputMode="numeric"
                    value={v.year}
                    onChange={(x) => set('year', x.target.value)}
                    required
                  />
                </Field>
                <Field id="t-term" label="Term">
                  <select id="t-term" value={v.term} onChange={(x) => set('term', x.target.value)}>
                    {termOptions}
                  </select>
                </Field>
                <Field id="t-open" label="Days the school was open">
                  <input
                    id="t-open"
                    inputMode="numeric"
                    value={v.days_open}
                    onChange={(x) => set('days_open', x.target.value)}
                    required
                  />
                </Field>
                <Field id="t-present" label="Days the child was present">
                  <input
                    id="t-present"
                    inputMode="numeric"
                    value={v.days_present}
                    onChange={(x) => set('days_present', x.target.value)}
                    required
                  />
                </Field>
              </>
            )}
          </PostForm>
        )}
      </section>

      <section aria-labelledby="doc-h">
        <h2 id="doc-h">Report cards and certificates</h2>
        <FileAttachments
          parentType="child_education"
          parentId={c.id}
          files={record.attachments}
          canAttach={record.can_attach_files}
          onChange={load}
        />
      </section>
    </>
  )
}
