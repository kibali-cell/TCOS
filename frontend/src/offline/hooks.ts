import { useSyncExternalStore } from 'react'

import { getStatus, subscribeStatus, type SyncStatus } from './sync'
import * as vault from './vault'

export function useVault() {
  return useSyncExternalStore(vault.subscribe, vault.getSnapshot)
}

export function useSyncStatus(): SyncStatus {
  return useSyncExternalStore(subscribeStatus, getStatus)
}

export type Indicator = 'Online' | 'Offline' | 'Syncing' | 'Pending' | 'Needs attention' | 'Locked'

/** One word for the corner of the screen (HYBRID_ARCHITECTURE section 8). */
export function indicatorOf(
  vaultStatus: string,
  s: SyncStatus,
): { kind: Indicator; label: string } {
  if (vaultStatus === 'locked') return { kind: 'Locked', label: 'Locked' }
  if (s.syncing) return { kind: 'Syncing', label: 'Syncing…' }
  if (s.issues > 0) {
    return { kind: 'Needs attention', label: `Needs attention (${s.issues})` }
  }
  if (!s.online) {
    return {
      kind: 'Offline',
      label: s.pending > 0 ? `Offline · Pending changes (${s.pending})` : 'Offline',
    }
  }
  if (s.pending > 0) return { kind: 'Pending', label: `Pending changes (${s.pending})` }
  return { kind: 'Online', label: 'Online' }
}
