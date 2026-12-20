import type { DocumentInfo } from '../../components/FileUpload'
import type { ChildBasic } from '../children/types'

export interface Profile {
  blood_group: string
  allergies: string
  chronic_conditions: string
  disabilities: string
  notes: string
  version: number
}
export interface Consultation {
  id: string
  seen_on: string
  kind: string
  kind_label: string
  complaint: string
  findings: string
  diagnosis: string
  treatment: string
  follow_up_on: string | null
  corrects: string | null
  author: string | null
}
export interface Immunisation {
  id: string
  vaccine: string
  dose: string
  given_on: string
  next_due_on: string | null
  corrects: string | null
  author: string | null
}
export interface Measurement {
  id: string
  measured_on: string
  weight_kg: string | null
  height_cm: string | null
  corrects: string | null
  author: string | null
}
export interface Medication {
  id: string
  medicine: string
  dose: string
  frequency: string
  started_on: string
  planned_end_on: string | null
  reason: string
  status: 'ACTIVE' | 'STOPPED'
  stopped_on: string | null
  stop_reason: string
  prescribed_by: string | null
}
export interface MedicalRecord {
  child: ChildBasic
  profile: Profile
  consultations: Consultation[]
  immunisations: Immunisation[]
  measurements: Measurement[]
  medications: Medication[]
  attachments: DocumentInfo[]
  can_attach_files: boolean
}
export interface DueItem {
  kind: 'FOLLOW_UP' | 'VACCINE_DUE' | 'COURSE_ENDS'
  due_on: string
  detail: string
  child_id: string
  admission_number: string
  name: string
}
export const KINDS: [string, string][] = [
  ['ILLNESS', 'Illness'],
  ['CHECKUP', 'Check-up'],
  ['INJURY', 'Injury'],
  ['DENTAL', 'Dental'],
  ['MENTAL_HEALTH', 'Mental health'],
  ['REFERRAL', 'Referral to hospital or clinic'],
  ['OTHER', 'Other'],
]
export const DUE_LABEL: Record<DueItem['kind'], string> = {
  FOLLOW_UP: 'Follow-up visit',
  VACCINE_DUE: 'Vaccine dose due',
  COURSE_ENDS: 'Medicine course ends',
}
