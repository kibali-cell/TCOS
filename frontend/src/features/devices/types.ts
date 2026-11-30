export interface Person {
  id: string
  full_name: string
  username: string
}

export interface DeviceRow {
  id: string
  name: string
  device_type: 'COMPUTER' | 'TABLET' | 'SMARTPHONE'
  status: 'PENDING_ENROLMENT' | 'ACTIVE' | 'SUSPENDED' | 'REVOKED' | 'EXPIRED'
  assigned_user: Person | null
  registered_by: Person | null
  registered_at: string
  enrolled_at: string | null
  last_seen_at: string | null
  last_sync_at: string | null
  lease_expires_at: string | null
  suspended_at: string | null
  revoked_at: string | null
  revoked_by: Person | null
  revoke_reason: string
  wipe_acknowledged_at: string | null
  key_fingerprint: string
}

export interface OwnDevice {
  id: string
  name: string
  device_type: DeviceRow['device_type']
  status: DeviceRow['status']
  last_seen_at: string | null
  lease_expires_at: string | null
}

export interface HeldChange {
  id: string
  device: { id: string; name: string }
  entity_type: string
  entity_id: string
  operation: string
  device_status_at_receipt: string
  received_at: string
  review_status: 'PENDING' | 'ACCEPTED' | 'DISCARDED'
  reviewed_by: Person | null
  reviewed_at: string | null
  review_note: string
  applied_at: string | null
  payload: Record<string, unknown>
}

export const STATUS_LABEL: Record<DeviceRow['status'], string> = {
  PENDING_ENROLMENT: 'Waiting to be enrolled',
  ACTIVE: 'Active',
  SUSPENDED: 'Suspended',
  REVOKED: 'Revoked',
  EXPIRED: 'Lease expired',
}

export const TYPE_LABEL: Record<DeviceRow['device_type'], string> = {
  COMPUTER: 'Computer',
  TABLET: 'Tablet',
  SMARTPHONE: 'Smartphone',
}
