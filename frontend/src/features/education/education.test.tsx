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
      'GET /education/grade-scales/': { body: { results: [] } },
      'GET /education/assessment-types/': { body: { results: [] } },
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
      'GET /education/assessment-types/': {
        body: { results: [{ id: 't1', name: 'Examination' }] },
      },
      [`GET /education/children/${CHILD.id}/`]: { body: RECORD },
      [`POST /education/children/${CHILD.id}/assessments/`]: { status: 201, body: {} },
    })
    renderAt(`/education/${CHILD.id}`)
    await userEvent.type(await screen.findByLabelText('Subject'), 'Maths')
    await userEvent.type(screen.getByLabelText('Score'), '72.5')
    await userEvent.click(screen.getByRole('button', { name: 'Save result' }))
    await vi.waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      subject: 'Maths',
      score: '72.5',
      max_score: '100',
      assessment_type: 't1',
      term: 1,
      enrolment: ENROLMENT.id,
    })
  })

  it('shows the refusal, not a record, when the server says no', async () => {
    mockApi({
      'GET /auth/me/': meAs(EDU),
      'GET /education/schools/': { body: { results: [] } },
      'GET /education/assessment-types/': { body: { results: [] } },
      [`GET /education/children/${CHILD.id}/`]: apiError(404, 'not_found', 'Not found.'),
    })
    renderAt(`/education/${CHILD.id}`)
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.queryByText('Education summary')).not.toBeInTheDocument()
  })

  it('shows the active grading scale and keeps earlier versions visible', async () => {
    mockApi({
      'GET /auth/me/': meAs({ education: { VIEW: 'ALL' } }),
      'GET /education/schools/': { body: { results: [] } },
      'GET /education/attention/': { body: { results: [] } },
      'GET /education/assessment-types/': { body: { results: [{ id: 't1', name: 'Test' }] } },
      'GET /education/grade-scales/': {
        body: {
          results: [
            {
              id: 'g2',
              name: 'Home scale',
              version_number: 2,
              is_active: true,
              state: 'ACTIVE',
              state_label: 'In use',
              reason: 'Changed',
              created_at: '2026-12-01T00:00:00Z',
              bands: [
                { grade: 'Pass', min_percent: '50.0', meaning: '' },
                { grade: 'Fail', min_percent: '0.0', meaning: '' },
              ],
            },
            {
              id: 'g1',
              name: 'Home scale',
              version_number: 1,
              is_active: false,
              state: 'SUPERSEDED',
              state_label: 'Replaced',
              reason: '',
              created_at: '2026-01-01T00:00:00Z',
              bands: [{ grade: 'A', min_percent: '0.0', meaning: '' }],
            },
          ],
        },
      },
    })
    renderAt('/education')
    expect(await screen.findByText(/version 2/)).toBeInTheDocument()
    expect(screen.getByText('Earlier scales (1)')).toBeInTheDocument()
    // A read-only viewer gets no button to change the scale.
    expect(screen.queryByRole('button', { name: /grading scale/ })).not.toBeInTheDocument()
  })

  it('shows a proposed scale as waiting for approval and offers no second proposal', async () => {
    mockApi({
      'GET /auth/me/': meAs({ education: { VIEW: 'ALL', EDIT: 'ALL' } }),
      'GET /education/schools/': { body: { results: [] } },
      'GET /education/attention/': { body: { results: [] } },
      'GET /education/assessment-types/': { body: { results: [] } },
      'GET /education/grade-scales/': {
        body: {
          results: [
            {
              id: 'g3',
              name: 'New scale',
              version_number: 3,
              is_active: false,
              state: 'PROPOSED',
              state_label: 'Waiting for approval',
              reason: 'x',
              created_at: '2026-12-01T00:00:00Z',
              bands: [{ grade: 'A', min_percent: '0.0', meaning: '' }],
            },
          ],
        },
      },
    })
    renderAt('/education')
    expect(await screen.findByText(/Waiting for approval:/)).toBeInTheDocument()
    expect(screen.getByText(/No grading scale is set/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /grading scale/ })).not.toBeInTheDocument()
  })
})
