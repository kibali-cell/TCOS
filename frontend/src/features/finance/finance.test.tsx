import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { AuthProvider } from '../auth/AuthContext'
import { meAs, mockApi } from '../../test/mockApi'

const ACCOUNT = {
  id: 'a1',
  name: 'Main bank',
  kind: 'BANK',
  kind_label: 'Bank account',
  opening_balance_tzs: 1000000,
  opening_date: '2026-10-01',
  balance_tzs: 1250000,
  is_active: true,
}
const SUMMARY = {
  from: '2026-12-01',
  to: '2026-12-20',
  income_tzs: 500000,
  expense_tzs: 100000,
  net_tzs: 400000,
  income_by_category: [],
  expense_by_category: [],
}
const FIN = { finance: { VIEW: 'ALL', CREATE: 'ALL', EDIT: 'ALL', EXPORT: 'ALL' } }
const BASE = {
  'GET /finance/accounts/': { body: { results: [ACCOUNT] } },
  'GET /finance/categories/': {
    body: {
      results: [
        { id: 'c1', name: 'Donations', kind: 'INCOME' },
        { id: 'c2', name: 'Food and supplies', kind: 'EXPENSE' },
      ],
    },
  },
  'GET /finance/pending/': { body: { results: [] } },
  'GET /finance/summary/': { body: SUMMARY },
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  )
}
afterEach(() => vi.unstubAllGlobals())

describe('finance', () => {
  it('shows balances and the month, from the server', async () => {
    mockApi({ 'GET /auth/me/': meAs(FIN), ...BASE })
    renderAt('/finance')
    expect(await screen.findByText('TZS 1,250,000')).toBeInTheDocument()
    expect(screen.getByText(/Income TZS 500,000/)).toBeInTheDocument()
    expect(screen.getByText(/not yet reconciled/)).toBeInTheDocument()
  })

  it('sends a payment for approval and says it is not posted yet', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs(FIN),
      ...BASE,
      'POST /finance/payments/': {
        status: 201,
        body: { request_id: 'r1', request_number: 'REQ-9' },
      },
    })
    renderAt('/finance')
    await screen.findByText('TZS 1,250,000')
    await userEvent.selectOptions(screen.getByLabelText('Pay from'), 'a1')
    await userEvent.selectOptions(screen.getByLabelText('Category', { selector: '#pay-cat' }), 'c2')
    await userEvent.type(
      screen.getByLabelText('Amount (whole shillings)', { selector: '#pay-amount' }),
      '100000',
    )
    await userEvent.type(screen.getByLabelText('What it is for'), 'Rice')
    await userEvent.selectOptions(screen.getByLabelText('Why this is not a purchase'), 'UTILITIES')
    await userEvent.click(screen.getByRole('button', { name: 'Send for approval' }))
    expect(await screen.findByText(/Sent as REQ-9/)).toBeInTheDocument()
    const post = calls.find((c) => c.method === 'POST')
    expect(post?.body).toMatchObject({
      kind: 'EXPENSE',
      amount_tzs: 100000,
      account: 'a1',
      category: 'c2',
      to_account: null,
    })
  })

  it('asks for the exception reason when a payment is not a normal purchase-order payment', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs(FIN),
      ...BASE,
      'GET /finance/purchase-orders/': {
        body: {
          results: [
            {
              id: 'p1',
              number: 'PO-2026-0001',
              supplier: 'Moshi Traders',
              total_tzs: 100000,
              paid_tzs: 0,
              awaiting_approval_tzs: 0,
              remaining_tzs: 100000,
              status: 'ISSUED',
              status_label: 'Issued',
              has_discrepancy: false,
            },
          ],
        },
      },
      'POST /finance/payments/': {
        status: 201,
        body: { request_id: 'r2', request_number: 'REQ-10' },
      },
    })
    renderAt('/finance')
    await screen.findByText('TZS 1,250,000')
    await userEvent.selectOptions(screen.getByLabelText('Pay from'), 'a1')
    await userEvent.selectOptions(screen.getByLabelText('Category', { selector: '#pay-cat' }), 'c2')
    await userEvent.type(
      screen.getByLabelText('Amount (whole shillings)', { selector: '#pay-amount' }),
      '30000',
    )
    await userEvent.type(screen.getByLabelText('What it is for'), 'Deposit')
    await userEvent.selectOptions(screen.getByLabelText('Purchase order this pays'), 'p1')
    expect(screen.queryByLabelText('Why this is not a purchase')).not.toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText('Type of payment'), 'DEPOSIT')
    await userEvent.type(
      screen.getByLabelText('Reason for the exception'),
      'Supplier needs a deposit',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Send for approval' }))
    expect(await screen.findByText(/Sent as REQ-10/)).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      purchase_order: 'p1',
      exception_type: 'DEPOSIT',
      non_procurement_reason: '',
    })
  })

  it('hides the recording forms and the export for read-only viewers', async () => {
    mockApi({
      'GET /auth/me/': meAs({ finance: { VIEW: 'ALL' } }),
      ...BASE,
      'GET /finance/entries/?': { body: { count: 0, results: [] } },
    })
    renderAt('/finance')
    await screen.findByText('TZS 1,250,000')
    expect(screen.queryByRole('button', { name: 'Send for verification' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add account' })).not.toBeInTheDocument()
  })

  it('offers the export only with the export right', async () => {
    mockApi({
      'GET /auth/me/': meAs({ finance: { VIEW: 'ALL' } }),
      'GET /finance/entries/?': { body: { count: 0, results: [] } },
    })
    renderAt('/finance/ledger')
    await screen.findByText('No entries to show.')
    expect(screen.queryByRole('link', { name: /Download/ })).not.toBeInTheDocument()
  })
})
