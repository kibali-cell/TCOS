import { Link } from 'react-router-dom'

import { formatDateTime } from '../lib/format'
import { indicatorOf, useSyncStatus, useVault } from './hooks'

/** The one-word state of this device, with the last successful sync. */
export function StatusIndicator() {
  const vault = useVault()
  const status = useSyncStatus()
  const { kind, label } = indicatorOf(vault.status, status)
  const offlineEnabled = vault.status !== 'none'
  return (
    <div className="status-indicator">
      <Link
        to={offlineEnabled ? '/sync/history' : '/account'}
        className={`status-pill status-${kind.toLowerCase().replace(/ /g, '-')}`}
        aria-label={`Connection status: ${label}`}
      >
        <span aria-hidden="true" className="status-dot" />
        {label}
      </Link>
      {offlineEnabled && (
        <span className="muted small status-last">
          {status.lastSyncAt
            ? `Last synced ${formatDateTime(status.lastSyncAt)}`
            : 'Not synced yet'}
        </span>
      )}
    </div>
  )
}
