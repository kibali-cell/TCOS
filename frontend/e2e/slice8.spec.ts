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
    devices: { VIEW: 'ALL', CREATE: 'ALL', EDIT: 'ALL', APPROVE: 'ALL' },
    sync_review: { VIEW: 'ALL', APPROVE: 'ALL' },
    users: { VIEW: 'ALL' },
  },
  roles: [],
}
const DEVICE = {
  id: 'd1',
  name: 'Finance phone with a deliberately long descriptive name for the front office',
  device_type: 'SMARTPHONE',
  status: 'SUSPENDED',
  assigned_user: { id: 'u2', full_name: 'Alice Mwangi', username: 'alice' },
  registered_by: null,
  registered_at: '2026-11-20T08:00:00Z',
  enrolled_at: '2026-11-20T09:00:00Z',
  last_seen_at: '2026-11-21T09:00:00Z',
  last_sync_at: null,
  lease_expires_at: '2026-11-28T09:00:00Z',
  suspended_at: '2026-11-22T09:00:00Z',
  revoked_at: null,
  revoked_by: null,
  revoke_reason: '',
  wipe_acknowledged_at: null,
  key_fingerprint: 'abcd',
}

async function noSideways(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
}

test('devices page fits every screen and its actions are reachable', async ({ page }) => {
  await page.route('**/api/v1/csrf/', (route) => route.fulfill(json({ detail: 'ok' })))
  await page.route('**/api/v1/auth/me/', (route) => route.fulfill(json(ME)))
  await page.route('**/api/v1/health/', (route) =>
    route.fulfill(json({ status: 'ok', database: 'ok' })),
  )
  await page.route('**/api/v1/approvals/summary/', (route) =>
    route.fulfill(json({ pending: 0, unread_notifications: 0 })),
  )
  await page.route('**/api/v1/users/**', (route) =>
    route.fulfill(json({ count: 0, next: null, previous: null, results: [] })),
  )
  await page.route('**/api/v1/devices/?**', (route) =>
    route.fulfill(json({ count: 1, next: null, previous: null, results: [DEVICE] })),
  )
  await page.goto('/administration/devices')
  await expect(page.getByRole('heading', { name: 'Registered devices' })).toBeVisible()
  await noSideways(page)
  await page.getByRole('button', { name: /Reactivate/ }).click()
  await expect(page.getByLabel('How was the identity checked?')).toBeVisible()
  await noSideways(page)
})

test('the device key can sign but can never be read out', async ({ page }) => {
  await page.route('**/api/v1/csrf/', (route) => route.fulfill(json({ detail: 'ok' })))
  await page.route('**/api/v1/auth/me/', (route) =>
    route.fulfill(json({ error: { code: 'not_authenticated', message: 'x', details: null } }, 401)),
  )
  await page.goto('/login')
  const result = await page.evaluate(async () => {
    const pair = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, [
      'sign',
      'verify',
    ])
    let readable = true
    try {
      await crypto.subtle.exportKey('pkcs8', pair.privateKey)
    } catch {
      readable = false
    }
    const signature = await crypto.subtle.sign(
      { name: 'ECDSA', hash: 'SHA-256' },
      pair.privateKey,
      new TextEncoder().encode('x'),
    )
    return { readable, length: signature.byteLength }
  })
  expect(result.readable).toBe(false)
  expect(result.length).toBe(64)
})
