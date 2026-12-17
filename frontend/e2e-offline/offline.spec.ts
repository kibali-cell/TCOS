import { expect, test, type BrowserContext, type Page } from '@playwright/test'

import { FakeServer } from './fakeServer'

const PASSWORD = 'a-long-test-password-1'
const SENTINEL = 'SENTINEL-fuel-for-the-tractor-4471'

async function signIn(page: Page) {
  await page.goto('/login')
  await page.getByLabel('Username').fill('alice')
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: /sign in/i }).click()
  // The sign-in page has its own h1, so wait for something only a signed-in page has.
  await expect(page.locator('#sidebar')).toBeAttached()
}

/** Sign in, register this browser, then sign in again so local encrypted data is set up. */
async function setUpDevice(page: Page) {
  await signIn(page)
  await page.goto('/account')
  await page.getByLabel('Enrolment code from your Administrator').fill('ABCD-EFGH-JKLM')
  await page.getByRole('button', { name: /register this device/i }).click()
  await expect(page.getByText('This device is now registered.')).toBeVisible()
  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await signIn(page)
  await expect(
    page.getByRole('link', { name: /Connection status: (Online|Syncing)/ }),
  ).toBeVisible()
  await page.evaluate(() => navigator.serviceWorker?.ready)
}

async function dump(page: Page): Promise<string> {
  return page.evaluate(async () => {
    let text = JSON.stringify(localStorage) + JSON.stringify(sessionStorage) + document.cookie
    for (const name of await caches.keys()) {
      const cache = await caches.open(name)
      for (const req of await cache.keys()) {
        text += req.url
        text += await (await cache.match(req))!
          .clone()
          .text()
          .catch(() => '')
      }
    }
    for (const info of await indexedDB.databases()) {
      const db = await new Promise<IDBDatabase>((res, rej) => {
        const r = indexedDB.open(info.name!)
        r.onsuccess = () => res(r.result)
        r.onerror = () => rej(r.error)
      })
      for (const store of Array.from(db.objectStoreNames)) {
        const rows = await new Promise<unknown[]>((res) => {
          const r = db.transaction(store).objectStore(store).getAll()
          r.onsuccess = () => res(r.result)
        })
        text += JSON.stringify(rows, (_k, v) =>
          v instanceof ArrayBuffer ? Array.from(new Uint8Array(v)).join(',') : v,
        )
      }
      db.close()
    }
    return text
  })
}

async function goOffline(server: FakeServer, context: BrowserContext) {
  server.down = true
  await context.setOffline(true)
}
async function goOnline(server: FakeServer, context: BrowserContext) {
  server.down = false
  await context.setOffline(false)
}

/** Move within the app without a page load (a real reload while offline locks the app). */
async function goTo(page: Page, path: string) {
  await page.evaluate((to) => {
    window.history.pushState({}, '', to)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }, path)
}

async function newRequest(page: Page, title: string) {
  await goTo(page, '/offline/requests/new')
  await page.getByLabel('Title').fill(title)
  await page.getByLabel(/Amount in TZS/).fill('250000')
  await page.getByRole('button', { name: 'Save and submit' }).click()
  await expect(page.getByRole('heading', { name: 'Requests on this device' })).toBeVisible()
}

