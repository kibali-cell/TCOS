export interface Employee {
  id: string
  number: string
  name: string
  first_name: string
  last_name: string
  department: { id: string; name: string }
  position: string | null
  job_title: string
  employment_type: string
  employment_type_label: string
  status: 'ACTIVE' | 'ENDED'
  status_label: string
  start_date: string
  end_date: string | null
  phone: string
  email: string
  has_account?: boolean
  end_reason?: string
  end_reason_label?: string
  balances?: Balance[]
  can_see_personal?: boolean
  termination_request_id?: string | null
}

export interface Balance {
  leave_type: string
  leave_type_id: string
  annual_days: number | null
  used_days: number
  remaining_days: number | null
  count_method?: 'CALENDAR' | 'WORKING'
  is_statutory?: boolean
  cycle_start?: string
  cycle_end?: string
}

export interface Personal {
  date_of_birth: string | null
  national_id: string
  home_address: string
  emergency_contact_name: string
  emergency_contact_phone: string
  bank_name: string
  bank_account: string
}

export interface LeaveType {
  id: string
  name: string
  annual_days: number | null
  is_active: boolean
  count_method?: string
  count_method_label?: string
  is_statutory?: boolean
}

export interface Leave {
  id: string
  employee: { id: string; name: string; number: string }
  leave_type: string
  start_date: string
  end_date: string
  days: number
  status: string
  status_label: string
  request_id: string | null
}

export interface DepartmentChoice {
  id: string
  name: string
  positions: { id: string; title: string }[]
}

export const EMPLOYMENT_TYPES = [
  ['PERMANENT', 'Permanent'],
  ['CONTRACT', 'Fixed-term contract'],
  ['CASUAL', 'Casual'],
  ['VOLUNTEER', 'Volunteer'],
] as const

export const END_REASONS = [
  ['RESIGNED', 'Resigned'],
  ['CONTRACT_ENDED', 'Contract ended'],
  ['DISMISSED', 'Dismissed (needs Executive Director approval)'],
  ['REDUNDANCY', 'Redundancy (needs Executive Director approval)'],
  ['RETIRED', 'Retired'],
  ['DECEASED', 'Deceased'],
  ['OTHER', 'Other (needs Executive Director approval)'],
] as const

export const EMPLOYER_INITIATED = ['DISMISSED', 'REDUNDANCY', 'OTHER']
