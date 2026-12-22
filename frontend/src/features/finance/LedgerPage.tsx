import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate, formatTzs } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import type { Entry } from './types'

interface Page {
  count: number
  results: Entry[]
}

export function LedgerPage() {
  const can = useCan()
  const [params, setParams] = useSearchParams()
  const [page, setPage] = useState<Page | null>(null)
  const [error, setError] = useState<string | null>(null)
  const query = new URLSearchParams()
  for (const key of ['q', 'kind', 'from', 'to']) {
    const value = params.get(key)
    if (value) query.set(key, value)
  }

  useEffect(() => {
    api<Page>(`/finance/entries/?${query.toString()}`)
      .then((p) => {
        setPage(p)
        setError(null)
      })
      .catch((e) => setError(describeError(e)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params])

  const update = (name: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(name, value)
    else next.delete(name)
    setParams(next, { replace: true })
  }

  return (
    <>
      <p>
        <Link to="/finance">← Finance</Link>
      </p>
      <h1>Ledger</h1>
      <p className="muted">
        Every entry stays for good. A mistake is undone by a reversal that is approved like any
        other payment.
      </p>
      <div className="card">
        <div className="field">
          <label htmlFor="led-q">Search</label>
          <input
            id="led-q"
            placeholder="Description, payee, receipt or number"
            value={params.get('q') ?? ''}
            onChange={(e) => update('q', e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="led-kind">Kind</label>
          <select
            id="led-kind"
            value={params.get('kind') ?? ''}
            onChange={(e) => update('kind', e.target.value)}
          >
            <option value="">All</option>
            <option value="INCOME">Income</option>
            <option value="EXPENSE">Expense</option>
            <option value="TRANSFER">Transfer</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="led-from">From</label>
          <input
            id="led-from"
            type="date"
            value={params.get('from') ?? ''}
            onChange={(e) => update('from', e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="led-to">To</label>
          <input
            id="led-to"
            type="date"
            value={params.get('to') ?? ''}
            onChange={(e) => update('to', e.target.value)}
          />
        </div>
        {can('finance', 'EXPORT') && (
          <a className="button" href={`/api/v1/finance/export/?${query.toString()}`}>
            Download as a spreadsheet (CSV)
          </a>
        )}
      </div>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {page === null && !error && <p>Loading…</p>}
      {page && page.results.length === 0 && <div className="card">No entries to show.</div>}
      {page && page.results.length > 0 && (
        <table className="audit-table">
          <thead>
            <tr>
              <th>Number</th>
              <th>Date</th>
              <th>What</th>
              <th>Account</th>
              <th>Amount</th>
            </tr>
          </thead>
          <tbody>
            {page.results.map((e) => (
              <tr key={e.id}>
                <td data-label="Number">
                  <Link to={`/finance/ledger/${e.id}`}>{e.number}</Link>
                </td>
                <td data-label="Date">{formatDate(e.entry_date)}</td>
                <td data-label="What">
                  {e.kind_label}
                  {e.reverses ? ` (reverses ${e.reverses})` : ''}
                  {e.is_reversed ? ' (reversed)' : ''}: {e.description}
                </td>
                <td data-label="Account">
                  {e.account}
                  {e.to_account ? ` → ${e.to_account}` : ''}
                </td>
                <td data-label="Amount">{formatTzs(e.amount_tzs)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