test('fill a request offline, close and reopen, reconnect: it syncs, with status and history', async ({
  page,
  context,
}) => {
  const server = new FakeServer()
  await server.attach(context)
  await setUpDevice(page)

  await goOffline(server, context)
  await page.evaluate(() => window.dispatchEvent(new Event('offline')))
  await newRequest(page, SENTINEL)
  await expect(page.getByText('Waiting to sync')).toBeVisible()
  await expect(page.getByRole('link', { name: /Offline · Pending changes \(2\)/ })).toBeVisible()
  expect(server.requests).toHaveLength(0)
  // The longest status label must not make the page scroll sideways, even on a phone.
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    ),
  ).toBeLessThanOrEqual(0)

  // Nothing readable is left in any browser storage.
  const stored = await dump(page)
  expect(stored.length).toBeGreaterThan(500)
  expect(stored).not.toContain(SENTINEL)
  expect(stored).not.toContain(PASSWORD)

  // Close and reopen while still offline: the app shell loads, and asks for the password.
  await page.reload()
  await expect(page.getByRole('heading', { name: 'TCOS is locked' })).toBeVisible()
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: /unlock/i }).click()
  await goTo(page, '/offline/requests')
  await expect(page.getByText(SENTINEL)).toBeVisible()
  await expect(page.getByText('Waiting to sync')).toBeVisible()

  // Reconnect: it is sent once, and the status and history show it.
  await goOnline(server, context)
  await page.evaluate(() => window.dispatchEvent(new Event('online')))
  await expect(page.getByRole('link', { name: /Connection status: Online/ })).toBeVisible({
    timeout: 15_000,
  })
  await expect(page.getByText('Waiting to sync')).toHaveCount(0)
  expect(server.requests).toHaveLength(1)
  expect(server.requests[0]).toMatchObject({ title: SENTINEL, status: 'SUBMITTED' })
  await goTo(page, '/sync/history')
  await expect(page.getByRole('heading', { name: /sync history/i })).toBeVisible()
  await expect(page.getByText(/applied 2|2 sent|Applied: 2/i).first()).toBeVisible()
})

test('a lost response does not duplicate the request', async ({ page, context }) => {
  const server = new FakeServer()
  await server.attach(context)
  await setUpDevice(page)
  server.down = true
  await newRequest(page, 'Lost answer')
  await page.waitForTimeout(1000)
  server.down = false
  server.dropNextPushResponse = true
  await page.evaluate(() => window.dispatchEvent(new Event('online')))
  await expect.poll(() => server.pushCalls, { timeout: 15_000 }).toBeGreaterThan(0)
  // The server did the work but the answer was lost: the client still shows it as waiting.
  await goTo(page, '/account')
  await page.getByRole('button', { name: 'Sync now' }).click()
  await expect(page.getByText('Changes waiting to sync: 0')).toBeVisible({ timeout: 15_000 })
  expect(server.requests).toHaveLength(1)
  expect(server.requests[0].mutationIds).toHaveLength(2)
})

test('the app locks after inactivity and opens again only with the password', async ({
  page,
  context,
}) => {
  const server = new FakeServer({ lockAfterSeconds: 30 })
  await server.attach(context)
  await page.clock.install()
  await setUpDevice(page)
  await page.clock.fastForward(35_000) // no activity for longer than the lock time
  await expect(page.getByRole('heading', { name: 'TCOS is locked' })).toBeVisible({
    timeout: 10_000,
  })
  await page.getByLabel('Password').fill('not-the-password')
  await page.getByRole('button', { name: /unlock/i }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: /unlock/i }).click()
  await expect(page.getByRole('heading', { name: 'TCOS is locked' })).toHaveCount(0)
})

test('a revoked device erases its local data', async ({ page, context }) => {
  const server = new FakeServer()
  await server.attach(context)
  await setUpDevice(page)
  server.down = true
  await newRequest(page, SENTINEL)
  await page.waitForTimeout(1000) // let the failed attempt finish
  server.down = false
  server.wipeOnPush = true
  await page.evaluate(() => window.dispatchEvent(new Event('online')))
  await expect
    .poll(
      () =>
        page.evaluate(async () => {
          const dbs = await indexedDB.databases()
          if (!dbs.some((d) => d.name === 'tcos-offline')) return 'gone'
          const db = await new Promise<IDBDatabase>((res) => {
            const r = indexedDB.open('tcos-offline')
            r.onsuccess = () => res(r.result)
          })
          const n = await new Promise<number>((res) => {
            const r = db.transaction('vault').objectStore('vault').count()
            r.onsuccess = () => res(r.result)
          })
          db.close()
          return n === 0 ? 'gone' : 'present'
        }),
      { timeout: 15_000 },
    )
    .toBe('gone')
  expect(await dump(page)).not.toContain(SENTINEL)
})

test('the service worker never stores API responses', async ({ page, context }) => {
  const server = new FakeServer()
  await server.attach(context)
  await setUpDevice(page)
  const urls = await page.evaluate(async () => {
    const out: string[] = []
    for (const name of await caches.keys())
      for (const req of await (await caches.open(name)).keys()) out.push(req.url)
    return out
  })
  expect(urls.length).toBeGreaterThan(0)
  expect(urls.filter((u) => u.includes('/api/'))).toEqual([])
})
