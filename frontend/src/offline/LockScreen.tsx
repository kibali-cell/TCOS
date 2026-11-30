import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

import { useAuth } from '../features/auth/useAuth'
import { useVault } from './hooks'
import * as vault from './vault'

/**
 * Shown instead of the app while the local data is locked. Nothing on this screen reveals who
 * the data belongs to or what it holds; the password is the only way in.
 */
export function LockScreen() {
  const { afterUnlock, signOut } = useAuth()
  const navigate = useNavigate()
  const snapshot = useVault()
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [waitUntil, setWaitUntil] = useState(0)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (waitUntil <= Date.now()) return
    const timer = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(timer)
  }, [waitUntil])

  const waiting = Math.max(0, Math.ceil((waitUntil - now) / 1000))

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (waiting > 0 || !snapshot.userId) return
    setBusy(true)
    setMessage(null)
    try {
      const result = await vault.unlock(snapshot.userId, password)
      setPassword('')
      if (result.ok) {
        await afterUnlock()
        return
      }
      if (result.reason === 'wrong') {
        setMessage(
          result.waitMs > 0
            ? `That is not the right password. Wait ${Math.ceil(result.waitMs / 1000)} seconds before trying again.`
            : 'That is not the right password.',
        )
        setNow(Date.now())
        setWaitUntil(Date.now() + result.waitMs)
      } else if (result.reason === 'throttled') {
        setNow(Date.now())
        setWaitUntil(Date.now() + result.waitMs)
        setMessage('Too many wrong passwords. Wait before trying again.')
      } else if (result.reason === 'wiped') {
        setMessage(
          'Too many wrong passwords. For safety the data on this device was erased. Sign in online to start again.',
        )
        await signOut()
        navigate('/login', { replace: true })
      } else if (result.reason === 'lease_expired') {
        setMessage(
          'This device has been offline for too long, so its data was erased. Sign in online to continue.',
        )
        await signOut()
        navigate('/login', { replace: true })
      } else {
        await signOut()
        navigate('/login', { replace: true })
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="lock-screen" aria-labelledby="lock-title">
      <form className="card lock-card" onSubmit={(e) => void onSubmit(e)} aria-label="Unlock">
        <h1 id="lock-title">TCOS is locked</h1>
        <p className="muted">
          Enter your password to open the data on this device. It locks itself when you stop using
          it.
        </p>
        <div className="field">
          <label htmlFor="unlock-password">Password</label>
          <input
            id="unlock-password"
            type="password"
            autoComplete="current-password"
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </div>
        {message && (
          <p role="alert" className="form-error">
            {message}
          </p>
        )}
        {waiting > 0 && (
          <p role="status" className="muted">
            You can try again in {waiting} s.
          </p>
        )}
        <div className="button-row">
          <button type="submit" className="button primary" disabled={busy || waiting > 0}>
            Unlock
          </button>
          <button
            type="button"
            className="button"
            onClick={() => void signOut().then(() => navigate('/login', { replace: true }))}
          >
            Sign out
          </button>
        </div>
        <p className="muted small">
          Forgot your password? Changes that have not been sent yet cannot be recovered. Signing in
          online with a reset password starts this device afresh.
        </p>
      </form>
    </main>
  )
}
