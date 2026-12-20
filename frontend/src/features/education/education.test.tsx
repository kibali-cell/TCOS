import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from '../../app/App'
import { AuthProvider } from '../auth/AuthContext'
import { apiError, meAs, mockApi } from '../../test/mockApi'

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
const ENROLMENT = {
  id: 'e1111111-1111-4111-8111-111111111111',
  school: 'Uru Primary',
  school_id: 's1',
  class_name: 'Standard 3',
  year: 2026,
  started_on: '2026-01-10',
  status: 'ACTIVE',
  status_label: 'Attending',
  ended_on: null,
  end_reason: '',
}
const RECORD = {
  child: CHILD,
  profile: {
    previous_schooling: '',
    learning_needs: '',
    support_plan: '',
    aspirations: '',
    version: 0,
  },
  enrolments: [ENROLMENT],
  assessments: [],
  attendance: [],
  attachments: [],
  can_attach_files: false,
}
const EDU = { education: { VIEW: 'ALL', CREATE: 'ALL', EDIT: 'ALL' } }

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

describe('education', () => {
  it('lists children who need attention', async () => {
    mockApi({
      'GET /auth/me/': meAs(EDU),
      'GET /education/schools/': { body: { results: [] } },
      'GET /education/attention/': {
        body: {
          results: [
            {
              kind: 'NOT_ENROLLED',
              detail: 'Age 8',
              child_id: CHILD.id,
              admission_number: CHILD.admission_number,
              name: 'Test Child',
            },
          ],
        },
      },
    })
    renderAt('/education')
    expect(await screen.findByText(/Not in school: Age 8/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Test Child' })).toBeInTheDocument()
  })

  it('sends a result to the server as numbers', async () => {
    const { calls } = mockApi({
      'GET /auth/me/': meAs(EDU),
      'GET /education/schools/': { body: { results: [] } },
      [`GET /education/children/${CHILD.id}/`]: { body: RECORD },
      [`POST /education/children/${CHILD.id}/assessments/`]: { status: 201, body: {} },
    })
    renderAt(`/education/${CHILD.id}`)
    await userEvent.type(await screen.findByLabelText('Subject'), 'Maths')
    await userEvent.type(screen.getByLabelText('Score (0 to 100)'), '72.5')
    await userEvent.click(screen.getByRole('button', { name: 'Save result' }))
    await vi.waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      subject: 'Maths',
      score: '72.5',
      term: 1,
      enrolment: ENROLMENT.id,
    })
  })

  it('shows the refusal, not a record, when the server says no', async () => {
    mockApi({
      'GET /auth/me/': meAs(EDU),
      'GET /education/schools/': { body: { results: [] } },
      [`GET /education/children/${CHILD.id}/`]: apiError(404, 'not_found', 'Not found.'),
    })
    renderAt(`/education/${CHILD.id}`)
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.queryByText('Education summary')).not.toBeInTheDocument()
  })
})
