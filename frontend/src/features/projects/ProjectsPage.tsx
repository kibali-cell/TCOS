import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate, formatTzs } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import { today } from '../children/today'

interface Row {
  id: string
  number: string
  title: string
  status: string
  status_label: string
  manager: string
  planned_start: string
  planned_end: string
  budget_tzs: number | null
  request_id: string | null
}
interface Milestone {
  id: string
  title: string
  due_date: string
  status: string
  status_label: string
  completed_on: string | null
  note: string
  overdue: boolean
}
interface Note {
  id: string
  text: string
  percent_complete: number | null
  recorded_by: string
  created_at: string
}
interface Detail extends Row {
  objective: string
  actual_start: string | null
  closed_on: string | null
  closing_note: string
  beneficiary_estimate: number | null
  spent_tzs: number
  percent_complete: number | null
  milestones: Milestone[]
  notes: Note[]
}
interface Summary {
  planned: number
  active: number
  on_hold: number
  completed: number
  overdue_milestones: number
  live_budget_tzs: number
  live_spent_tzs: number
  note: string
}

export function ProjectsPage() {
  const can = useCan()
  const [rows, setRows] = useState<Row[] | null>(null)
  const [summary, setSummary] = useState<Summary | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [detail, setDetail] = useState<Detail | null>(null)
  const [asked, setAsked] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    const fail = (e: unknown) => setError(describeError(e))
    api<{ results: Row[] }>('/projects/projects/?')
      .then((r) => setRows(r.results))
      .catch(fail)
    api<Summary>('/projects/summary/').then(setSummary).catch(fail)
    if (selected) api<Detail>(`/projects/projects/${selected}/`).then(setDetail).catch(fail)
  }, [selected])
  useEffect(load, [load])

  async function act(path: string, body: unknown, askedAfter = false) {
    setError(null)
    try {
      const r = await api<{ request_id?: string }>(path, { method: 'POST', body })
      if (askedAfter && r.request_id) setAsked(r.request_id)
      load()
    } catch (e) {
      setError(describeError(e))
    }
  }
  function ask(label: string, path: string, askedAfter = false) {
    const reason = window.prompt(label)
    if (reason) void act(path, { reason }, askedAfter)
  }

  const writable = can('projects', 'CREATE')
  const editable = can('projects', 'EDIT')
  const open = detail && ['ACTIVE', 'ON_HOLD'].includes(detail.status)

  return (
    <>
      <h1>Project Management</h1>
      <p className="muted">
        A project starts and closes only when the Executive Director approves. Do not name children
        in project records; use an estimated number of beneficiaries.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {asked && (
        <p role="status" className="card">
          Sent for approval. <Link to={`/approvals/${asked}`}>Open the request</Link>
        </p>
      )}

      {summary && (
        <section className="card" aria-label="Project summary">
          <h2>Overview</h2>
          <p>
            {summary.active} active, {summary.on_hold} on hold, {summary.planned} planned,{' '}
            {summary.completed} completed. {summary.overdue_milestones} milestone(s) overdue.
          </p>
          <p>
            Running projects: budget {formatTzs(summary.live_budget_tzs)}, spent so far{' '}
            {formatTzs(summary.live_spent_tzs)}.
          </p>
          <p className="muted small">{summary.note}</p>
        </section>
      )}

      <section className="card" aria-label="Projects">
        <h2>Projects</h2>
        {rows === null ? (
          <p className="muted">Loading…</p>
        ) : rows.length === 0 ? (
          <p className="muted">No projects yet.</p>
        ) : (
          <ul className="plain-list">
            {rows.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    setSelected(p.id)
                    setDetail(null)
                  }}
                >
                  {p.number} · {p.title}
                </button>{' '}
                <span className="badge">{p.status_label}</span> · {p.manager} ·{' '}
                {formatDate(p.planned_start)} to {formatDate(p.planned_end)}
                {p.request_id && (
                  <>
                    {' '}
                    · <Link to={`/approvals/${p.request_id}`}>waiting for approval</Link>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {writable && (
        <PostForm
          title="Plan a project"
          path="/projects/projects/"
          button="Create project"
          onDone={load}
          initial={{
            title: '',
            objective: '',
            planned_start: today(),
            planned_end: '',
            budget_tzs: '',
            beneficiary_estimate: '',
          }}
          build={(v) => ({
            title: v.title,
            objective: v.objective,
            planned_start: v.planned_start,
            planned_end: v.planned_end,
            budget_tzs: v.budget_tzs ? Number(v.budget_tzs) : null,
            beneficiary_estimate: v.beneficiary_estimate ? Number(v.beneficiary_estimate) : null,
          })}
        >
          {(v, set) => (
            <>
              <Field id="pj-title" label="Title">
                <input
                  id="pj-title"
                  value={v.title}
                  onChange={(e) => set('title', e.target.value)}
                  required
                />
              </Field>
              <Field id="pj-obj" label="Objective">
                <input
                  id="pj-obj"
                  value={v.objective}
                  onChange={(e) => set('objective', e.target.value)}
                  required
                />
              </Field>
              <Field id="pj-start" label="Planned start">
                <input
                  id="pj-start"
                  type="date"
                  value={v.planned_start}
                  onChange={(e) => set('planned_start', e.target.value)}
                  required
                />
              </Field>
              <Field id="pj-end" label="Planned end">
                <input
                  id="pj-end"
                  type="date"
                  value={v.planned_end}
                  onChange={(e) => set('planned_end', e.target.value)}
                  required
                />
              </Field>
              <Field id="pj-budget" label="Planned budget (TZS, optional)">
                <input
                  id="pj-budget"
                  inputMode="numeric"
                  value={v.budget_tzs}
                  onChange={(e) => set('budget_tzs', e.target.value.replace(/\D/g, ''))}
                />
              </Field>
              <Field id="pj-ben" label="Estimated number of beneficiaries (optional)">
                <input
                  id="pj-ben"
                  inputMode="numeric"
                  value={v.beneficiary_estimate}
                  onChange={(e) => set('beneficiary_estimate', e.target.value.replace(/\D/g, ''))}
                />
              </Field>
            </>
          )}
        </PostForm>
      )}

      {selected && detail && (
        <section className="card" aria-label={`Project ${detail.number}`}>
          <h2>
            {detail.number} · {detail.title}
          </h2>
          <p>
            <span className="badge">{detail.status_label}</span> · Manager {detail.manager}
            {detail.percent_complete !== null && <> · {detail.percent_complete}% complete</>}
          </p>
          <p>{detail.objective}</p>
          <p>
            Budget {detail.budget_tzs === null ? 'not set' : formatTzs(detail.budget_tzs)} · charged
            so far {formatTzs(detail.spent_tzs)}
            {detail.beneficiary_estimate !== null && (
              <> · about {detail.beneficiary_estimate} beneficiaries (estimate)</>
            )}
          </p>
          {detail.closing_note && <p>Closing note: {detail.closing_note}</p>}

          {editable && !detail.request_id && (
            <p>
              {detail.status === 'PLANNED' && (
                <>
                  <button
                    type="button"
                    className="button primary"
                    onClick={() => void act(`/projects/projects/${detail.id}/start/`, {}, true)}
                  >
                    Ask the Executive Director to approve the start
                  </button>{' '}
                  <button
                    type="button"
                    className="button"
                    onClick={() =>
                      ask(
                        'Why is this project cancelled?',
                        `/projects/projects/${detail.id}/cancel/`,
                      )
                    }
                  >
                    Cancel project
                  </button>
                </>
              )}
              {detail.status === 'ACTIVE' && (
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    ask('Why is it put on hold?', `/projects/projects/${detail.id}/hold/`)
                  }
                >
                  Put on hold
                </button>
              )}
              {detail.status === 'ON_HOLD' && (
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    ask('Why is it resumed?', `/projects/projects/${detail.id}/resume/`)
                  }
                >
                  Resume
                </button>
              )}{' '}
              {open && (
                <>
                  <button
                    type="button"
                    className="button"
                    onClick={() => {
                      const note = window.prompt('Closing note: what was achieved?')
                      if (note)
                        void act(
                          `/projects/projects/${detail.id}/close/`,
                          { outcome: 'COMPLETED', note },
                          true,
                        )
                    }}
                  >
                    Ask to close as completed
                  </button>{' '}
                  <button
                    type="button"
                    className="button"
                    onClick={() => {
                      const note = window.prompt('Why is it ended early?')
                      if (note)
                        void act(
                          `/projects/projects/${detail.id}/close/`,
                          { outcome: 'TERMINATED', note },
                          true,
                        )
                    }}
                  >
                    Ask to end early
                  </button>
                </>
              )}
            </p>
          )}

          <h3>Milestones</h3>
          {detail.milestones.length === 0 ? (
            <p className="muted small">None yet. Add one before asking to start.</p>
          ) : (
            <ul className="plain-list">
              {detail.milestones.map((m) => (
                <li key={m.id}>
                  {m.title}, due {formatDate(m.due_date)} · <strong>{m.status_label}</strong>
                  {m.overdue && <span className="badge warn"> Overdue</span>}
                  {m.completed_on && <> on {formatDate(m.completed_on)}</>}
                  {m.note && <> · {m.note}</>}
                  {editable && m.status === 'PENDING' && (
                    <>
                      {' '}
                      {detail.status === 'ACTIVE' && (
                        <button
                          type="button"
                          className="button"
                          onClick={() =>
                            void act(`/projects/milestones/${m.id}/`, { action: 'complete' })
                          }
                        >
                          Mark done
                        </button>
                      )}{' '}
                      <button
                        type="button"
                        className="button"
                        onClick={() => {
                          const note = window.prompt('Why is this milestone dropped?')
                          if (note)
                            void act(`/projects/milestones/${m.id}/`, { action: 'drop', note })
                        }}
                      >
                        Drop
                      </button>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}

          <h3>Progress log</h3>
          {detail.notes.length === 0 ? (
            <p className="muted small">No notes yet.</p>
          ) : (
            <ul className="plain-list">
              {detail.notes.map((n) => (
                <li key={n.id}>
                  {formatDate(n.created_at.slice(0, 10))} · {n.recorded_by}: {n.text}
                  {n.percent_complete !== null && <> ({n.percent_complete}%)</>}
                </li>
              ))}
            </ul>
          )}

          {editable && !['COMPLETED', 'TERMINATED', 'CANCELLED'].includes(detail.status) && (
            <PostForm
              title="Add a milestone"
              path="/projects/milestones/"
              button="Add milestone"
              onDone={load}
              initial={{ title: '', due_date: '' }}
              build={(v) => ({ ...v, project: detail.id })}
            >
              {(v, set) => (
                <>
                  <Field id="ms-title" label="Milestone">
                    <input
                      id="ms-title"
                      value={v.title}
                      onChange={(e) => set('title', e.target.value)}
                      required
                    />
                  </Field>
                  <Field id="ms-due" label="Due date">
                    <input
                      id="ms-due"
                      type="date"
                      value={v.due_date}
                      onChange={(e) => set('due_date', e.target.value)}
                      required
                    />
                  </Field>
                </>
              )}
            </PostForm>
          )}
          {editable && open && (
            <PostForm
              title="Add a progress note"
              path="/projects/notes/"
              button="Add note"
              onDone={load}
              initial={{ text: '', percent_complete: '' }}
              build={(v) => ({
                project: detail.id,
                text: v.text,
                percent_complete: v.percent_complete ? Number(v.percent_complete) : null,
              })}
            >
              {(v, set) => (
                <>
                  <Field id="pn-text" label="What has happened">
                    <input
                      id="pn-text"
                      value={v.text}
                      onChange={(e) => set('text', e.target.value)}
                      required
                    />
                  </Field>
                  <Field id="pn-pct" label="Percent complete (optional)">
                    <input
                      id="pn-pct"
                      inputMode="numeric"
                      value={v.percent_complete}
                      onChange={(e) => set('percent_complete', e.target.value.replace(/\D/g, ''))}
                    />
                  </Field>
                </>
              )}
            </PostForm>
          )}
        </section>
      )}
    </>
  )
}
