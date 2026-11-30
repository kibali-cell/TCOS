import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { AuthProvider } from '../auth/AuthContext'
import { apiError, meAs, mockApi } from '../../test/mockApi'
import type { DeviceRow, HeldChange } from './types'

const HEALTH = { body: { status: 'ok', database: 'ok' } }
const SUMMARY = { body: { pending: 0, unread_notifications: 0 } }
const ADMIN = meAs({
  devices: { VIEW: 'ALL', CREATE: 'ALL', EDIT: 'ALL', APPROVE: 'ALL' },
  sync_review: { VIEW: 'ALL', APPROVE: 'ALL' },
  users: { VIEW: 'ALL' },
})
const READER = meAs({ devices: { VIEW: 'ALL' } })

const PHONE: DeviceRow = {
  id: 'd1',
  name: 'Finance phone',
  device_type: 'SMARTPHONE',
  status: 'ACTIVE',
  assigned_user: { id: 'u1', full_name: 'Alice Mwangi', username: 'alice' },
  registered_by: null,
  registered_at: '2026-11-20T08:00:00Z',
  enrolled_at: '2026-11-20T09:00:00Z',
  last_seen_at: '2026-11-21T09:00:00Z',
  last_sync_at: null,
  lease_expires_at: '2026-11-28T09:00:00Z',
  suspended_at: null,
  revoked_at: null,
  revoked_by: null,
  revoke_reason: '',
  wipe_acknowledged_at: null,
  key_fingerprint: 'abcd',
}
const PAGE = (rows: unknown[]) => ({
  body: { count: rows.length, next: null, previous: null, results: rows },
})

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

describe('devices', () => {
  it('registers a device and shows the one-time code', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': ADMIN,
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /users/?status=ACTIVE&page_size=100': PAGE([]),
      'GET /devices/?': PAGE([]),
      'POST /devices/': {
        status: 201,
        body: { device: { ...PHONE, name: 'Store tablet' }, enrolment_code: 'ABCD-2345-WXYZ' },
      },
    })
    renderAt('/administration/devices')
    await userEvent.type(await screen.findByLabelText('Device name'), 'Store tablet')
    await userEvent.click(screen.getByRole('button', { name: 'Register and issue code' }))
    expect(await screen.findByText('ABCD-2345-WXYZ')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      name: 'Store tablet',
      device_type: 'SMARTPHONE',
    })
  })

  it('revokes only with a reason and tells the server', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': ADMIN,
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /users/?status=ACTIVE&page_size=100': PAGE([]),
      'GET /devices/?': PAGE([PHONE]),
      'POST /devices/d1/revoke/': { body: { ...PHONE, status: 'REVOKED' } },
    })
    renderAt('/administration/devices')
    await userEvent.click(await screen.findByRole('button', { name: 'Revoke Finance phone' }))
    await userEvent.type(screen.getByLabelText('Reason'), 'Phone lost')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm revoke' }))
    await waitFor(() =>
      expect(calls.find((c) => c.path === '/devices/d1/revoke/')?.body).toEqual({
        reason: 'Phone lost',
      }),
    )
    expect(await screen.findByText('The device was revoked and signed out.')).toBeInTheDocument()
  })

  it('shows reactivation only to people allowed to, and shows server refusals', async () => {
    const suspended = { ...PHONE, status: 'SUSPENDED' as const }
    mockApi({
      'GET /auth/me/': READER,
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /devices/?': PAGE([suspended]),
    })
    renderAt('/administration/devices')
    await screen.findByText('Finance phone')
    expect(screen.queryByRole('button', { name: /Reactivate/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Revoke/ })).toBeNull()
  })

  it('shows a server refusal when reactivating', async () => {
    mockApi({
      'GET /auth/me/': ADMIN,
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /users/?status=ACTIVE&page_size=100': PAGE([]),
      'GET /devices/?': PAGE([{ ...PHONE, status: 'SUSPENDED' }]),
      'POST /devices/d1/reactivate/': apiError(
        403,
        'self_reactivation',
        'You cannot reactivate your own device.',
      ),
    })
    renderAt('/administration/devices')
    await userEvent.click(await screen.findByRole('button', { name: 'Reactivate Finance phone' }))
    await userEvent.type(
      screen.getByLabelText('How was the identity checked?'),
      'Seen in person with ID',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Confirm reactivation' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'You cannot reactivate your own device.',
    )
  })

  it('lets a reviewer discard a held change with a reason', async () => {
    const held: HeldChange = {
      id: 'h1',
      device: { id: 'd1', name: 'Finance phone' },
      entity_type: 'approvals.ApprovalRequest',
      entity_id: '',
      operation: 'CREATE',
      device_status_at_receipt: 'REVOKED',
      received_at: '2026-11-22T08:00:00Z',
      review_status: 'PENDING',
      reviewed_by: null,
      reviewed_at: null,
      review_note: '',
      applied_at: null,
      payload: {},
    }
    const { calls } = mockApi({
      'GET /auth/me/': ADMIN,
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /devices/quarantine/': PAGE([held]),
      'POST /devices/quarantine/h1/decide/': { body: { ...held, review_status: 'DISCARDED' } },
    })
    renderAt('/administration/held-changes')
    await userEvent.type(await screen.findByLabelText('Reason for your decision'), 'Not genuine')
    await userEvent.click(screen.getByRole('button', { name: 'Discard' }))
    await waitFor(() =>
      expect(calls.find((c) => c.path.endsWith('/decide/'))?.body).toEqual({
        decision: 'DISCARDED',
        note: 'Not genuine',
      }),
    )
  })

  it('shows what a held change would do, and says plainly when it cannot be applied', async () => {
    const held: HeldChange = {
      id: 'h2',
      device: { id: 'd1', name: 'Finance phone' },
      entity_type: 'approvals.ApprovalRequest',
      entity_id: 'r1',
      operation: 'UPDATE',
      device_status_at_receipt: 'REVOKED',
      received_at: '2026-11-22T08:00:00Z',
      review_status: 'PENDING',
      reviewed_by: null,
      reviewed_at: null,
      review_note: '',
      applied_at: null,
      payload: { changed_fields: { status: 'APPROVED' }, base_version: 1 },
    }
    const { calls } = mockApi({
      'GET /auth/me/': ADMIN,
      'GET /health/': HEALTH,
      'GET /approvals/summary/': SUMMARY,
      'GET /devices/quarantine/': PAGE([held]),
      'POST /devices/quarantine/h2/decide/': apiError(
        400,
        'validation_error',
        'The submitted data is not valid.',
        { detail: ['This change could not be applied, so it is still held.'] },
      ),
    })
    renderAt('/administration/held-changes')
    expect(await screen.findByText('APPROVED')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Reason for your decision'), 'Checked')
    await userEvent.click(screen.getByRole('button', { name: 'Accept and apply' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('still held')
    expect(calls.find((c) => c.path.endsWith('/decide/'))?.body).toEqual({
      decision: 'ACCEPTED',
      note: 'Checked',
    })
  })
})
