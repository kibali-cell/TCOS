import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { AuthProvider } from '../auth/AuthContext'
import { meAs, mockApi } from '../../test/mockApi'

const PERSON = {
  id: 'e1',
  number: 'EMP-2026-0001',
  name: 'Asha Mushi',
  first_name: 'Asha',
  last_name: 'Mushi',
  department: { id: 'd1', name: 'Care' },
  position: null,
  job_title: 'Caregiver',
  employment_type: 'PERMANENT',
  employment_type_label: 'Permanent',
  status: 'ACTIVE',
  status_label: 'Employed',
  start_date: '2024-01-15',
  end_date: null,
  phone: '',
  email: '',
}
const BASE = {
  'GET /hr/employees/?status=ACTIVE': { body: { results: [PERSON] } },
  'GET /hr/departments/': { body: { results: [{ id: 'd1', name: 'Care', positions: [] }] } },
  'GET /hr/leave-types/': { body: { results: [] } },
  'GET /hr/leave/?status=PENDING': { body: { results: [] } },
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

describe('Human Resources', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('lists staff and offers the forms to HR staff', async () => {
    mockApi({ 'GET /auth/me/': meAs({ hr: { VIEW: 'ALL', CREATE: 'ALL', EDIT: 'ALL' } }), ...BASE })
    renderAt('/hr')
    expect(await screen.findByRole('link', { name: /Asha Mushi/ })).toBeInTheDocument()
    expect(screen.getByRole('form', { name: 'Add an employee' })).toBeInTheDocument()
    expect(screen.getByRole('form', { name: 'Request leave for an employee' })).toBeInTheDocument()
  })

  it('shows the directory read-only to someone who can only view', async () => {
    mockApi({ 'GET /auth/me/': meAs({ hr: { VIEW: 'ALL' } }), ...BASE })
    renderAt('/hr')
    expect(await screen.findByRole('link', { name: /Asha Mushi/ })).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Add an employee' })).not.toBeInTheDocument()
  })

  it('does not offer the personal tier without edit rights', async () => {
    mockApi({
      'GET /auth/me/': meAs({ hr: { VIEW: 'ALL' } }),
      'GET /hr/employees/e1/': {
        body: { ...PERSON, balances: [], can_see_personal: false, end_reason_label: '' },
      },
    })
    renderAt('/hr/e1')
    expect(await screen.findByText(/only available to HR staff/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Open personal details' })).not.toBeInTheDocument()
  })

  it('keeps personal details closed until they are opened on purpose', async () => {
    mockApi({
      'GET /auth/me/': meAs({ hr: { VIEW: 'ALL', EDIT: 'ALL' } }),
      'GET /hr/employees/e1/': {
        body: { ...PERSON, balances: [], can_see_personal: true, end_reason_label: '' },
      },
    })
    renderAt('/hr/e1')
    expect(await screen.findByRole('button', { name: 'Open personal details' })).toBeInTheDocument()
    expect(screen.queryByLabelText('National ID number')).not.toBeInTheDocument()
  })

  it('asks for the fair procedure only for employer-initiated endings', async () => {
    mockApi({
      'GET /auth/me/': meAs({ hr: { VIEW: 'ALL', EDIT: 'ALL' } }),
      'GET /hr/employees/e1/': {
        body: { ...PERSON, balances: [], can_see_personal: true, end_reason_label: '' },
      },
    })
    renderAt('/hr/e1')
    const reason = await screen.findByLabelText('Reason')
    expect(screen.queryByLabelText(/fair procedure/)).not.toBeInTheDocument()
    await userEvent.selectOptions(reason, 'DISMISSED')
    expect(screen.getByLabelText(/fair procedure/)).toBeInTheDocument()
  })

  it('replaces the end form with a notice while a termination is waiting', async () => {
    mockApi({
      'GET /auth/me/': meAs({ hr: { VIEW: 'ALL', EDIT: 'ALL' } }),
      'GET /hr/employees/e1/': {
        body: {
          ...PERSON,
          balances: [],
          can_see_personal: true,
          end_reason_label: '',
          termination_request_id: 'r1',
        },
      },
    })
    renderAt('/hr/e1')
    expect(await screen.findByText(/termination request is waiting/)).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'End employment' })).not.toBeInTheDocument()
  })
})
