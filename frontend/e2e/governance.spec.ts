import { expect, test, type Page } from '@playwright/test'

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ME = {
  user: {
    id: 'u1',
    username: 'admin',
    full_name: 'Site Administrator',
    email: 'admin@example.org',
    phone: '',
    status: 'ACTIVE',
    must_change_password: false,
    last_login: '2026-11-19T20:00:00Z',
  },
  session: { idle_expires_at: null, absolute_expires_at: '2026-11-20T15:00:00Z' },
  permissions: {
    administration: { VIEW: 'ALL', EDIT: 'ALL' },
    approvals: { VIEW: 'ALL', APPROVE: 'ALL' },
    users: { VIEW: 'ALL' },
  },
  roles: [],
}

async function noSideways(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
}

async function common(page: Page) {
  await page.route('**/api/v1/csrf/', (route) => route.fulfill(json({ detail: 'ok' })))
  await page.route('**/api/v1/auth/me/', (route) => route.fulfill(json(ME)))
  await page.route('**/api/v1/health/', (route) =>
    route.fulfill(json({ status: 'ok', database: 'ok' })),
  )
  await page.route('**/api/v1/approvals/summary/', (route) =>
    route.fulfill(json({ pending: 0, unread_notifications: 0 })),
  )
}

test('reference figures and Board representative screens fit every screen', async ({ page }) => {
  await common(page)
  await page.route('**/api/v1/dashboard/reference-figures/', (route) =>
    route.fulfill(
      json({
        results: [
          {
            key: 'children_total',
            label: 'Children',
            value: 85,
            is_verified: false,
            verified_at: null,
            verifications: [
              {
                capacity: 'EXECUTIVE_DIRECTOR',
                capacity_label: 'Executive Director',
                by: 'A person with a long full name for the layout',
                at: '2026-11-27T08:00:00Z',
                evidence: 'Admission register and the monthly attendance sheets of the home',
                value: 85,
              },
            ],
            waiting_for: ['Independent reviewer'],
            can_verify_as: ['INDEPENDENT_REVIEWER'],
          },
        ],
      }),
    ),
  )
  await page.route('**/api/v1/approvals/board-representative/', (route) =>
    route.fulfill(json({ results: [] })),
  )
  await page.route('**/api/v1/organisation/people/?**', (route) =>
    route.fulfill(json({ count: 0, next: null, previous: null, results: [] })),
  )
  await page.goto('/administration/reference-figures')
  await expect(page.getByRole('heading', { name: 'Reference figures' })).toBeVisible()
  await page.getByRole('button', { name: /Verify Children/ }).click()
  await expect(page.getByLabel('Your password')).toBeVisible()
  await noSideways(page)
  await page.goto('/approvals/board-representative')
  await expect(page.getByRole('heading', { name: 'Board representative' })).toBeVisible()
  await noSideways(page)
})

test('the directory fits every screen', async ({ page }) => {
  await common(page)
  await page.route('**/api/v1/organisation/people/?**', (route) =>
    route.fulfill(
      json({
        count: 1,
        next: null,
        previous: null,
        results: [
          {
            id: 'p1',
            full_name: 'Alice Mwangi with a deliberately long name',
            position: 'Senior Accountant and Deputy Head of the Finance Unit',
            department: 'Finance',
          },
        ],
      }),
    ),
  )
  await page.goto('/directory')
  await expect(page.getByRole('heading', { name: 'Directory' })).toBeVisible()
  await expect(page.getByText('Senior Accountant')).toBeVisible()
  await noSideways(page)
})
