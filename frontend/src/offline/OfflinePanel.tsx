import { useState } from 'react'

import { formatDateTime } from '../lib/format'
import { useSyncStatus, useVault } from './hooks'
import { syncNow } from './sync'
import * as vault from './vault'

/** The account page's view of this device's local data: what it holds, and how to clear it. */
export function OfflinePanel() {
  const snapshot = useVault()
  const status = useSyncStatus()
  const [confirming, setConfirming] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  if (snapshot.status === 'none') {
    return (
      <section className="card" aria-labelledby="offline-heading">
        <h2 id="offline-heading">Working offline</h2>
        <p className="muted">
          This browser is not set up for offline work. An Administrator can register this device;
          then sign in on it.
        </p>
        {status.storageFull && (
          <p role="alert" className="form-error">
            There is not enough space on this device to save data.
          </p>
        )}
      </section>
    )
  }

  async function clear() {
    await vault.eraseEverything()
    setConfirming(false)
    setMessage('The data on this device was erased. Sign in online to start again.')
  }

  return (
    <section className="card" aria-labelledby="offline-heading">
      <h2 id="offline-heading">Working offline</h2>
      <p>
        Data for offline work is kept on this device, encrypted with a key made from your password.
        It locks after a period of no use and is erased if this device stays offline too long.
      </p>
      <ul className="plain small">
        <li>Last synced: {status.lastSyncAt ? formatDateTime(status.lastSyncAt) : 'not yet'}</li>
        <li>Changes waiting to sync: {status.pending}</li>
        <li>Items needing attention: {status.issues}</li>
      </ul>
      <p className="muted small">
        If you forget your password, or clear this device, changes that have not synced are lost.
      </p>
      {message && (
        <p role="status" className="status-ok">
          {message}
        </p>
      )}
      <div className="button-row">
        <button
          type="button"
          className="button"
          disabled={!status.online || snapshot.status !== 'unlocked' || status.syncing}
          onClick={() => void syncNow('manual', { force: true })}
        >
          Sync now
        </button>
        <button type="button" className="button danger" onClick={() => setConfirming(true)}>
          Clear data on this device
        </button>
      </div>
      {confirming && (
        <div role="alertdialog" aria-labelledby="clear-title" className="card warning-card">
          <h3 id="clear-title">Clear the data on this device?</h3>
          {status.pending + status.issues > 0 ? (
            <p>
              {status.pending + status.issues} change(s) have not been accepted by the server. They
              will be lost.
            </p>
          ) : (
            <p>Everything is synchronised, so nothing will be lost.</p>
          )}
          <div className="button-row">
            {status.pending > 0 && status.online && (
              <button
                type="button"
                className="button primary"
                onClick={() => void syncNow('before clearing', { force: true })}
              >
                Sync first
              </button>
            )}
            <button type="button" className="button danger" onClick={() => void clear()}>
              Clear it anyway
            </button>
            <button type="button" className="button" onClick={() => setConfirming(false)}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
