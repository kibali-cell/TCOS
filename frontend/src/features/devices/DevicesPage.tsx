import { useCallback, useEffect, useState, type FormEvent } from 'react'

import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import type { Paged } from '../organisation/types'
import { STATUS_LABEL, TYPE_LABEL, type DeviceRow } from './types'

interface UserOption {
  id: string
  full_name: string
  username: string
}

function Register({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState('')
  const [type, setType] = useState('SMARTPHONE')
  const [userId, setUserId] = useState('')
  const [users, setUsers] = useState<UserOption[]>([])
  const [error, setError] = useState<string | null>(null)
  const [code, setCode] = useState<{ name: string; code: string } | null>(null)

  useEffect(() => {
    api<Paged<UserOption>>('/users/?status=ACTIVE&page_size=100')
      .then((page) => setUsers(page.results))
      .catch(() => setUsers([]))
  }, [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      const result = await api<{ device: DeviceRow; enrolment_code: string }>('/devices/', {
        method: 'POST',
        body: { name, device_type: type, assigned_user: userId || null },
      })
      setCode({ name: result.device.name, code: result.enrolment_code })
      setName('')
      onDone()
    } catch (e) {
      setError(describeError(e))
    }
  }

  return (
    <div className="card">
      <h2>Register a device</h2>
      {code && (
        <div className="notice" role="status">
          <strong>{code.name} is registered.</strong> Give this one-time code to the person. It is
          shown only now, works once, and expires: <code className="mono">{code.code}</code>
        </div>
      )}
      <form onSubmit={submit} aria-label="Register a device">
        <div className="field">
          <label htmlFor="dv-name">Device name</label>
          <input id="dv-name" required value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="dv-type">Type</label>
          <select id="dv-type" value={type} onChange={(e) => setType(e.target.value)}>
            {Object.entries(TYPE_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="dv-user">Assigned person</label>
          <select id="dv-user" value={userId} onChange={(e) => setUserId(e.target.value)}>
            <option value="">Whoever enrols it</option>
            {users.map((user) => (
              <option key={user.id} value={user.id}>
                {user.full_name} ({user.username})
              </option>
            ))}
          </select>
        </div>
        {error && (
          <p role="alert" className="form-error">
            {error}
          </p>
        )}
        <button type="submit" className="button primary">
          Register and issue code
        </button>
      </form>
    </div>
  )
}

function DeviceActions({ device, onChanged }: { device: DeviceRow; onChanged: () => void }) {
  const can = useCan()
  const [mode, setMode] = useState<null | 'revoke' | 'reactivate' | 'lease' | 'history'>(null)
  const [text, setText] = useState('')
  const [days, setDays] = useState('7')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [history, setHistory] = useState<
    { id: number; occurred_at: string; event_type: string; actor: string }[] | null
  >(null)

  async function call(path: string, body?: unknown, ok = 'Done.') {
    setError(null)
    try {
      await api(`/devices/${device.id}/${path}/`, { method: 'POST', body })
      setMode(null)
      setText('')
      setNotice(ok)
      onChanged()
    } catch (e) {
      setError(describeError(e))
    }
  }

  async function showHistory() {
    setMode('history')
    try {
      const data = await api<{ results: NonNullable<typeof history> }>(
        `/devices/${device.id}/history/`,
      )
      setHistory(data.results)
    } catch (e) {
      setError(describeError(e))
    }
  }

  const live = device.status !== 'REVOKED'
  return (
    <div className="actions">
      {can('devices', 'EDIT') && live && (
        <button type="button" className="button danger" onClick={() => setMode('revoke')}>
          Revoke {device.name}
        </button>
      )}
      {can('devices', 'APPROVE') && ['SUSPENDED', 'EXPIRED'].includes(device.status) && (
        <button type="button" className="button" onClick={() => setMode('reactivate')}>
          Reactivate {device.name}
        </button>
      )}
      {can('devices', 'EDIT') && device.status === 'ACTIVE' && (
        <button type="button" className="button" onClick={() => setMode('lease')}>
          Extend lease for {device.name}
        </button>
      )}
      {can('devices', 'CREATE') && device.status === 'PENDING_ENROLMENT' && (
        <button
          type="button"
          className="button"
          onClick={async () => {
            try {
              const r = await api<{ enrolment_code: string }>(`/devices/${device.id}/code/`, {
                method: 'POST',
              })
              setNotice(`New one-time code (shown once): ${r.enrolment_code}`)
            } catch (e) {
              setError(describeError(e))
            }
          }}
        >
          New code for {device.name}
        </button>
      )}
      <button type="button" className="button" onClick={showHistory}>
        History of {device.name}
      </button>

      {mode === 'revoke' && (
        <form
          aria-label={`Revoke ${device.name}`}
          onSubmit={(e) => {
            e.preventDefault()
            void call('revoke', { reason: text }, 'The device was revoked and signed out.')
          }}
        >
          <p className="muted">
            Revoking signs the device out at once and tells it to erase its local data the next time
            it connects. A revoked device must be registered again.
          </p>
          <label htmlFor={`rv-${device.id}`}>Reason</label>
          <input
            id={`rv-${device.id}`}
            required
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <button type="submit" className="button danger">
            Confirm revoke
          </button>
        </form>
      )}
      {mode === 'reactivate' && (
        <form
          aria-label={`Reactivate ${device.name}`}
          onSubmit={(e) => {
            e.preventDefault()
            void call('reactivate', { identity_check: text }, 'The device was reactivated.')
          }}
        >
          <p className="muted">
            Check the person&apos;s identity first, in person or by a trusted call, then record how.
          </p>
          <label htmlFor={`ra-${device.id}`}>How was the identity checked?</label>
          <input
            id={`ra-${device.id}`}
            required
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <button type="submit" className="button primary">
            Confirm reactivation
          </button>
        </form>
      )}
      {mode === 'lease' && (
        <form
          aria-label={`Extend lease for ${device.name}`}
          onSubmit={(e) => {
            e.preventDefault()
            void call('extend-lease', { days: Number(days) }, 'The lease was extended.')
          }}
        >
          <label htmlFor={`ls-${device.id}`}>Days (1 to 30)</label>
          <input
            id={`ls-${device.id}`}
            type="number"
            min={1}
            max={30}
            value={days}
            onChange={(e) => setDays(e.target.value)}
          />
          <button type="submit" className="button primary">
            Extend
          </button>
        </form>
      )}
      {mode === 'history' && (
        <ul aria-label={`History of ${device.name}`} className="small">
          {history === null && <li>Loading…</li>}
          {history?.map((item) => (
            <li key={item.id}>
              {formatDateTime(item.occurred_at)} · {item.event_type} · {item.actor || 'system'}
            </li>
          ))}
        </ul>
      )}
      {notice && (
        <p role="status" className="status-ok">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
    </div>
  )
}

export function DevicesPage() {
  const can = useCan()
  const [rows, setRows] = useState<DeviceRow[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')

  const load = useCallback(() => {
    const query = new URLSearchParams()
    if (search) query.set('search', search)
    if (status) query.set('status', status)
    return api<Paged<DeviceRow>>(`/devices/?${query}`)
      .then((page) => {
        setRows(page.results)
        setFailed(false)
      })
      .catch(() => setFailed(true))
  }, [search, status])

  useEffect(() => {
    void load()
  }, [load])

  return (
    <>
      <h1>Registered devices</h1>
      <p className="muted">
        Only registered devices can ever work offline. Revoking a device signs it out at once.
      </p>
      {can('devices', 'CREATE') && <Register onDone={() => void load()} />}
      <div className="card">
        <div className="toolbar">
          <label htmlFor="dv-search">Search devices</label>
          <input id="dv-search" value={search} onChange={(e) => setSearch(e.target.value)} />
          <label htmlFor="dv-status">Status</label>
          <select id="dv-status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {Object.entries(STATUS_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        {failed && (
          <p role="alert" className="form-error">
            Could not load devices.
          </p>
        )}
        {rows === null && !failed && <p role="status">Loading…</p>}
        {rows?.length === 0 && <p>No devices match.</p>}
        {rows && rows.length > 0 && (
          <div className="table-wrap">
            <table className="audit-table" aria-label="Devices">
              <thead>
                <tr>
                  <th>Device</th>
                  <th>Person</th>
                  <th>Status</th>
                  <th>Last seen</th>
                  <th>Lease ends</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((device) => (
                  <tr key={device.id}>
                    <td data-label="Device">
                      {device.name}
                      <div className="muted small">{TYPE_LABEL[device.device_type]}</div>
                    </td>
                    <td data-label="Person">
                      {device.assigned_user?.full_name ?? 'Not assigned yet'}
                    </td>
                    <td data-label="Status">
                      {STATUS_LABEL[device.status]}
                      {device.revoke_reason && (
                        <div className="muted small">{device.revoke_reason}</div>
                      )}
                    </td>
                    <td data-label="Last seen">{formatDateTime(device.last_seen_at)}</td>
                    <td data-label="Lease ends">{formatDateTime(device.lease_expires_at)}</td>
                    <td data-label="Actions">
                      <DeviceActions device={device} onChanged={() => void load()} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  )
}
