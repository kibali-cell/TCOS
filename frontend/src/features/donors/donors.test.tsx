import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { meAs, mockApi } from '../../test/mockApi'
import { AuthProvider } from '../auth/AuthContext'

const SUMMARY = {
  year: 2026,
  confirmed_tzs: 250000,
  restricted_tzs: 0,
  unrestricted_tzs: 250000,
  gifts_confirmed: 1,
  gifts_waiting_for_finance: 2,
  pledges_outstanding_tzs: 500000,
  pledges_overdue: 1,
  donors: 1,
  note: 'Only gifts verified and posted in Finance count as confirmed.',
}
const ROW = {
  id: 'd1',
  number: 'DON-0001',
  kind_label: 'Organisation',
  name: 'Friends of Tuleeni',
  country: 'UK',
  prefers_anonymity: false,
  consent_to_contact: false,
}
const DETAIL = {
  ...ROW,
  contact_person: '',
  email: '',
  phone: '',
  address: '',
  notes: '',
  consent_recorded_on: null,
  pledges: [],
  contributions: [
    {
      id: 'g1',
      number: 'GFT-2026-0001',
      amount_tzs: 250000,
      received_on: '2026-12-01',
      restricted: false,
      designated_purpose: '',
      status: 'RECORDED',
      status_label: 'Recorded, waiting for Finance',
      ledger_entry_number: '',
    },
  ],
  communications: [],
}
const BASE = {
  'GET /donors/donors/?': { body: { results: [ROW] } },
  'GET /donors/summary/': { body: SUMMARY },
  'GET /donors/donors/d1/': { body: DETAIL },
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

describe('Donors', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows confirmed giving, and says a recorded gift is waiting for Finance', async () => {
    mockApi({ 'GET /auth/me/': meAs({ donors: { VIEW: 'ALL' } }), ...BASE })
    renderAt('/donors')
    expect(await screen.findByText(/Confirmed:/)).toHaveTextContent('TZS 250,000')
    await userEvent.click(await screen.findByRole('button', { name: /DON-0001/ }))
    expect(await screen.findByText(/Recorded, waiting for Finance/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add donor' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Record gift' })).not.toBeInTheDocument()
  })

  it('offers the recording forms to donor staff and sends a new donor to the server', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs({ donors: { VIEW: 'ALL', CREATE: 'ALL', EDIT: 'ALL' } }),
      ...BASE,
      'POST /donors/donors/': { status: 201, body: DETAIL },
    })
    renderAt('/donors')
    await userEvent.type(await screen.findByLabelText('Name'), 'New Donor')
    await userEvent.click(screen.getByRole('button', { name: 'Add donor' }))
    await vi.waitFor(() =>
      expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
        kind: 'INDIVIDUAL',
        name: 'New Donor',
        consent_to_contact: false,
      }),
    )
  })
})
