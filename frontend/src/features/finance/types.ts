import type { DocumentInfo } from '../../components/FileUpload'

export interface Account {
  id: string
  name: string
  kind: string
  kind_label: string
  opening_balance_tzs: number
  opening_date: string
  balance_tzs: number
  is_active: boolean
}
export interface Category {
  id: string
  name: string
  kind: 'INCOME' | 'EXPENSE'
}
export interface Entry {
  id: string
  number: string
  entry_date: string
  kind: 'INCOME' | 'EXPENSE' | 'TRANSFER'
  kind_label: string
  amount_tzs: number
  account: string
  to_account: string | null
  category: string | null
  description: string
  payee: string
  reference: string
  reverses: string | null
  is_reversed: boolean
  recorded_by: string | null
  approved_by: string | null
  request_id: string | null
  attachments?: DocumentInfo[]
  can_attach_files?: boolean
}
export interface Pending {
  request_id: string
  request_number: string
  status: string
  title: string
  amount_tzs: number
  risk_level: string
  what: string
  requested_by: string | null
}
export interface Summary {
  from: string
  to: string
  income_tzs: number
  expense_tzs: number
  net_tzs: number
  income_by_category: { category: string; total_tzs: number }[]
  expense_by_category: { category: string; total_tzs: number }[]
}
export const ACCOUNT_KINDS: [string, string][] = [
  ['BANK', 'Bank account'],
  ['CASH', 'Cash'],
  ['MOBILE', 'Mobile money'],
]

export type PayableOrder = {
  id: string
  number: string
  supplier: string
  total_tzs: number
  paid_tzs: number
  awaiting_approval_tzs: number
  remaining_tzs: number
  status: string
  status_label: string
  has_discrepancy: boolean
}
