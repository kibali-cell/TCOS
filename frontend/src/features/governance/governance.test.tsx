import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { AuthProvider } from '../auth/AuthContext'
import { apiError, meAs, mockApi } from '../../test/mockApi'

const HEALTH = { body: { status: 'ok', database: 'ok' } }
const SUMMARY = { body: { pending: 0, unread_notifications: 0 } }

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

const figure = (over = {}) => ({
  key: 'children_total',
  label: 'Children',
  value: 85,
  is_verified: false,
  verified_at: null,
  verifications: [],
  waiting_for: ['Executive Director', 'Independent reviewer'],
  can_verify_as: ['EXECUTIVE_DIRECTOR'],
  ...over,
})

describe('governance screens', () => {
  it('shows a figure as unverified and sends a verification with evidence and password', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs({ administration: { VIEW: 'ALL' }, approvals: { APPROVE: 'ALL' } }),
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /dashboard/reference-figures/': { body: { results: [figure()] } },
      'POST /dashboard/reference-figures/children_total/verify/': { body: {} },
    })
    renderAt('/administration/reference-figures')
    expect(await screen.findByText(/not yet verified/i)).toBeInTheDocument()
    await userEvent.click(
      screen.getByRole('button', { name: /Verify Children as Executive Director/ }),
    )
    await userEvent.type(
      screen.getByLabelText('What did you check this against?'),
      'Register count of 27 Nov',
    )
    await userEvent.type(screen.getByLabelText('Your password'), 'secret-pass-1')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm verification' }))
    const post = calls.find((c) => c.path.endsWith('/verify/'))
    expect(post?.body).toEqual({ evidence: 'Register count of 27 Nov', password: 'secret-pass-1' })
  })

  it('reports a refusal when the same person tries to verify twice', async () => {
    mockApi({
      'GET /auth/me/': meAs({ administration: { VIEW: 'ALL' }, approvals: { APPROVE: 'ALL' } }),
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /dashboard/reference-figures/': { body: { results: [figure()] } },
      'POST /dashboard/reference-figures/children_total/verify/': apiError(
        403,
        'not_allowed',
        'You have already verified this figure.',
      ),
    })
    renderAt('/administration/reference-figures')
    await userEvent.click(await screen.findByRole('button', { name: /Verify Children/ }))
    await userEvent.type(
      screen.getByLabelText('What did you check this against?'),
      'Register count of 27 Nov',
    )
    await userEvent.type(screen.getByLabelText('Your password'), 'x')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm verification' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/already verified/)
  })

  it('shows a completed verification with both names and the date', async () => {
    mockApi({
      'GET /auth/me/': meAs({ administration: { VIEW: 'ALL' } }),
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /dashboard/reference-figures/': {
        body: {
          results: [
            figure({
              is_verified: true,
              verified_at: '2026-11-27T09:00:00Z',
              can_verify_as: [],
              waiting_for: [],
              verifications: [
                {
                  capacity: 'EXECUTIVE_DIRECTOR',
                  capacity_label: 'Executive Director',
                  by: 'A Director',
                  at: '2026-11-27T08:00:00Z',
                  evidence: 'Register',
                  value: 85,
                },
                {
                  capacity: 'INDEPENDENT_REVIEWER',
                  capacity_label: 'Independent reviewer',
                  by: 'B Member',
                  at: '2026-11-27T09:00:00Z',
                  evidence: 'Files',
                  value: 85,
                },
              ],
            }),
          ],
        },
      },
    })
    renderAt('/administration/reference-figures')
    expect(await screen.findByText(/Verified by two people/)).toBeInTheDocument()
    expect(screen.getByText(/A Director/)).toBeInTheDocument()
    expect(screen.getByText(/B Member/)).toBeInTheDocument()
  })

  it('lists Board representative designations and sends a request for approval', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs({ approvals: { VIEW: 'ALL' } }),
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /approvals/board-representative/': { body: { results: [] } },
      'GET /organisation/people/?q=': {
        body: {
          count: 1,
          next: null,
          previous: null,
          results: [{ id: 'p1', full_name: 'B Member', position: '', department: '' }],
        },
      },
      'POST /approvals/board-representative/': {
        status: 201,
        body: { id: 'r1', request_number: 'APR-2026-0001' },
      },
    })
    renderAt('/approvals/board-representative')
    expect(
      await screen.findByText(/No Board representative has been designated/),
    ).toBeInTheDocument()
    await userEvent.selectOptions(await screen.findByLabelText('Board Member'), 'p1')
    await userEvent.type(
      screen.getByLabelText('Reason'),
      'Chair is the designated alternative approver',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Send for Board approval' }))
    expect(await screen.findByText(/APR-2026-0001/)).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      action: 'DESIGNATE',
      user: 'p1',
      kind: 'PRIMARY',
    })
  })

  it('shows the directory with name, position and department only', async () => {
    mockApi({
      'GET /auth/me/': meAs({ administration: { VIEW: 'ALL' } }),
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /organisation/people/?q=': {
        body: {
          count: 1,
          next: null,
          previous: null,
          results: [
            { id: 'p1', full_name: 'Alice Mwangi', position: 'Accountant', department: 'Finance' },
          ],
        },
      },
    })
    renderAt('/directory')
    expect(await screen.findByText('Accountant')).toBeInTheDocument()
    expect(screen.getByText('Finance')).toBeInTheDocument()
    expect(screen.queryByText(/username/i)).not.toBeInTheDocument()
  })
})
