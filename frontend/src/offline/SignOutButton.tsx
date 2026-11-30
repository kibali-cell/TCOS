import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useAuth } from '../features/auth/useAuth'
import { useSyncStatus, useVault } from './hooks'

/**
 * Secure sign-out. On a device with local data it asks whether to keep that data (locked, for
 * next time) or clear it. Clearing is the default and the only quick way out on a shared
 * computer; unsynced changes are called out first.
 */
export function SignOutButton() {
  const { signOut } = useAuth()
  const navigate = useNavigate()
  const snapshot = useVault()
  const status = useSyncStatus()
  const [asking, setAsking] = useState(false)

  async function go(clearLocal: boolean) {
    await signOut({ clearLocal })
    navigate('/login', { replace: true })
  }

  if (snapshot.status === 'none') {
    return (
      <button type="button" className="button" onClick={() => void signOut()}>
        Sign out
      </button>
    )
  }
  const unsynced = status.pending + status.issues
  return (
    <>
      <button type="button" className="button" onClick={() => setAsking(true)}>
        Sign out
      </button>
      {asking && (
        <div className="modal-backdrop">
          <div role="alertdialog" aria-labelledby="signout-title" className="card modal">
            <h2 id="signout-title">Sign out</h2>
            <p>Keep the data on this device for next time, or clear it?</p>
            {unsynced > 0 && (
              <p role="alert" className="form-error">
                {unsynced} change(s) have not been accepted by the server yet. Clearing loses them.
              </p>
            )}
            <div className="button-row">
              <button type="button" className="button primary" onClick={() => void go(true)}>
                Clear and sign out
              </button>
              <button type="button" className="button" onClick={() => void go(false)}>
                Keep (locked) and sign out
              </button>
              <button type="button" className="button" onClick={() => setAsking(false)}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
