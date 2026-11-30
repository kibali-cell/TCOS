import { useCallback, useEffect, useState, type FormEvent } from 'react'

import { api } from '../../lib/api'
import {
  clearDeviceKey,
  createDeviceKey,
  loadDeviceKey,
  normaliseCode,
  saveDeviceKey,
  sign,
} from '../../lib/deviceKey'
import { formatDateTime } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { STATUS_LABEL, TYPE_LABEL, type OwnDevice } from '../devices/types'

/** Enrol this browser with a one-time code, and suspend the user's own registered devices. */
export function MyDevicesPanel({ onChanged }: { onChanged?: () => void }) {
  const [devices, setDevices] = useState<OwnDevice[] | null>(null)
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [loadError, setLoadError] = useState(false)

  const load = useCallback(
    () =>
      api<{ results: OwnDevice[] }>('/devices/mine/')
        .then((data) => {
          setDevices(data.results)
          setLoadError(false)
        })
        .catch(() => setLoadError(true)),
    [],
  )
  useEffect(() => {
    void load()
  }, [load])

  async function enrol(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setMessage(null)
    try {
      const key = await createDeviceKey()
      const signature = await sign(key, `tcos-device-enrol:${normaliseCode(code)}`)
      const result = await api<{ device: OwnDevice }>('/devices/enrol/', {
        method: 'POST',
        body: { code, public_key: key.publicKey, signature },
      })
      await saveDeviceKey({ ...key, deviceId: result.device.id })
      setCode('')
      setMessage('This device is now registered.')
      await load()
      onChanged?.()
    } catch (e) {
      setError(describeError(e))
    }
  }

  async function suspend(device: OwnDevice) {
    setError(null)
    try {
      await api(`/devices/mine/${device.id}/suspend/`, { method: 'POST' })
      const stored = await loadDeviceKey()
      if (stored?.deviceId === device.id) await clearDeviceKey()
      // Suspending the device you are using ends this session too.
      window.location.assign('/login')
    } catch (e) {
      setError(describeError(e))
    }
  }

  return (
    <section className="card" aria-labelledby="mydevices-heading">
      <h2 id="mydevices-heading">Registered devices</h2>
      <p className="muted">
        A device registered by an Administrator can work offline. Lost it? Suspend it here; an
        Administrator must check your identity before it can be used again.
      </p>
      {loadError && (
        <p role="alert" className="form-error">
          Could not load your registered devices.
        </p>
      )}
      {devices?.length === 0 && <p>You have no registered devices.</p>}
      <ul className="device-list" aria-label="Registered devices">
        {devices?.map((device) => (
          <li key={device.id}>
            <div>
              <strong>{device.name}</strong>{' '}
              <span className="badge">{STATUS_LABEL[device.status]}</span>
              <div className="muted small">
                {TYPE_LABEL[device.device_type]} · Last seen {formatDateTime(device.last_seen_at)}
              </div>
            </div>
            {device.status === 'ACTIVE' && (
              <button
                type="button"
                className="button danger"
                aria-label={`Suspend ${device.name}`}
                onClick={() => void suspend(device)}
              >
                Suspend
              </button>
            )}
          </li>
        ))}
      </ul>
      <form onSubmit={enrol} aria-label="Register this device">
        <div className="field">
          <label htmlFor="enrol-code">Enrolment code from your Administrator</label>
          <input
            id="enrol-code"
            autoComplete="off"
            required
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </div>
        <button type="submit" className="button">
          Register this device
        </button>
      </form>
      {message && (
        <p role="status" className="status-ok">
          {message}
        </p>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
    </section>
  )
}
