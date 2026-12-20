import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { AuthProvider } from '../auth/AuthContext'
import { FULL_ACCESS, apiError, meAs, mockApi } from '../../test/mockApi'

const CHILD = {
  id: 'c1111111-1111-4111-8111-111111111111',
  admission_number: 'TCH-2026-0001',
  first_name: 'Test',
  last_name: 'Child',
  date_of_birth: '2016-03-04',
  dob_estimated: false,
  sex: 'F',
  status: 'RESIDENTIAL',
  status_label: 'Residential care',
  admitted_on: '2026-01-01',
  version: 1,
}
const RECORD = {
  child: CHILD,
  profile: {
    blood_group: '',
    allergies: '',
    chronic_conditions: '',
    disabilities: '',
    notes: '',
    version: 0,
  },
  consultations: [],
  immunisations: [],
  measurements: [],
  medications: [],
  attachments: [],
  can_attach_files: false,
}
const MEDICAL = { medical: { VIEW: 'ALL', CREATE: 'ALL', EDIT: 'ALL' } }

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

describe('medical', () => {
  it('lists what is due from the server', async () => {
    mockApi({
      'GET /auth/me/': meAs(MEDICAL),
      'GET /medical/due/': {
        body: {
          results: [
            {
              kind: 'VACCINE_DUE',
              due_on: '2026-12-30',
              detail: 'Measles',
              child_id: CHILD.id,
              admission_number: CHILD.admission_number,
              name: 'Test Child',
            },
          ],
        },
      },
    })
    renderAt('/medical')
    expect(await screen.findByText(/Vaccine dose due: Measles/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Test Child' })).toBeInTheDocument()
  })

  it('sends a new visit to the server', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs(MEDICAL),
      [`GET /medical/children/${CHILD.id}/`]: { body: RECORD },
      [`POST /medical/children/${CHILD.id}/consultations/`]: { status: 201, body: {} },
    })
    renderAt(`/medical/${CHILD.id}`)
    await userEvent.type(await screen.findByLabelText('What brought the child in'), 'Fever')
    await userEvent.click(screen.getByRole('button', { name: 'Save visit' }))
    await vi.waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      complaint: 'Fever',
      kind: 'ILLNESS',
      follow_up_on: null,
    })
  })

  it('shows the server refusal instead of a record for someone without access', async () => {
    mockApi({
      'GET /auth/me/': meAs({ ...FULL_ACCESS }),
      [`GET /medical/children/${CHILD.id}/`]: apiError(404, 'not_found', 'Not found.'),
    })
    renderAt(`/medical/${CHILD.id}`)
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.queryByText('Health summary')).not.toBeInTheDocument()
  })
})
