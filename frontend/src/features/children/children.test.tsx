import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { AuthProvider } from '../auth/AuthContext'
import { FULL_ACCESS, mockApi, meAs } from '../../test/mockApi'

const CHILD = {
  id: 'c1111111-1111-4111-8111-111111111111',
  admission_number: 'TCH-2026-0001',
  first_name: 'Test',
  last_name: 'Child',
  date_of_birth: '2016-03-04',
  dob_estimated: false,
  sex: 'F',
  status: 'PENDING_ADMISSION',
  status_label: 'Waiting for admission',
  admitted_on: null,
  version: 1,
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

describe('children', () => {
  it('lists children from the API with a search that is sent to the server', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs(FULL_ACCESS),
      'GET /children/?': { body: { count: 1, results: [CHILD] } },
      'GET /children/?q=Test': { body: { count: 1, results: [CHILD] } },
    })
    renderAt('/children')
    expect(await screen.findByRole('link', { name: 'Test Child' })).toBeInTheDocument()
    expect(screen.getByText('TCH-2026-0001')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Search'), 'Test')
    await waitFor(() => expect(calls.some((c) => c.path === '/children/?q=Test')).toBe(true))
  })

  it('shows only basic details, and no welfare sections, without welfare access', async () => {
    mockApi({
      'GET /auth/me/': meAs({ children: { VIEW: 'ALL' } }),
      [`GET /children/${CHILD.id}/`]: {
        body: { ...CHILD, tiers: { welfare: false, restricted: false, safeguarding_lead: false } },
      },
    })
    renderAt(`/children/${CHILD.id}`)
    expect(await screen.findByRole('heading', { name: 'Test Child' })).toBeInTheDocument()
    expect(screen.getByText(/basic details only/i)).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Background' })).not.toBeInTheDocument()
    expect(screen.queryByText(/Safeguarding/i)).not.toBeInTheDocument()
  })

  it('sends an admission request to the server for approval', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs({ ...FULL_ACCESS, children: { VIEW: 'ALL', EDIT: 'ALL' } }),
      [`GET /children/${CHILD.id}/`]: {
        body: {
          ...CHILD,
          tiers: { welfare: true, restricted: false, safeguarding_lead: false },
          background: '',
          guardians: [],
          placements: [],
          attachments: [],
          can_attach_files: false,
        },
      },
      [`GET /children/${CHILD.id}/notes/`]: { body: { results: [] } },
      [`GET /children/${CHILD.id}/plans/`]: { body: { results: [] } },
      [`GET /children/${CHILD.id}/concerns/`]: { body: { results: [] } },
      [`POST /children/${CHILD.id}/admission/`]: {
        status: 201,
        body: { request_id: 'r1', request_number: 'REQ-1' },
      },
    })
    renderAt(`/children/${CHILD.id}`)
    await userEvent.type(
      await screen.findByLabelText('Why and who referred'),
      'Referred by social services',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Send for approval' }))
    expect(await screen.findByText(/Sent to the Executive Director as REQ-1/)).toBeInTheDocument()
    const post = calls.find((c) => c.method === 'POST')
    expect(post?.body).toMatchObject({ target_status: 'RESIDENTIAL' })
  })
})
