import { useCallback, useEffect, useState } from 'react'

import { api } from '../../lib/api'
import { formatDate, formatTzs } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import { today } from '../children/today'

interface DonorRow {
  id: string
  number: string
  kind_label: string
  name: string
  country: string
  prefers_anonymity: boolean
  consent_to_contact: boolean
}
interface Pledge {
  id: string
  number: string
  amount_tzs: number
  received_tzs: number
  outstanding_tzs: number
  due_date: string | null
  restricted: boolean
  designated_purpose: string
  status: string
  status_label: string
}
interface Gift {
  id: string
  number: string
  amount_tzs: number
  received_on: string
  restricted: boolean
  designated_purpose: string
  status: string
  status_label: string
  ledger_entry_number: string
}
interface Comm {
  id: string
  kind_label: string
  channel: string
  sent_on: string
  summary: string
}
interface DonorDetail extends DonorRow {
  contact_person: string
  email: string
  phone: string
  address: string
  notes: string
  consent_recorded_on: string | null
  pledges: Pledge[]
  contributions: Gift[]
  communications: Comm[]
}
interface Summary {
  year: number
  confirmed_tzs: number
  restricted_tzs: number
  unrestricted_tzs: number
  gifts_confirmed: number
  gifts_waiting_for_finance: number
  pledges_outstanding_tzs: number
  pledges_overdue: number
  donors: number
  note: string
}

function Purpose({
  v,
  set,
  id,
}: {
  v: Record<string, string>
  set: (k: string, value: string) => void
  id: string
}) {
  return (
    <>
      <label className="check">
        <input
          type="checkbox"
          checked={v.restricted === 'yes'}
          onChange={(e) => set('restricted', e.target.checked ? 'yes' : '')}
        />{' '}
        Restricted: the donor designated what it must be used for
      </label>
      {v.restricted === 'yes' && (
        <Field id={`${id}-purpose`} label="Designated purpose">
          <input
            id={`${id}-purpose`}
            value={v.designated_purpose}
            onChange={(e) => set('designated_purpose', e.target.value)}
            required
          />
        </Field>
      )}
    </>
  )
}

