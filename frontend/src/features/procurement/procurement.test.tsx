import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { meAs, mockApi } from '../../test/mockApi'
import { AuthProvider } from '../auth/AuthContext'

const REQ = {
  id: 'r1',
  number: 'REQ-2026-0001',
  department: { id: 'd1', name: 'Kitchen' },
  requested_by: 'A Storekeeper',
  justification: 'Monthly food',
  estimated_total_tzs: 100000,
  status: 'APPROVED',
  status_label: 'Approved',
  request_id: 'a1',
  approved_ceiling_tzs: null,
  quotation_exception: false,
  quotations: [],
  lines: [
    {
      id: 'l1',
      description: 'Maize flour',
      quantity: 100,
      unit: 'kg',
      estimated_unit_cost_tzs: 1000,
    },
  ],
}
const ORDER = {
  id: 'o1',
  number: 'PO-2026-0001',
  supplier: { name: 'Moshi Traders' },
  total_tzs: 100000,
  status: 'ISSUED',
  status_label: 'Issued',
  expected_date: null,
  selection_note: '',
  has_discrepancy: false,
  lines: [
    {
      id: 'ol1',
      description: 'Maize flour',
      quantity: 100,
      unit: 'kg',
      unit_cost_tzs: 1000,
      quantity_received: 0,
      stocked: true,
    },
  ],
  receipts: [],
}
const BASE = {
  'GET /procurement/policy/': {
    body: {
      provisional: true,
      one_quotation_up_to_tzs: 100000,
      two_quotations_up_to_tzs: 500000,
      price_tolerance_percent: 10,
      aggregate_days: 30,
    },
  },
  'GET /procurement/suppliers/': {
    body: { results: [{ id: 's1', name: 'Moshi Traders', phone: '', is_active: true }] },
  },
  'GET /procurement/requisitions/': { body: { results: [REQ] } },
  'GET /procurement/orders/': { body: { results: [ORDER] } },
  'GET /procurement/departments/': { body: { results: [{ id: 'd1', name: 'Kitchen' }] } },
  'GET /stores/items/': { body: { results: [] } },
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

describe('Procurement', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('offers the order form to procurement staff and the receipt form to storekeepers', async () => {
    mockApi({
      'GET /auth/me/': meAs({
        procurement: { VIEW: 'ALL', CREATE: 'ALL' },
        stores: { VIEW: 'ALL', CREATE: 'ALL' },
      }),
      ...BASE,
    })
    renderAt('/procurement')
    expect(
      await screen.findByRole('form', { name: 'Place order for REQ-2026-0001' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('form', { name: 'Receive goods for PO-2026-0001' })).toBeInTheDocument()
    expect(screen.getByRole('form', { name: 'Add a supplier' })).toBeInTheDocument()
  })

  it('is read-only for someone who can only view', async () => {
    mockApi({ 'GET /auth/me/': meAs({ procurement: { VIEW: 'ALL' } }), ...BASE })
    renderAt('/procurement')
    expect(await screen.findByText('REQ-2026-0001')).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: /Place order/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: /Receive goods/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Add a supplier' })).not.toBeInTheDocument()
  })
})

describe('Stores', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows low stock and keeps write forms for storekeepers', async () => {
    mockApi({
      'GET /auth/me/': meAs({ stores: { VIEW: 'ALL', CREATE: 'ALL' } }),
      'GET /stores/items/?': {
        body: {
          results: [
            {
              id: 'i1',
              code: 'ITM-0001',
              name: 'Rice',
              unit: 'kg',
              category: '',
              reorder_level: 50,
              stock: 10,
              low: true,
            },
          ],
        },
      },
      'GET /stores/movements/': { body: { results: [] } },
      'GET /stores/departments/': { body: { results: [] } },
    })
    renderAt('/stores')
    expect(await screen.findByText(/Low: reorder at 50/)).toBeInTheDocument()
    expect(screen.getByRole('form', { name: 'Issue stock to a department' })).toBeInTheDocument()
  })

  it('hides every write form from a read-only user', async () => {
    mockApi({
      'GET /auth/me/': meAs({ stores: { VIEW: 'ALL' } }),
      'GET /stores/items/?': { body: { results: [] } },
      'GET /stores/movements/': { body: { results: [] } },
      'GET /stores/departments/': { body: { results: [] } },
    })
    renderAt('/stores')
    expect(await screen.findByText(/No items yet/)).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: /Issue stock/ })).not.toBeInTheDocument()
  })
})
