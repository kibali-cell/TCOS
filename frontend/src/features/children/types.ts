import type { DocumentInfo } from '../../components/FileUpload'

export interface ChildBasic {
  id: string
  admission_number: string
  first_name: string
  last_name: string
  date_of_birth: string
  dob_estimated: boolean
  sex: 'F' | 'M'
  status: string
  status_label: string
  admitted_on: string | null
  version: number
}

export interface Guardian {
  id: string
  name: string
  relationship: string
  phone: string
  address: string
  is_primary: boolean
  notes: string
}

export interface Placement {
  id: string
  kind: string
  kind_label: string
  start_date: string
  end_date: string | null
  place: string
  reason: string
}

export interface ChildDetail extends ChildBasic {
  tiers: { welfare: boolean; restricted: boolean; safeguarding_lead: boolean }
  background?: string
  exited_on?: string | null
  exit_reason?: string
  guardians?: Guardian[]
  placements?: Placement[]
  attachments?: DocumentInfo[]
  can_attach_files?: boolean
}

export interface CaseNote {
  id: string
  level: 'STANDARD' | 'RESTRICTED'
  category: string
  text: string
  corrects: string | null
  author: string | null
  created_at: string
}

export interface CarePlan {
  id: string
  title: string
  goals: string
  start_date: string
  review_due: string
  status: 'OPEN' | 'CLOSED'
  created_by: string | null
  reviews: {
    id: string
    reviewed_on: string
    outcome: string
    next_review: string | null
    reviewer: string | null
  }[]
}

export interface Concern {
  id: string
  category: string
  summary: string
  status: 'OPEN' | 'UNDER_REVIEW' | 'CLOSED'
  reported_by: string | null
  reported_at: string
  closed_at: string | null
  outcome: string
  updates: { text: string; author: string | null; created_at: string }[]
}

export interface AccessGrant {
  id: string
  user: string
  user_name: string
  reason: string
  granted_by: string
  granted_at: string
}

export const STATUS_OPTIONS: [string, string][] = [
  ['', 'Any status'],
  ['PENDING_ADMISSION', 'Waiting for admission approval'],
  ['RESIDENTIAL', 'Residential care'],
  ['OUTREACH', 'Outreach'],
  ['REINTEGRATED', 'Reintegrated with family'],
  ['EXITED', 'Exited'],
]

export const PLACEMENT_KINDS: [string, string][] = [
  ['RESIDENTIAL', 'Residential care'],
  ['OUTREACH', 'Outreach (stays with family)'],
  ['FOSTER', 'Foster family'],
  ['FAMILY', 'Returned to family'],
  ['OTHER', 'Other'],
]

export const NOTE_CATEGORIES = [
  'Home visit',
  'Counselling',
  'Behaviour',
  'Family contact',
  'Review',
  'Other',
]
export const CONCERN_CATEGORIES = ['Physical', 'Emotional', 'Sexual', 'Neglect', 'Online', 'Other']
