export interface FigureVerification {
  capacity: 'EXECUTIVE_DIRECTOR' | 'INDEPENDENT_REVIEWER'
  capacity_label: string
  by: string
  at: string
  evidence: string
  value: number
}

export interface Figure {
  key: string
  label: string
  value: number
  is_verified: boolean
  verified_at: string | null
  verifications: FigureVerification[]
  waiting_for: string[]
  can_verify_as: string[]
}

export interface Designation {
  id: string
  person: { id: string; full_name: string }
  kind: 'PRIMARY' | 'ALTERNATE'
  kind_label: string
  state: 'ACTIVE' | 'SCHEDULED' | 'EXPIRED' | 'ENDED'
  effective_from: string
  effective_to: string | null
  reason: string
  request_number: string
  approved_by: string
  ended_at: string | null
  end_reason: string
}

export interface DirectoryPerson {
  id: string
  full_name: string
  position: string
  department: string
  username?: string
}
