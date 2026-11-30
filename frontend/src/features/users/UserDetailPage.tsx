import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { STATUS_LABELS, type UserRow } from './types'

interface RoleOption {
  id: string
  name: string
  is_active: boolean
  is_sensitive: boolean
  sensitive_reasons: string[]
}

export function UserDetailPage() {
  const { id } = useParams()
  const can = useCan()
  const manage = can('users', 'MANAGE_USERS')
  const [user, setUser] = useState<UserRow | null>(null)
  const [roles, setRoles] = useState<RoleOption[]>([])
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState({ full_name: '', email: '', phone: '' })
  const [roleId, setRoleId] = useState('')
  const [reason, setReason] = useState('')
  const [identityCheck, setIdentityCheck] = useState('')
  const [sentRequest, setSentRequest] = useState<{ id: string; number: string } | null>(null)

  const load = useCallback(() => {
    api<UserRow>(`/users/${id}/`)
      .then((data) => {
        setUser(data)
        setForm({ full_name: data.full_name, email: data.email, phone: data.phone })
        setError(null)
      })
      .catch((e) => setError(describeError(e)))
  }, [id])
  useEffect(load, [load])
  useEffect(() => {
    api<{ results: RoleOption[] }>('/rbac/roles/')
      .then((data) => setRoles(data.results.filter((r) => r.is_active)))
      .catch(() => undefined) // the role list only fills a drop-down
  }, [])

  async function run(action: () => Promise<unknown>, done: string) {
    setBusy(true)
    setError(null)
    setMessage(null)
    try {
      await action()
      setMessage(done)
      load()
    } catch (e) {
      setError(describeError(e))
    } finally {
      setBusy(false)
    }
  }

  function save(event: FormEvent) {
    event.preventDefault()
    void run(() => api(`/users/${id}/`, { method: 'PATCH', body: form }), 'Saved.')
  }

  function setStatus(status: string) {
    void run(
      () => api(`/users/${id}/status/`, { method: 'POST', body: { status, reason } }),
      status === 'ACTIVE'
        ? 'Account activated.'
        : 'Account deactivated; their sessions have ended.',
    )
  }

  function sendResetLink() {
    void run(
      () => api(`/users/${id}/send-reset-link/`, { method: 'POST', body: {} }),
      `A reset link has been sent to ${user?.email ?? 'the e-mail address on record'}.`,
    )
  }

  function resetTwoFactor() {
    void run(
      () => api(`/users/${id}/reset-two-factor/`, { method: 'POST', body: { reason } }),
      'Two-factor sign-in has been removed. The person sets it up again at next sign-in if it is required.',
    )
  }

  function requestTwoFactorReset(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      const made = await api<{ id: string; request_number: string }>(
        '/approvals/two-factor-resets/',
        { method: 'POST', body: { user: id, identity_check: identityCheck, reason } },
      )
      setSentRequest({ id: made.id, number: made.request_number })
      setIdentityCheck('')
    }, 'The reset has been sent for approval. Nothing changes until it is approved.')
  }

  if (!user) {
    return error ? (
      <p role="alert" className="form-error">
        {error}
      </p>
    ) : (
      <p className="muted">Loading…</p>
    )
  }

  const held = new Set(user.roles.map((r) => r.role_id))
  const plain = roles.filter((r) => !r.is_sensitive && !held.has(r.id))
  const sensitive = roles.filter((r) => r.is_sensitive && !held.has(r.id))

  return (
    <>
      <p>
        <Link to="/administration/users">← All users</Link>
      </p>
      <h1>{user.full_name}</h1>
      <p className="muted">
        {user.username} ·{' '}
        <span className={`badge${user.status === 'ACTIVE' ? '' : ' warn'}`}>
          {STATUS_LABELS[user.status] ?? user.status}
        </span>{' '}
        · Last sign-in {formatDateTime(user.last_login)}
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {message && (
        <p role="status" className="notice">
          {message}
        </p>
      )}

      <div className="card">
        <h2>Work</h2>
        <p>
          Department: {user.department?.name ?? 'None'} · Main post: {user.position ?? 'None'}
        </p>
        <p className="muted small">
          These follow the person&apos;s main post and are changed in{' '}
          <Link to="/administration/organisation">Organisation</Link>.
        </p>
      </div>

      <form className="card" onSubmit={save} aria-label="Details">
        <h2>Details</h2>
        <div className="field">
          <label htmlFor="ud-name">Full name</label>
          <input
            id="ud-name"
            value={form.full_name}
            disabled={!manage}
            onChange={(e) => setForm({ ...form, full_name: e.target.value })}
          />
        </div>
        <div className="field">
          <label htmlFor="ud-email">Email</label>
          <input
            id="ud-email"
            type="email"
            value={form.email}
            disabled={!manage}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
          />
        </div>
        <div className="field">
          <label htmlFor="ud-phone">Phone</label>
          <input
            id="ud-phone"
            value={form.phone}
            disabled={!manage}
            onChange={(e) => setForm({ ...form, phone: e.target.value })}
          />
        </div>
        {manage && (
          <button type="submit" className="button primary" disabled={busy}>
            Save details
          </button>
        )}
      </form>

      <div className="card">
        <h2>Roles</h2>
        {user.roles.length === 0 && <p>No roles.</p>}
        <ul>
          {user.roles.map((r) => (
            <li key={r.id}>
              {r.name}
              {r.department ? ` (${r.department} only)` : ''}{' '}
              {manage && (
                <button
                  type="button"
                  className="button"
                  disabled={busy}
                  aria-label={`Remove ${r.name}`}
                  onClick={() =>
                    void run(
                      () => api(`/rbac/users/${id}/roles/${r.id}/`, { method: 'DELETE' }),
                      `${r.name} removed.`,
                    )
                  }
                >
                  Remove
                </button>
              )}
            </li>
          ))}
        </ul>
        {manage && (
          <>
            <div className="field">
              <label htmlFor="ud-role">Give a role</label>
              <select id="ud-role" value={roleId} onChange={(e) => setRoleId(e.target.value)}>
                <option value="">Choose a role…</option>
                {plain.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              className="button"
              disabled={busy || !roleId}
              onClick={() =>
                void run(
                  () => api(`/rbac/users/${id}/roles/`, { method: 'POST', body: { role: roleId } }),
                  'Role given.',
                ).then(() => setRoleId(''))
              }
            >
              Give role
            </button>
            {sensitive.length > 0 && (
              <p className="muted small">
                Sensitive roles ({sensitive.map((r) => r.name).join(', ')}) need a second
                person&apos;s approval: use{' '}
                <Link to="/approvals/role-grant">Grant a sensitive role</Link>.
              </p>
            )}
          </>
        )}
      </div>

      {manage && (
        <div className="card">
          <h2>Account</h2>
          <div className="field">
            <label htmlFor="ud-reason">Reason (optional, kept in the audit log)</label>
            <input id="ud-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
          </div>
          <div className="button-row">
            {user.status === 'ACTIVE' ? (
              <button
                type="button"
                className="button danger"
                disabled={busy}
                onClick={() => setStatus('INACTIVE')}
              >
                Deactivate account
              </button>
            ) : (
              <button
                type="button"
                className="button primary"
                disabled={busy}
                onClick={() => setStatus('ACTIVE')}
              >
                Activate account
              </button>
            )}
            <button
              type="button"
              className="button"
              disabled={busy}
              onClick={() =>
                void run(
                  () => api(`/users/${id}/unlock/`, { method: 'POST', body: {} }),
                  'Sign-in lockout cleared.',
                )
              }
            >
              Clear sign-in lockout
            </button>
            <button type="button" className="button" disabled={busy} onClick={sendResetLink}>
              Send a password reset link
            </button>
            {user.two_factor?.enabled && !user.two_factor.required && (
              <button type="button" className="button" disabled={busy} onClick={resetTwoFactor}>
                Reset two-factor sign-in
              </button>
            )}
          </div>
          {user.two_factor?.enabled && user.two_factor.required && (
            <form onSubmit={requestTwoFactorReset} aria-label="Request two-factor reset">
              <h3>Request a two-factor reset</h3>
              <p className="muted small">
                This person must use two-factor sign-in
                {user.two_factor.required_because?.length
                  ? ` (${user.two_factor.required_because.join('; ')})`
                  : ''}
                , so the reset needs approval: by the Executive Director, or by the designated Board
                representative when it is the Executive Director&apos;s own reset.
              </p>
              <label htmlFor="tf-identity">How did you confirm who is asking?</label>
              <input
                id="tf-identity"
                required
                minLength={15}
                value={identityCheck}
                onChange={(e) => setIdentityCheck(e.target.value)}
              />
              <label htmlFor="tf-reason">Why is it needed?</label>
              <input
                id="tf-reason"
                required
                minLength={10}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
              <button type="submit" className="button primary" disabled={busy}>
                Send for approval
              </button>
              {sentRequest && (
                <p role="status">
                  Sent as {sentRequest.number}.{' '}
                  <Link to={`/approvals/${sentRequest.id}`}>Open the request</Link>
                </p>
              )}
            </form>
          )}
          <p className="muted small">
            Accounts are never deleted. The reset link goes only to the e-mail address on record;
            nobody else ever sees the new password. Two-factor can be reset directly only for
            accounts that do not need it; otherwise it goes through approval.
          </p>
        </div>
      )}
    </>
  )
}
