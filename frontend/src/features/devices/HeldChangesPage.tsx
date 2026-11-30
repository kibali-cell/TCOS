import { useCallback, useEffect, useState } from 'react'

import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import type { Paged } from '../organisation/types'
import type { HeldChange } from './types'

function show(value: unknown): string {
  if (value === null || value === undefined || value === '') return 'empty'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

/** What the change would do, field by field, so the reviewer can inspect it. */
function FieldList({ payload }: { payload: Record<string, unknown> }) {
  const fields = (payload.changed_fields ?? payload) as Record<string, unknown>
  const names = Object.keys(fields).filter((k) => k !== 'base_version')
  if (names.length === 0) return <p className="muted small">No fields were sent.</p>
  return (
    <dl className="small" aria-label="What this change would do">
      {names.map((name) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{show(fields[name])}</dd>
        </div>
      ))}
    </dl>
  )
}

function Row({ item, onDone }: { item: HeldChange; onDone: () => void }) {
  const [note, setNote] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function decide(decision: 'ACCEPTED' | 'DISCARDED') {
    setError(null)
    try {
      await api(`/devices/quarantine/${item.id}/decide/`, {
        method: 'POST',
        body: { decision, note },
      })
      onDone()
    } catch (e) {
      setError(describeError(e))
    }
  }

  return (
    <li className="card">
      <strong>
        {item.entity_type} · {item.operation}
      </strong>{' '}
      from {item.device.name} ({item.device_status_at_receipt.toLowerCase()})
      <div className="muted small">Received {formatDateTime(item.received_at)}</div>
      <FieldList payload={item.payload} />
      {item.review_status === 'PENDING' ? (
        <>
          <label htmlFor={`hn-${item.id}`}>Reason for your decision</label>
          <input id={`hn-${item.id}`} value={note} onChange={(e) => setNote(e.target.value)} />
          <button type="button" className="button primary" onClick={() => decide('ACCEPTED')}>
            Accept and apply
          </button>
          <button type="button" className="button danger" onClick={() => decide('DISCARDED')}>
            Discard
          </button>
        </>
      ) : (
        <p>
          {item.review_status === 'ACCEPTED'
            ? `Accepted and applied${item.applied_at ? ` ${formatDateTime(item.applied_at)}` : ''}`
            : 'Discarded'}{' '}
          by {item.reviewed_by?.full_name} · {item.review_note}
        </p>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
    </li>
  )
}

export function HeldChangesPage() {
  const [rows, setRows] = useState<HeldChange[] | null>(null)
  const [failed, setFailed] = useState(false)
  const load = useCallback(
    () =>
      api<Paged<HeldChange>>('/devices/quarantine/')
        .then((page) => {
          setRows(page.results)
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
      <h1>Changes held from blocked devices</h1>
      <p className="muted">
        These were sent by a revoked, suspended or expired device. Nothing here has been applied.
        The reviewer cannot be the device&apos;s user or the person who registered or blocked it.
        Accepting applies the change through the same checks as any other: the person&apos;s
        permissions now, the record as it is now, and approvers chosen by the server. If it cannot
        be applied it stays here and you are told why; you can then discard it. A decision such as
        approving or rejecting can never be applied from a device.
      </p>
      {failed && (
        <p role="alert" className="form-error">
          Could not load held changes.
        </p>
      )}
      {rows === null && !failed && <p role="status">Loading…</p>}
      {rows?.length === 0 && <p>Nothing is waiting for review.</p>}
      <ul className="plain">
        {rows?.map((item) => (
          <Row key={item.id} item={item} onDone={() => void load()} />
        ))}
      </ul>
    </>
  )
}