export function DonorsPage() {
  const can = useCan()
  const [rows, setRows] = useState<DonorRow[] | null>(null)
  const [summary, setSummary] = useState<Summary | null>(null)
  const [q, setQ] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [detail, setDetail] = useState<DonorDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    const fail = (e: unknown) => setError(describeError(e))
    const query = new URLSearchParams()
    if (q.trim()) query.set('q', q.trim())
    api<{ results: DonorRow[] }>(`/donors/donors/?${query.toString()}`)
      .then((r) => setRows(r.results))
      .catch(fail)
    api<Summary>('/donors/summary/').then(setSummary).catch(fail)
    if (selected) {
      api<DonorDetail>(`/donors/donors/${selected}/`).then(setDetail).catch(fail)
    }
  }, [q, selected])
  useEffect(load, [load])

  async function act(path: string, body: unknown, method: 'POST' | 'PATCH' = 'POST') {
    setError(null)
    try {
      await api(path, { method, body })
      load()
    } catch (e) {
      setError(describeError(e))
    }
  }

  const writable = can('donors', 'CREATE')
  const editable = can('donors', 'EDIT')

  return (
    <>
      <h1>Donor Management</h1>
      <p className="muted">
        Donor records are confidential. Do not enter any information about children. A gift only
        counts as confirmed when Finance has verified the money and posted it.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}

      {summary && (
        <section className="card" aria-label="Giving this year">
          <h2>Giving in {summary.year}</h2>
          <p>
            Confirmed: <strong>{formatTzs(summary.confirmed_tzs)}</strong> from{' '}
            {summary.gifts_confirmed} gift(s). Restricted {formatTzs(summary.restricted_tzs)},
            unrestricted {formatTzs(summary.unrestricted_tzs)}.
          </p>
          <p>
            {summary.gifts_waiting_for_finance} gift(s) waiting for Finance. Pledges outstanding:{' '}
            {formatTzs(summary.pledges_outstanding_tzs)}
            {summary.pledges_overdue > 0 && <> ({summary.pledges_overdue} overdue)</>}.
          </p>
          <p className="muted small">{summary.note}</p>
        </section>
      )}

      <section className="card" aria-label="Donors">
        <h2>Donors</h2>
        <div className="filters">
          <label htmlFor="dn-q">Search</label>
          <input id="dn-q" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        {rows === null ? (
          <p className="muted">Loading…</p>
        ) : rows.length === 0 ? (
          <p className="muted">No donors yet.</p>
        ) : (
          <ul className="plain-list">
            {rows.map((d) => (
              <li key={d.id}>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    setSelected(d.id)
                    setDetail(null)
                  }}
                >
                  {d.number} · {d.name}
                </button>{' '}
                ({d.kind_label}
                {d.country && `, ${d.country}`})
                {d.prefers_anonymity && <span className="badge"> Prefers anonymity</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      {writable && (
        <PostForm
          title="Add a donor"
          path="/donors/donors/"
          button="Add donor"
          onDone={load}
          initial={{
            kind: 'INDIVIDUAL',
            name: '',
            contact_person: '',
            email: '',
            phone: '',
            country: '',
            consent_to_contact: '',
            prefers_anonymity: '',
          }}
          build={(v) => ({
            ...v,
            consent_to_contact: v.consent_to_contact === 'yes',
            prefers_anonymity: v.prefers_anonymity === 'yes',
          })}
        >
          {(v, set) => (
            <>
              <Field id="d-kind" label="Type">
                <select id="d-kind" value={v.kind} onChange={(e) => set('kind', e.target.value)}>
                  <option value="INDIVIDUAL">Individual</option>
                  <option value="ORGANISATION">Organisation</option>
                </select>
              </Field>
              {(
                [
                  ['name', 'Name'],
                  ['contact_person', 'Contact person'],
                  ['email', 'Email'],
                  ['phone', 'Phone'],
                  ['country', 'Country'],
                ] as const
              ).map(([key, label]) => (
                <Field key={key} id={`d-${key}`} label={label}>
                  <input
                    id={`d-${key}`}
                    value={v[key]}
                    onChange={(e) => set(key, e.target.value)}
                    required={key === 'name'}
                  />
                </Field>
              ))}
              <label className="check">
                <input
                  type="checkbox"
                  checked={v.consent_to_contact === 'yes'}
                  onChange={(e) => set('consent_to_contact', e.target.checked ? 'yes' : '')}
                />{' '}
                The donor agreed to receive reports and appeals
              </label>
              <label className="check">
                <input
                  type="checkbox"
                  checked={v.prefers_anonymity === 'yes'}
                  onChange={(e) => set('prefers_anonymity', e.target.checked ? 'yes' : '')}
                />{' '}
                The donor prefers to stay anonymous
              </label>
            </>
          )}
        </PostForm>
      )}

      {selected && detail && (
        <section className="card" aria-label={`Donor ${detail.number}`}>
          <h2>
            {detail.number} · {detail.name}
          </h2>
          <p>
            {[detail.contact_person, detail.email, detail.phone, detail.address]
              .filter(Boolean)
              .join(' · ') || 'No contact details recorded.'}
          </p>
          <p>
            Consent to reports and appeals: {detail.consent_to_contact ? 'Yes' : 'No'}
            {detail.consent_recorded_on && (
              <> (recorded {formatDate(detail.consent_recorded_on)})</>
            )}
            {editable && (
              <>
                {' '}
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    void act(
                      `/donors/donors/${detail.id}/`,
                      { consent_to_contact: !detail.consent_to_contact },
                      'PATCH',
                    )
                  }
                >
                  {detail.consent_to_contact ? 'Record consent withdrawn' : 'Record consent given'}
                </button>
              </>
            )}
          </p>

          <h3>Pledges</h3>
          {detail.pledges.length === 0 ? (
            <p className="muted small">None.</p>
          ) : (
            <ul className="plain-list">
              {detail.pledges.map((p) => (
                <li key={p.id}>
                  {p.number}: {formatTzs(p.amount_tzs)}, received {formatTzs(p.received_tzs)},
                  outstanding {formatTzs(p.outstanding_tzs)}
                  {p.due_date && <>, due {formatDate(p.due_date)}</>} ({p.status_label})
                  {p.restricted && <> · for {p.designated_purpose}</>}
                  {editable && p.status === 'OPEN' && (
                    <>
                      {' '}
                      <button
                        type="button"
                        className="button"
                        onClick={() => {
                          const reason = window.prompt('Why is this pledge cancelled?')
                          if (reason) void act(`/donors/pledges/${p.id}/cancel/`, { reason })
                        }}
                      >
                        Cancel pledge
                      </button>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}

          <h3>Gifts</h3>
          {detail.contributions.length === 0 ? (
            <p className="muted small">None.</p>
          ) : (
            <ul className="plain-list">
              {detail.contributions.map((g) => (
                <li key={g.id}>
                  {g.number}: {formatTzs(g.amount_tzs)} on {formatDate(g.received_on)} ·{' '}
                  <strong>{g.status_label}</strong>
                  {g.ledger_entry_number && <> ({g.ledger_entry_number})</>}
                  {g.restricted && <> · for {g.designated_purpose}</>}
                  {editable && g.status === 'RECORDED' && (
                    <>
                      {' '}
                      <button
                        type="button"
                        className="button"
                        onClick={() => {
                          const reason = window.prompt('Why is this gift voided?')
                          if (reason) void act(`/donors/contributions/${g.id}/void/`, { reason })
                        }}
                      >
                        Void
                      </button>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}

          <h3>Communications</h3>
          {detail.communications.length === 0 ? (
            <p className="muted small">None logged.</p>
          ) : (
            <ul className="plain-list">
              {detail.communications.map((m) => (
                <li key={m.id}>
                  {formatDate(m.sent_on)} · {m.kind_label} by {m.channel.toLowerCase()}: {m.summary}
                </li>
              ))}
            </ul>
          )}

          {writable && (
            <>
              <PostForm
                title="Record a pledge"
                path="/donors/pledges/"
                button="Record pledge"
                onDone={load}
                initial={{
                  amount_tzs: '',
                  pledged_on: today(),
                  due_date: '',
                  restricted: '',
                  designated_purpose: '',
                }}
                build={(v) => ({
                  donor: detail.id,
                  amount_tzs: Number(v.amount_tzs),
                  pledged_on: v.pledged_on,
                  due_date: v.due_date || null,
                  restricted: v.restricted === 'yes',
                  designated_purpose: v.designated_purpose,
                })}
              >
                {(v, set) => (
                  <>
                    <Field id="p-amt" label="Amount pledged (TZS)">
                      <input
                        id="p-amt"
                        inputMode="numeric"
                        value={v.amount_tzs}
                        onChange={(e) => set('amount_tzs', e.target.value.replace(/\D/g, ''))}
                        required
                      />
                    </Field>
                    <Field id="p-on" label="Date pledged">
                      <input
                        id="p-on"
                        type="date"
                        value={v.pledged_on}
                        onChange={(e) => set('pledged_on', e.target.value)}
                        required
                      />
                    </Field>
                    <Field id="p-due" label="Due date (optional)">
                      <input
                        id="p-due"
                        type="date"
                        value={v.due_date}
                        onChange={(e) => set('due_date', e.target.value)}
                      />
                    </Field>
                    <Purpose v={v} set={set} id="p" />
                  </>
                )}
              </PostForm>

              <PostForm
                title="Record a gift"
                path="/donors/contributions/"
                button="Record gift"
                onDone={load}
                initial={{
                  amount_tzs: '',
                  received_on: today(),
                  method: '',
                  pledge: '',
                  restricted: '',
                  designated_purpose: '',
                }}
                build={(v) => ({
                  donor: detail.id,
                  amount_tzs: Number(v.amount_tzs),
                  received_on: v.received_on,
                  method: v.method,
                  pledge: v.pledge || null,
                  restricted: v.restricted === 'yes',
                  designated_purpose: v.designated_purpose,
                })}
              >
                {(v, set) => (
                  <>
                    <p className="muted small">
                      Finance then records the income against this gift, and someone else verifies
                      it. Only then is it confirmed.
                    </p>
                    <Field id="g-amt" label="Amount (TZS)">
                      <input
                        id="g-amt"
                        inputMode="numeric"
                        value={v.amount_tzs}
                        onChange={(e) => set('amount_tzs', e.target.value.replace(/\D/g, ''))}
                        required
                      />
                    </Field>
                    <Field id="g-on" label="Date received">
                      <input
                        id="g-on"
                        type="date"
                        max={today()}
                        value={v.received_on}
                        onChange={(e) => set('received_on', e.target.value)}
                        required
                      />
                    </Field>
                    <Field id="g-method" label="How it was given">
                      <input
                        id="g-method"
                        value={v.method}
                        onChange={(e) => set('method', e.target.value)}
                      />
                    </Field>
                    <Field id="g-pledge" label="Part of a pledge (optional)">
                      <select
                        id="g-pledge"
                        value={v.pledge}
                        onChange={(e) => set('pledge', e.target.value)}
                      >
                        <option value="">No pledge</option>
                        {detail.pledges
                          .filter((p) => p.status === 'OPEN')
                          .map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.number}
                            </option>
                          ))}
                      </select>
                    </Field>
                    <Purpose v={v} set={set} id="g" />
                  </>
                )}
              </PostForm>

              <PostForm
                title="Log a communication"
                path="/donors/communications/"
                button="Log communication"
                onDone={load}
                initial={{ kind: 'THANK_YOU', channel: 'EMAIL', sent_on: today(), summary: '' }}
                build={(v) => ({ ...v, donor: detail.id })}
              >
                {(v, set) => (
                  <>
                    <Field id="c-kind" label="Kind">
                      <select
                        id="c-kind"
                        value={v.kind}
                        onChange={(e) => set('kind', e.target.value)}
                      >
                        <option value="THANK_YOU">Thank-you</option>
                        <option value="RECEIPT">Receipt</option>
                        <option value="IMPACT_REPORT">Impact report</option>
                        <option value="APPEAL">Appeal</option>
                        <option value="OTHER">Other</option>
                      </select>
                    </Field>
                    <Field id="c-channel" label="Channel">
                      <select
                        id="c-channel"
                        value={v.channel}
                        onChange={(e) => set('channel', e.target.value)}
                      >
                        <option value="EMAIL">Email</option>
                        <option value="PHONE">Phone</option>
                        <option value="LETTER">Letter</option>
                        <option value="VISIT">Visit</option>
                        <option value="SMS">SMS</option>
                        <option value="OTHER">Other</option>
                      </select>
                    </Field>
                    <Field id="c-on" label="Date">
                      <input
                        id="c-on"
                        type="date"
                        max={today()}
                        value={v.sent_on}
                        onChange={(e) => set('sent_on', e.target.value)}
                        required
                      />
                    </Field>
                    <Field id="c-sum" label="What was said or sent">
                      <input
                        id="c-sum"
                        value={v.summary}
                        onChange={(e) => set('summary', e.target.value)}
                        required
                      />
                    </Field>
                  </>
                )}
              </PostForm>
            </>
          )}
        </section>
      )}
    </>
  )
}
