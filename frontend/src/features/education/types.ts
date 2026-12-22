import type { DocumentInfo } from '../../components/FileUpload'
import type { ChildBasic } from '../children/types'

export interface School {
  id: string
  name: string
  level: string
  level_label: string
  location: string
}
export interface EducationProfile {
  previous_schooling: string
  learning_needs: string
  support_plan: string
  aspirations: string
  version: number
}
export interface Enrolment {
  id: string
  school: string
  class_name: string
  year: number
  started_on: string
  status: string
  status_label: string
  ended_on: string | null
  end_reason: string
}
export interface Assessment {
  id: string
  enrolment: string
  year: number
  term: number
  assessment_type: string | null
  subject: string
  score: string
  max_score: string
  percent: number
  grade: string
  grade_scale: string | null
  remarks: string
  corrects: string | null
}
export interface AssessmentType {
  id: string
  name: string
}
export interface GradeBand {
  grade: string
  min_percent: string
  meaning: string
}
export interface GradeScale {
  id: string
  name: string
  version_number: number
  is_active: boolean
  state: 'PROPOSED' | 'ACTIVE' | 'SUPERSEDED' | 'REJECTED'
  state_label: string
  reason: string
  created_at: string
  bands: GradeBand[]
}
export interface Attendance {
  id: string
  enrolment: string
  year: number
  term: number
  days_open: number
  days_present: number
  percent: number | null
}
export interface EducationRecord {
  child: ChildBasic
  profile: EducationProfile
  enrolments: Enrolment[]
  assessments: Assessment[]
  attendance: Attendance[]
  attachments: DocumentInfo[]
  can_attach_files: boolean
}
export interface AttentionItem {
  kind: 'NOT_ENROLLED' | 'LOW_ATTENDANCE'
  detail: string
  child_id: string
  admission_number: string
  name: string
}
export const LEVELS: [string, string][] = [
  ['NURSERY', 'Nursery'],
  ['PRIMARY', 'Primary'],
  ['SECONDARY', 'Secondary'],
  ['VOCATIONAL', 'Vocational or college'],
  ['SPECIAL', 'Special needs school'],
]
export const ATTENTION_LABEL: Record<AttentionItem['kind'], string> = {
  NOT_ENROLLED: 'Not in school',
  LOW_ATTENDANCE: 'Low attendance',
}
