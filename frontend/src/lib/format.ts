const TIME_ZONE = 'Africa/Dar_es_Salaam'

/** Date and time in the institution's time zone, e.g. "20 Nov 2026, 07:12". */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('en-GB', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: TIME_ZONE,
  }).format(date)
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/** Date only in the institution's time zone, e.g. "20 Nov 2026". */
export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value.length === 10 ? `${value}T12:00:00` : value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeZone: TIME_ZONE }).format(date)
}

/** Whole Tanzanian shillings, e.g. "TZS 1,250,000". */
export function formatTzs(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return `TZS ${new Intl.NumberFormat('en-GB').format(value)}`
}
