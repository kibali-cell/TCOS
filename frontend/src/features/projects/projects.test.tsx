import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { meAs, mockApi } from '../../test/mockApi'
import { AuthProvider } from '../auth/AuthContext'

const ROW = {
  id: 'p1',
  number: 'PRJ-2026-001',
  title: 'Borehole',
  status: 'PLANNED',
  status_label: 'Planned',
  manager: 'Pat Manager',
  planned_start: '2026-12-01',
  planned_end: '2027-03-01',
  budget_tzs: 2000000,
  request_id: null,
}
const DETAIL = {
  ...ROW,
  department: null,
  objective: 'Provide clean water for the Home',
  actual_start: null,
  closed_on: null,
  closing_note: '',
  beneficiary_estimate: 85,
  spent_tzs: 0,
  percent_complete: null,
  milestones: [],
  notes: [],
}
const BASE = {
  'GET /projects/projects/?': { body: { results: [ROW] } },
  'GET /projects/summary/': {
    body: {
      planned: 1,
      active: 0,
      on_hold: 0,
      completed: 0,
      overdue_milestones: 0,
      live_budget_tzs: 0,
      live_spent_tzs: 0,
      note: 'Budgets are planning figures. Spending is not blocked at the budget.',
    },
  },
  'GET /projects/projects/p1/': { body: DETAIL },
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

describe('Projects', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows projects read-only to viewers, with no way to start one', async () => {
    mockApi({ 'GET /auth/me/': meAs({ projects: { VIEW: 'ALL' } }), ...BASE })
    renderAt('/projects')
    await userEvent.click(await screen.findByRole('button', { name: /PRJ-2026-001/ }))
    expect(await screen.findByText(/about 85 beneficiaries/)).toBeInTheDocument()
    expect(screen.getByText(/Budgets are planning figures/)).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /Ask the Executive Director/ }),
    ).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Create project' })).not.toBeInTheDocument()
  })

  it('lets the project manager ask the Executive Director to approve the start', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs({ projects: { VIEW: 'ALL', CREATE: 'ALL', EDIT: 'ALL' } }),
      ...BASE,
      'POST /projects/projects/p1/start/': { status: 201, body: { request_id: 'r1' } },
    })
    renderAt('/projects')
    await userEvent.click(await screen.findByRole('button', { name: /PRJ-2026-001/ }))
    await userEvent.click(
      await screen.findByRole('button', {
        name: /Ask the Executive Director to approve the start/,
      }),
    )
    expect(await screen.findByText(/Sent for approval/)).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST' && c.path.endsWith('/p1/start/'))).toBe(true)
  })
})
