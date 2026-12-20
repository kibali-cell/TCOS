import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'

import { FileAttachments } from '../../components/FileAttachments'
import { api } from '../../lib/api'
import { formatDate, formatDateTime } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import {
  CONCERN_CATEGORIES,
  NOTE_CATEGORIES,
  PLACEMENT_KINDS,
  type AccessGrant,
  type CarePlan,
  type CaseNote,
  type ChildDetail,
  type Concern,
} from './types'

const today = () => new Date().toISOString().slice(0, 10)

/** A small form that posts to the API and reports success or a plain error. */
function PostForm({
  title,
  path,
  button,
  build,
  onDone,
  children,
  initial,
}: {
  title: string
  path: string
  button: string
  build: (values: Record<string, string>) => Record<string, unknown>
  onDone: (response: unknown) => void
  children: (value: Record<string, string>, set: (name: string, v: string) => void) => ReactNode
  initial: Record<string, string>
}) {
  const [values, setValues] = useState(initial)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const response = await api(path, { method: 'POST', body: build(values) })
      setValues(initial)
      onDone(response)
    } catch (e) {
      setError(describeError(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="card" onSubmit={(e) => void submit(e)} aria-label={title}>
      <h3>{title}</h3>
      {children(values, (name, v) => setValues((s) => ({ ...s, [name]: v })))}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <button type="submit" className="button primary" disabled={busy}>
        {button}
      </button>
    </form>
  )
}

function Field({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
    </div>
  )
}

function Decision({ child, onDone }: { child: ChildDetail; onDone: () => void }) {
  const can = useCan()
  const [sent, setSent] = useState<{ id: string; number: string } | null>(null)
  if (!can('children', 'EDIT')) return null
  const waiting = child.status === 'PENDING_ADMISSION'
  const inCare = child.status === 'RESIDENTIAL' || child.status === 'OUTREACH'
  if (!waiting && !inCare) return null
  const done = (response: unknown) => {
    const r = response as { request_id: string; request_number: string }
    setSent({ id: r.request_id, number: r.request_number })
    onDone()
  }
  return (
    <>
      {sent && (
        <div className="notice" role="status">
          Sent to the Executive Director as {sent.number}.{' '}
          <Link to={`/approvals/${sent.id}`}>Open the request</Link>
        </div>
      )}
      {waiting ? (
        <PostForm
          title="Request admission"
          path={`/children/${child.id}/admission/`}
          button="Send for approval"
          initial={{ target_status: 'RESIDENTIAL', admission_date: today(), reason: '' }}
          build={(v) => v}
          onDone={done}
        >
          {(v, set) => (
            <>
              <Field id="adm-kind" label="Admit to">
                <select
                  id="adm-kind"
                  value={v.target_status}
                  onChange={(e) => set('target_status', e.target.value)}
                >
                  <option value="RESIDENTIAL">Residential care</option>
                  <option value="OUTREACH">Outreach</option>
                </select>
              </Field>
              <Field id="adm-date" label="Admission date">
                <input
                  id="adm-date"
                  type="date"
                  value={v.admission_date}
                  max={today()}
                  onChange={(e) => set('admission_date', e.target.value)}
                  required
                />
              </Field>
              <Field id="adm-reason" label="Why and who referred">
                <textarea
                  id="adm-reason"
                  rows={3}
                  value={v.reason}
                  onChange={(e) => set('reason', e.target.value)}
                  required
                />
              </Field>
            </>
          )}
        </PostForm>
      ) : (
        <PostForm
          title="Record an exit or reintegration"
          path={`/children/${child.id}/exit/`}
          button="Send for approval"
          initial={{ target_status: 'REINTEGRATED', exit_date: today(), reason: '' }}
          build={(v) => v}
          onDone={done}
        >
          {(v, set) => (
            <>
              <Field id="exit-kind" label="Outcome">
                <select
                  id="exit-kind"
                  value={v.target_status}
                  onChange={(e) => set('target_status', e.target.value)}
                >
                  <option value="REINTEGRATED">Reintegrated with family</option>
                  <option value="EXITED">Exited</option>
                </select>
              </Field>
              <Field id="exit-date" label="Date">
                <input
                  id="exit-date"
                  type="date"
                  value={v.exit_date}
                  max={today()}
                  onChange={(e) => set('exit_date', e.target.value)}
                  required
                />
              </Field>
              <Field id="exit-reason" label="Reason">
                <textarea
                  id="exit-reason"
                  rows={3}
                  value={v.reason}
                  onChange={(e) => set('reason', e.target.value)}
                  required
                />
              </Field>
            </>
          )}
        </PostForm>
      )}
    </>
  )
}

function Notes({ child }: { child: ChildDetail }) {
  const can = useCan()
  const [notes, setNotes] = useState<CaseNote[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(() => {
    api<{ results: CaseNote[] }>(`/children/${child.id}/notes/`)
      .then((r) => setNotes(r.results))
      .catch((e) => setError(describeError(e)))
  }, [child.id])
  useEffect(load, [load])
  return (
    <section aria-labelledby="notes-h">
      <h2 id="notes-h">Case notes</h2>
      <p className="muted small">
        Notes are never edited or deleted. To fix a mistake, add a correction.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {notes?.length === 0 && <div className="card">No notes yet.</div>}
      {notes?.map((n) => (
        <div className="card" key={n.id}>
          <strong>{n.category}</strong>
          {n.level === 'RESTRICTED' && <span className="badge warn"> Restricted</span>}
          {n.corrects && <span className="muted small"> (correction)</span>}
          <p style={{ whiteSpace: 'pre-wrap' }}>{n.text}</p>
          <p className="muted small">
            {n.author} · {formatDateTime(n.created_at)}
          </p>
        </div>
      ))}
      {can('social_welfare', 'CREATE') && (
        <PostForm
          title="Add a note"
          path={`/children/${child.id}/notes/`}
          button="Add note"
          initial={{ category: NOTE_CATEGORIES[0], text: '', level: 'STANDARD' }}
          build={(v) => v}
          onDone={load}
        >
          {(v, set) => (
            <>
              <Field id="note-cat" label="Kind of note">
                <select
                  id="note-cat"
                  value={v.category}
                  onChange={(e) => set('category', e.target.value)}
                >
                  {NOTE_CATEGORIES.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
              </Field>
              <Field id="note-text" label="Note">
                <textarea
                  id="note-text"
                  rows={4}
                  value={v.text}
                  onChange={(e) => set('text', e.target.value)}
                  required
                />
              </Field>
              {child.tiers.restricted && (
                <Field id="note-level" label="Who can read it">
                  <select
                    id="note-level"
                    value={v.level}
                    onChange={(e) => set('level', e.target.value)}
                  >
                    <option value="STANDARD">Social welfare staff</option>
                    <option value="RESTRICTED">Restricted: named people only</option>
                  </select>
                </Field>
              )}
            </>
          )}
        </PostForm>
      )}
    </section>
  )
}

function Plans({ child }: { child: ChildDetail }) {
  const can = useCan()
  const [plans, setPlans] = useState<CarePlan[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(() => {
    api<{ results: CarePlan[] }>(`/children/${child.id}/plans/`)
      .then((r) => setPlans(r.results))
      .catch((e) => setError(describeError(e)))
  }, [child.id])
  useEffect(load, [load])
  return (
    <section aria-labelledby="plans-h">
      <h2 id="plans-h">Care plans</h2>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {plans?.length === 0 && <div className="card">No care plans yet.</div>}
      {plans?.map((p) => (
        <div className="card" key={p.id}>
          <strong>{p.title}</strong>{' '}
          <span className="badge">{p.status === 'OPEN' ? 'Open' : 'Closed'}</span>
          <p style={{ whiteSpace: 'pre-wrap' }}>{p.goals}</p>
          <p className="muted small">
            Started {formatDate(p.start_date)}
            {p.status === 'OPEN' ? ` · review due ${formatDate(p.review_due)}` : ''}
          </p>
          {p.reviews.map((r) => (
            <p key={r.id} className="small">
              Review on {formatDate(r.reviewed_on)} by {r.reviewer}: {r.outcome}
            </p>
          ))}
          {p.status === 'OPEN' && can('social_welfare', 'EDIT') && (
            <PostForm
              title={`Review ${p.title}`}
              path={`/children/plans/${p.id}/review/`}
              button="Save review"
              initial={{ reviewed_on: today(), outcome: '', next_review: '', close: '' }}
              build={(v) => ({
                reviewed_on: v.reviewed_on,
                outcome: v.outcome,
                next_review: v.next_review || null,
                close: v.close === 'yes',
              })}
              onDone={load}
            >
              {(v, set) => (
                <>
                  <Field id={`rv-date-${p.id}`} label="Review date">
                    <input
                      id={`rv-date-${p.id}`}
                      type="date"
                      value={v.reviewed_on}
                      max={today()}
                      onChange={(e) => set('reviewed_on', e.target.value)}
                      required
                    />
                  </Field>
                  <Field id={`rv-out-${p.id}`} label="Outcome">
                    <textarea
                      id={`rv-out-${p.id}`}
                      rows={3}
                      value={v.outcome}
                      onChange={(e) => set('outcome', e.target.value)}
                      required
                    />
                  </Field>
                  <Field id={`rv-next-${p.id}`} label="Next review (leave empty if closing)">
                    <input
                      id={`rv-next-${p.id}`}
                      type="date"
                      value={v.next_review}
                      onChange={(e) => set('next_review', e.target.value)}
                    />
                  </Field>
                  <label>
                    <input
                      type="checkbox"
                      checked={v.close === 'yes'}
                      onChange={(e) => set('close', e.target.checked ? 'yes' : '')}
                    />{' '}
                    Close this plan
                  </label>
                </>
              )}
            </PostForm>
          )}
        </div>
      ))}
      {can('social_welfare', 'CREATE') && (
        <PostForm
          title="Start a care plan"
          path={`/children/${child.id}/plans/`}
          button="Save plan"
          initial={{ title: '', goals: '', start_date: today(), review_due: '' }}
          build={(v) => v}
          onDone={load}
        >
          {(v, set) => (
            <>
              <Field id="plan-title" label="Title">
                <input
                  id="plan-title"
                  value={v.title}
                  onChange={(e) => set('title', e.target.value)}
                  required
                />
              </Field>
              <Field id="plan-goals" label="Goals">
                <textarea
                  id="plan-goals"
                  rows={4}
                  value={v.goals}
                  onChange={(e) => set('goals', e.target.value)}
                  required
                />
              </Field>
              <Field id="plan-start" label="Start date">
                <input
                  id="plan-start"
                  type="date"
                  value={v.start_date}
                  onChange={(e) => set('start_date', e.target.value)}
                  required
                />
              </Field>
              <Field id="plan-due" label="First review due">
                <input
                  id="plan-due"
                  type="date"
                  value={v.review_due}
                  onChange={(e) => set('review_due', e.target.value)}
                  required
                />
              </Field>
            </>
          )}
        </PostForm>
      )}
    </section>
  )
}

function Safeguarding({ child }: { child: ChildDetail }) {
  const can = useCan()
  const lead = child.tiers.safeguarding_lead
  const [concerns, setConcerns] = useState<Concern[] | null>(null)
  const [grants, setGrants] = useState<AccessGrant[]>([])
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(() => {
    api<{ results: Concern[] }>(`/children/${child.id}/concerns/`)
      .then((r) => setConcerns(r.results))
      .catch((e) => setError(describeError(e)))
    if (lead)
      api<{ results: AccessGrant[] }>(`/children/${child.id}/restricted-access/`)
        .then((r) => setGrants(r.results))
        .catch(() => undefined)
  }, [child.id, lead])
  useEffect(load, [load])
  if (!can('safeguarding', 'CREATE')) return null
  return (
    <section aria-labelledby="sg-h">
      <h2 id="sg-h">Safeguarding</h2>
      <p className="muted small">
        Concerns are seen only by the safeguarding lead, the person who raised them and people the
        lead names. If a child is in immediate danger, act first and record it after.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {concerns?.map((c) => (
        <div className="card" key={c.id}>
          <strong>{c.category}</strong>{' '}
          <span className="badge warn">{c.status.replace('_', ' ').toLowerCase()}</span>
          <p style={{ whiteSpace: 'pre-wrap' }}>{c.summary}</p>
          <p className="muted small">
            Raised by {c.reported_by} · {formatDateTime(c.reported_at)}
          </p>
          {c.updates.map((u, i) => (
            <p key={i} className="small">
              {u.author} ({formatDateTime(u.created_at)}): {u.text}
            </p>
          ))}
          {can('safeguarding', 'EDIT') && c.status !== 'CLOSED' && (
            <PostForm
              title="Update this concern"
              path={`/children/concerns/${c.id}/update/`}
              button="Save update"
              initial={{ text: '', status: '' }}
              build={(v) => (v.status ? v : { text: v.text })}
              onDone={load}
            >
              {(v, set) => (
                <>
                  <Field id={`cu-text-${c.id}`} label="What happened">
                    <textarea
                      id={`cu-text-${c.id}`}
                      rows={3}
                      value={v.text}
                      onChange={(e) => set('text', e.target.value)}
                      required
                    />
                  </Field>
                  <Field id={`cu-st-${c.id}`} label="Status">
                    <select
                      id={`cu-st-${c.id}`}
                      value={v.status}
                      onChange={(e) => set('status', e.target.value)}
                    >
                      <option value="">Keep as it is</option>
                      <option value="UNDER_REVIEW">Under review</option>
                      <option value="CLOSED">Close it</option>
                    </select>
                  </Field>
                </>
              )}
            </PostForm>
          )}
        </div>
      ))}
      <PostForm
        title="Raise a concern"
        path={`/children/${child.id}/concerns/`}
        button="Raise concern"
        initial={{ category: CONCERN_CATEGORIES[0], summary: '' }}
        build={(v) => v}
        onDone={load}
      >
        {(v, set) => (
          <>
            <Field id="cn-cat" label="Kind of concern">
              <select
                id="cn-cat"
                value={v.category}
                onChange={(e) => set('category', e.target.value)}
              >
                {CONCERN_CATEGORIES.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </Field>
            <Field id="cn-sum" label="What you saw or were told">
              <textarea
                id="cn-sum"
                rows={4}
                value={v.summary}
                onChange={(e) => set('summary', e.target.value)}
                required
              />
            </Field>
          </>
        )}
      </PostForm>
      {lead && (
        <div className="card">
          <h3>Who may see restricted records for this child</h3>
          {grants.length === 0 && <p className="muted">Only you, as safeguarding lead.</p>}
          {grants.map((g) => (
            <p key={g.id}>
              {g.user_name} <span className="muted small">({g.reason})</span>{' '}
              <button
                type="button"
                className="button"
                onClick={() =>
                  void api(`/children/restricted-access/${g.id}/revoke/`, {
                    method: 'POST',
                    body: {},
                  }).then(load)
                }
              >
                Remove access
              </button>
            </p>
          ))}
          <PostForm
            title="Name a person"
            path={`/children/${child.id}/restricted-access/`}
            button="Give access"
            initial={{ user: '', reason: '' }}
            build={(v) => v}
            onDone={load}
          >
            {(v, set) => (
              <>
                <Field id="ra-user" label="Staff member's username">
                  <input
                    id="ra-user"
                    value={v.user}
                    onChange={(e) => set('user', e.target.value.trim())}
                    required
                  />
                </Field>
                <Field id="ra-reason" label="Why they need to see it">
                  <input
                    id="ra-reason"
                    value={v.reason}
                    onChange={(e) => set('reason', e.target.value)}
                    required
                  />
                </Field>
              </>
            )}
          </PostForm>
        </div>
      )}
    </section>
  )
}

export function ChildDetailPage() {
  const { id } = useParams()
  const can = useCan()
  const [child, setChild] = useState<ChildDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(() => {
    api<ChildDetail>(`/children/${id}/`)
      .then((c) => {
        setChild(c)
        setError(null)
      })
      .catch((e) => setError(describeError(e)))
  }, [id])
  useEffect(load, [load])

  if (error)
    return (
      <>
        <p>
          <Link to="/children">← Children</Link>
        </p>
        <p role="alert" className="form-error">
          {error}
        </p>
      </>
    )
  if (!child) return <p>Loading…</p>
  const welfare = child.tiers.welfare

  return (
    <>
      <p>
        <Link to="/children">← Children</Link>
      </p>
      <h1>
        {child.first_name} {child.last_name}
      </h1>
      <div className="card">
        <p>
          <strong>{child.admission_number}</strong> · {child.status_label}
        </p>
        <p>
          Born {formatDate(child.date_of_birth)}
          {child.dob_estimated ? ' (estimate)' : ''} · {child.sex === 'F' ? 'Female' : 'Male'}
          {child.admitted_on ? ` · admitted ${formatDate(child.admitted_on)}` : ''}
        </p>
        {child.exited_on && (
          <p>
            Left on {formatDate(child.exited_on)}. {child.exit_reason}
          </p>
        )}
        {!welfare && (
          <p className="muted small">
            You can see the basic details only. Welfare records are for social welfare staff.
          </p>
        )}
      </div>

      {welfare && (
        <>
          <Decision child={child} onDone={load} />

          <section aria-labelledby="bg-h">
            <h2 id="bg-h">Background</h2>
            <div className="card">
              <p style={{ whiteSpace: 'pre-wrap' }}>
                {child.background || 'Nothing recorded yet.'}
              </p>
            </div>
          </section>

          <section aria-labelledby="fam-h">
            <h2 id="fam-h">Family and guardians</h2>
            {child.guardians?.length === 0 && <div className="card">No guardians recorded.</div>}
            {child.guardians?.map((g) => (
              <div className="card" key={g.id}>
                <strong>{g.name}</strong> · {g.relationship}
                {g.is_primary && <span className="badge"> Primary</span>}
                <p className="muted small">
                  {[g.phone, g.address].filter(Boolean).join(' · ')}
                  {g.notes ? ` · ${g.notes}` : ''}
                </p>
              </div>
            ))}
            {can('social_welfare', 'CREATE') && (
              <PostForm
                title="Add a guardian or family contact"
                path={`/children/${child.id}/guardians/`}
                button="Add contact"
                initial={{ name: '', relationship: '', phone: '', address: '', is_primary: '' }}
                build={(v) => ({ ...v, is_primary: v.is_primary === 'yes' })}
                onDone={load}
              >
                {(v, set) => (
                  <>
                    <Field id="g-name" label="Name">
                      <input
                        id="g-name"
                        value={v.name}
                        onChange={(e) => set('name', e.target.value)}
                        required
                      />
                    </Field>
                    <Field id="g-rel" label="Relationship to the child">
                      <input
                        id="g-rel"
                        value={v.relationship}
                        onChange={(e) => set('relationship', e.target.value)}
                        required
                      />
                    </Field>
                    <Field id="g-phone" label="Phone">
                      <input
                        id="g-phone"
                        value={v.phone}
                        onChange={(e) => set('phone', e.target.value)}
                      />
                    </Field>
                    <Field id="g-addr" label="Address">
                      <input
                        id="g-addr"
                        value={v.address}
                        onChange={(e) => set('address', e.target.value)}
                      />
                    </Field>
                    <label>
                      <input
                        type="checkbox"
                        checked={v.is_primary === 'yes'}
                        onChange={(e) => set('is_primary', e.target.checked ? 'yes' : '')}
                      />{' '}
                      Primary contact
                    </label>
                  </>
                )}
              </PostForm>
            )}
          </section>

          <section aria-labelledby="pl-h">
            <h2 id="pl-h">Placements</h2>
            {child.placements?.length === 0 && <div className="card">No placements yet.</div>}
            {child.placements?.map((p) => (
              <div className="card" key={p.id}>
                <strong>{p.kind_label}</strong> · {formatDate(p.start_date)} to{' '}
                {p.end_date ? formatDate(p.end_date) : 'now'}
                <p className="muted small">{[p.place, p.reason].filter(Boolean).join(' · ')}</p>
              </div>
            ))}
            {can('social_welfare', 'CREATE') && child.status !== 'PENDING_ADMISSION' && (
              <PostForm
                title="Record a placement"
                path={`/children/${child.id}/placements/`}
                button="Add placement"
                initial={{
                  kind: 'RESIDENTIAL',
                  start_date: today(),
                  end_date: '',
                  place: '',
                  reason: '',
                }}
                build={(v) => ({ ...v, end_date: v.end_date || null })}
                onDone={load}
              >
                {(v, set) => (
                  <>
                    <Field id="pl-kind" label="Kind">
                      <select
                        id="pl-kind"
                        value={v.kind}
                        onChange={(e) => set('kind', e.target.value)}
                      >
                        {PLACEMENT_KINDS.map(([value, label]) => (
                          <option key={value} value={value}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field id="pl-start" label="From">
                      <input
                        id="pl-start"
                        type="date"
                        value={v.start_date}
                        onChange={(e) => set('start_date', e.target.value)}
                        required
                      />
                    </Field>
                    <Field id="pl-end" label="Until (leave empty if it continues)">
                      <input
                        id="pl-end"
                        type="date"
                        value={v.end_date}
                        onChange={(e) => set('end_date', e.target.value)}
                      />
                    </Field>
                    <Field id="pl-place" label="Where">
                      <input
                        id="pl-place"
                        value={v.place}
                        onChange={(e) => set('place', e.target.value)}
                      />
                    </Field>
                  </>
                )}
              </PostForm>
            )}
          </section>

          <Notes child={child} />
          <Plans child={child} />

          <FileAttachments
            parentType="child"
            parentId={child.id}
            files={child.attachments ?? []}
            canAttach={child.can_attach_files ?? false}
            onChange={load}
          />
        </>
      )}

      <Safeguarding child={child} />
    </>
  )
}
