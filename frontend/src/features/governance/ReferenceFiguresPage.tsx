import { useCallback, useEffect, useState, type FormEvent } from 'react'

import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import type { Figure } from './types'

function FigureCard({ figure, onChanged }: { figure: Figure; onChanged: () => void }) {
  const can = useCan()
  const [mode, setMode] = useState<null | 'verify' | 'change'>(null)
  const [evidence, setEvidence] = useState('')
  const [password, setPassword] = useState('')
  const [value, setValue] = useState(String(figure.value))
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      if (mode === 'verify') {
        await api(`/dashboard/reference-figures/${figure.key}/verify/`, {
          method: 'POST',
          body: { evidence, password },
        })
      } else {
        await api(`/dashboard/reference-figures/${figure.key}/change/`, {
          method: 'POST',
          body: { value: Number(value), reason },
        })
      }
      setMode(null)
      setPassword('')
      setEvidence('')
      setReason('')
      onChanged()
    } catch (e) {
      setError(describeError(e))
    }
  }

  return (
    <li className="card">
      <h2>
        {figure.label}: {figure.value}
      </h2>
      <p role="status" className={figure.is_verified ? 'status-ok' : 'muted'}>
        {figure.is_verified
          ? `Verified by two people on ${formatDateTime(figure.verified_at)}`
          : `Reference figure, not yet verified. Waiting for: ${figure.waiting_for.join(' and ')}.`}
      </p>
      <ul className="plain small">
        {figure.verifications.map((v) => (
          <li key={v.capacity}>
            {v.capacity_label}: {v.by}, {formatDateTime(v.at)}. Checked against: {v.evidence}
          </li>
        ))}
      </ul>
      {figure.can_verify_as.length > 0 && (
        <button type="button" className="button primary" onClick={() => setMode('verify')}>
          Verify {figure.label} as{' '}
          {figure.can_verify_as[0] === 'EXECUTIVE_DIRECTOR'
            ? 'Executive Director'
            : 'independent reviewer'}
        </button>
      )}{' '}
      {can('administration', 'EDIT') && (
        <button type="button" className="button" onClick={() => setMode('change')}>
          Correct {figure.label}
        </button>
      )}
      {mode && (
        <form
          onSubmit={(e) => void submit(e)}
          aria-label={mode === 'verify' ? `Verify ${figure.label}` : `Correct ${figure.label}`}
        >
          {mode === 'verify' ? (
            <>
              <p className="muted">
                Confirm only what you have checked yourself. Your verification is recorded with your
                name and the date.
              </p>
              <label htmlFor={`ev-${figure.key}`}>What did you check this against?</label>
              <input
                id={`ev-${figure.key}`}
                required
                value={evidence}
                onChange={(e) => setEvidence(e.target.value)}
              />
              <label htmlFor={`pw-${figure.key}`}>Your password</label>
              <input
                id={`pw-${figure.key}`}
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </>
          ) : (
            <>
              <p className="muted">Changing the number cancels any verification already given.</p>
              <label htmlFor={`val-${figure.key}`}>New number</label>
              <input
                id={`val-${figure.key}`}
                type="number"
                min={0}
                required
                value={value}
                onChange={(e) => setValue(e.target.value)}
              />
              <label htmlFor={`why-${figure.key}`}>Why is it changing?</label>
              <input
                id={`why-${figure.key}`}
                required
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </>
          )}
          <button type="submit" className="button primary">
            {mode === 'verify' ? 'Confirm verification' : 'Save the new number'}
          </button>
        </form>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
    </li>
  )
}

export function ReferenceFiguresPage() {
  const [rows, setRows] = useState<Figure[] | null>(null)
  const [failed, setFailed] = useState(false)
  const load = useCallback(
    () =>
      api<{ results: Figure[] }>('/dashboard/reference-figures/')
        .then((data) => {
          setRows(data.results)
          setFailed(false)
        })
        .catch(() => setFailed(true)),
    [],
  )
  useEffect(() => {
    void load()
  }, [load])

  return (
    <>
      <h1>Reference figures</h1>
      <p className="muted">
        These institutional figures are not live records. They count as verified only when the
        Executive Director and a different, independent reviewer (a Board Member) have each verified
        them separately.
      </p>
      {failed && (
        <p role="alert" className="form-error">
          Could not load the figures.
        </p>
      )}
      {rows === null && !failed && <p role="status">Loading…</p>}
      <ul className="plain">
        {rows?.map((figure) => (
          <FigureCard key={figure.key} figure={figure} onChanged={() => void load()} />
        ))}
      </ul>
    </>
  )
}
