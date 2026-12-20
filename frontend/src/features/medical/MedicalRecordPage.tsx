import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { FileAttachments } from '../../components/FileAttachments'
import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import { today } from '../children/today'
import { KINDS, type MedicalRecord } from './types'

function TextField({
  id,
  label,
  value,
  set,
  required,
}: {
  id: string
  label: string
  value: string
  set: (v: string) => void
  required?: boolean
}) {
  return (
    <Field id={id} label={label}>
      <input id={id} value={value} onChange={(e) => set(e.target.value)} required={required} />
    </Field>
  )
}

function ProfileForm({ record, onDone }: { record: MedicalRecord; onDone: () => void }) {
  const p = record.profile
  const [v, setV] = useState({
    blood_group: p.blood_group,
    allergies: p.allergies,
    chronic_conditions: p.chronic_conditions,
    disabilities: p.disabilities,
    notes: p.notes,
  })
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const fields: [keyof typeof v, string][] = [
    ['blood_group', 'Blood group'],
    ['allergies', 'Allergies'],
    ['chronic_conditions', 'Long-term conditions'],
    ['disabilities', 'Disabilities'],
    ['notes', 'Other notes'],
  ]
  return (
    <form
      className="card"
      aria-label="Health summary"
      onSubmit={(e) => {
        e.preventDefault()
        setError(null)
        setSaved(false)
        api(`/medical/children/${record.child.id}/profile/`, {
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
        Save health summary
      </button>
    </form>
  )
}

export function MedicalRecordPage() {
  const { id } = useParams()
  const can = useCan()
  const [record, setRecord] = useState<MedicalRecord | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [stopping, setStopping] = useState<string | null>(null)
  const load = useCallback(() => {
    api<MedicalRecord>(`/medical/children/${id}/`)
      .then((r) => {
        setRecord(r)
        setError(null)
      })
      .catch((e) => setError(describeError(e)))
  }, [id])
  useEffect(load, [load])

  if (error)
    return (
      <>
        <p>
          <Link to="/medical">← Medical</Link>
        </p>
        <p role="alert" className="form-error">
          {error}
        </p>
      </>
    )
  if (!record) return <p>Loading…</p>
  const c = record.child
  const base = `/medical/children/${c.id}`
  const write = can('medical', 'CREATE')

  return (
    <>
      <p>
        <Link to="/medical">← Medical</Link>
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
        <h2 id="sum-h">Health summary</h2>
        {can('medical', 'EDIT') ? (
          <ProfileForm key={record.profile.version} record={record} onDone={load} />
        ) : (
          <div className="card">
            <p>Blood group: {record.profile.blood_group || 'not recorded'}</p>
            <p>Allergies: {record.profile.allergies || 'none recorded'}</p>
            <p>Long-term conditions: {record.profile.chronic_conditions || 'none recorded'}</p>
          </div>
        )}
      </section>

      <section aria-labelledby="med-h">
        <h2 id="med-h">Medicines</h2>
        {record.medications.length === 0 && <div className="card">No medicines recorded.</div>}
        {record.medications.map((m) => (
          <div className="card" key={m.id}>
            <strong>{m.medicine}</strong> · {m.dose} · {m.frequency}{' '}
            <span className="badge">{m.status === 'ACTIVE' ? 'Active' : 'Stopped'}</span>
            <p className="muted small">
              From {formatDate(m.started_on)}
              {m.planned_end_on ? `, planned to end ${formatDate(m.planned_end_on)}` : ''}
              {m.reason ? ` · ${m.reason}` : ''}
              {m.status === 'STOPPED' && m.stopped_on
                ? ` · stopped ${formatDate(m.stopped_on)}: ${m.stop_reason}`
                : ''}
            </p>
            {m.status === 'ACTIVE' && can('medical', 'EDIT') && stopping !== m.id && (
              <button type="button" className="button" onClick={() => setStopping(m.id)}>
                Stop this medicine
              </button>
            )}
            {stopping === m.id && (
              <PostForm
                title="Stop this medicine"
                path={`/medical/medications/${m.id}/stop/`}
                button="Confirm stop"
                initial={{ stopped_on: today(), reason: '' }}
                build={(v) => v}
                onDone={() => {
                  setStopping(null)
                  load()
                }}
              >
                {(v, set) => (
                  <>
                    <Field id="stop-date" label="Stopped on">
                      <input
                        id="stop-date"
                        type="date"
                        max={today()}
                        value={v.stopped_on}
                        onChange={(e) => set('stopped_on', e.target.value)}
                        required
                      />
                    </Field>
                    <TextField
                      id="stop-reason"
                      label="Reason"
                      value={v.reason}
                      set={(x) => set('reason', x)}
                      required
                    />
                  </>
                )}
              </PostForm>
            )}
          </div>
        ))}
        {write && (
          <PostForm
            title="Prescribe a medicine"
            path={`${base}/medications/`}
            button="Add medicine"
            initial={{
              medicine: '',
              dose: '',
              frequency: '',
              started_on: today(),
              planned_end_on: '',
              reason: '',
            }}
            build={(v) => ({ ...v, planned_end_on: v.planned_end_on || null })}
            onDone={load}
          >
            {(v, set) => (
              <>
                <TextField
                  id="m-name"
                  label="Medicine"
                  value={v.medicine}
                  set={(x) => set('medicine', x)}
                  required
                />
                <TextField
                  id="m-dose"
                  label="Dose"
                  value={v.dose}
                  set={(x) => set('dose', x)}
                  required
                />
                <TextField
                  id="m-freq"
                  label="How often"
                  value={v.frequency}
                  set={(x) => set('frequency', x)}
                  required
                />
                <Field id="m-start" label="Started on">
                  <input
                    id="m-start"
                    type="date"
                    max={today()}
                    value={v.started_on}
                    onChange={(e) => set('started_on', e.target.value)}
                    required
                  />
                </Field>
                <Field id="m-end" label="Planned end date (optional)">
                  <input
                    id="m-end"
                    type="date"
                    value={v.planned_end_on}
                    onChange={(e) => set('planned_end_on', e.target.value)}
                  />
                </Field>
                <TextField
                  id="m-reason"
                  label="Reason (optional)"
                  value={v.reason}
                  set={(x) => set('reason', x)}
                />
              </>
            )}
          </PostForm>
        )}
      </section>

      <section aria-labelledby="con-h">
        <h2 id="con-h">Visits and treatment</h2>
        {record.consultations.length === 0 && <div className="card">No visits recorded.</div>}
        {record.consultations.map((x) => (
          <div className="card" key={x.id}>
            <strong>{formatDate(x.seen_on)}</strong> · {x.kind_label}
            {x.corrects && <span className="badge"> Correction</span>}
            <p style={{ whiteSpace: 'pre-wrap' }}>{x.complaint}</p>
            {x.findings && <p>Findings: {x.findings}</p>}
            {x.diagnosis && <p>Diagnosis: {x.diagnosis}</p>}
            {x.treatment && <p>Treatment: {x.treatment}</p>}
            <p className="muted small">
              {x.author}
              {x.follow_up_on ? ` · follow-up ${formatDate(x.follow_up_on)}` : ''}
            </p>
          </div>
        ))}
        {write && (
          <PostForm
            title="Record a visit"
            path={`${base}/consultations/`}
            button="Save visit"
            initial={{
              seen_on: today(),
              kind: 'ILLNESS',
              complaint: '',
              findings: '',
              diagnosis: '',
              treatment: '',
              follow_up_on: '',
            }}
            build={(v) => ({ ...v, follow_up_on: v.follow_up_on || null })}
            onDone={load}
          >
            {(v, set) => (
              <>
                <Field id="v-date" label="Date seen">
                  <input
                    id="v-date"
                    type="date"
                    max={today()}
                    value={v.seen_on}
                    onChange={(e) => set('seen_on', e.target.value)}
                    required
                  />
                </Field>
                <Field id="v-kind" label="Kind of visit">
                  <select id="v-kind" value={v.kind} onChange={(e) => set('kind', e.target.value)}>
                    {KINDS.map(([code, label]) => (
                      <option key={code} value={code}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
                <TextField
                  id="v-complaint"
                  label="What brought the child in"
                  value={v.complaint}
                  set={(x) => set('complaint', x)}
                  required
                />
                <TextField
                  id="v-findings"
                  label="Findings"
                  value={v.findings}
                  set={(x) => set('findings', x)}
                />
                <TextField
                  id="v-diagnosis"
                  label="Diagnosis"
                  value={v.diagnosis}
                  set={(x) => set('diagnosis', x)}
                />
                <TextField
                  id="v-treatment"
                  label="Treatment"
                  value={v.treatment}
                  set={(x) => set('treatment', x)}
                />
                <Field id="v-follow" label="Follow-up date (optional)">
                  <input
                    id="v-follow"
                    type="date"
                    value={v.follow_up_on}
                    onChange={(e) => set('follow_up_on', e.target.value)}
                  />
                </Field>
              </>
            )}
          </PostForm>
        )}
      </section>

      <section aria-labelledby="imm-h">
        <h2 id="imm-h">Immunisations</h2>
        {record.immunisations.length === 0 && <div className="card">None recorded.</div>}
        {record.immunisations.map((i) => (
          <div className="card" key={i.id}>
            <strong>{i.vaccine}</strong>
            {i.dose ? ` · dose ${i.dose}` : ''} · given {formatDate(i.given_on)}
            {i.next_due_on ? ` · next due ${formatDate(i.next_due_on)}` : ''}
          </div>
        ))}
        {write && (
          <PostForm
            title="Record an immunisation"
            path={`${base}/immunisations/`}
            button="Save immunisation"
            initial={{ vaccine: '', dose: '', given_on: today(), next_due_on: '' }}
            build={(v) => ({ ...v, next_due_on: v.next_due_on || null })}
            onDone={load}
          >
            {(v, set) => (
              <>
                <TextField
                  id="i-vaccine"
                  label="Vaccine"
                  value={v.vaccine}
                  set={(x) => set('vaccine', x)}
                  required
                />
                <TextField
                  id="i-dose"
                  label="Dose (optional)"
                  value={v.dose}
                  set={(x) => set('dose', x)}
                />
                <Field id="i-given" label="Given on">
                  <input
                    id="i-given"
                    type="date"
                    max={today()}
                    value={v.given_on}
                    onChange={(e) => set('given_on', e.target.value)}
                    required
                  />
                </Field>
                <Field id="i-next" label="Next dose due (optional)">
                  <input
                    id="i-next"
                    type="date"
                    value={v.next_due_on}
                    onChange={(e) => set('next_due_on', e.target.value)}
                  />
                </Field>
              </>
            )}
          </PostForm>
        )}
      </section>

      <section aria-labelledby="gro-h">
        <h2 id="gro-h">Growth</h2>
        {record.measurements.length === 0 && <div className="card">None recorded.</div>}
        {record.measurements.map((m) => (
          <div className="card" key={m.id}>
            {formatDate(m.measured_on)}
            {m.weight_kg ? ` · ${m.weight_kg} kg` : ''}
            {m.height_cm ? ` · ${m.height_cm} cm` : ''}
          </div>
        ))}
        {write && (
          <PostForm
            title="Record weight and height"
            path={`${base}/measurements/`}
            button="Save measurement"
            initial={{ measured_on: today(), weight_kg: '', height_cm: '' }}
            build={(v) => ({
              measured_on: v.measured_on,
              weight_kg: v.weight_kg || null,
              height_cm: v.height_cm || null,
            })}
            onDone={load}
          >
            {(v, set) => (
              <>
                <Field id="g-date" label="Measured on">
                  <input
                    id="g-date"
                    type="date"
                    max={today()}
                    value={v.measured_on}
                    onChange={(e) => set('measured_on', e.target.value)}
                    required
                  />
                </Field>
                <Field id="g-weight" label="Weight (kg)">
                  <input
                    id="g-weight"
                    inputMode="decimal"
                    value={v.weight_kg}
                    onChange={(e) => set('weight_kg', e.target.value)}
                  />
                </Field>
                <Field id="g-height" label="Height (cm)">
                  <input
                    id="g-height"
                    inputMode="decimal"
                    value={v.height_cm}
                    onChange={(e) => set('height_cm', e.target.value)}
                  />
                </Field>
              </>
            )}
          </PostForm>
        )}
      </section>

      <section aria-labelledby="doc-h">
        <h2 id="doc-h">Medical documents</h2>
        <FileAttachments
          parentType="child_medical"
          parentId={c.id}
          files={record.attachments}
          canAttach={record.can_attach_files}
          onChange={load}
        />
      </section>
    </>
  )
}
