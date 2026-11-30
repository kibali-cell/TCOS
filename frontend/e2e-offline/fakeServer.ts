import type { BrowserContext, Route } from '@playwright/test'

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

export interface Options {
  lockAfterSeconds?: number
}

/** A small stateful stand-in for the TCOS API: just enough to exercise the offline client. */
export class FakeServer {
  loggedIn = false
  enrolled = false
  linked = false
  down = false // the network between the browser and the server is cut
  dropNextPushResponse = false
  wipeOnPush = false
  lockAfterSeconds: number
  requests: Array<{ id: string; title: string; status: string; mutationIds: string[] }> = []
  private seen = new Map<string, { status: string; version: number }>()
  pushCalls = 0

  constructor(options: Options = {}) {
    this.lockAfterSeconds = options.lockAfterSeconds ?? 300
  }

  private me() {
    return {
      user: {
        id: 'u1',
        username: 'alice',
        full_name: 'Alice Mwangi',
        email: 'alice@example.org',
        phone: '',
        status: 'ACTIVE',
        must_change_password: false,
        last_login: '2026-11-19T20:00:00Z',
      },
      session: { idle_expires_at: null, absolute_expires_at: '2030-01-01T00:00:00Z' },
      permissions: { approvals: { VIEW: 'OWN', CREATE: 'OWN' } },
      roles: [],
      two_factor: { enabled: false, required: false },
      device: {
        registered: this.enrolled,
        device_id: this.enrolled ? 'dev-1' : null,
        offline_allowed: this.enrolled && this.linked,
        lock_after_seconds: this.lockAfterSeconds,
      },
    }
  }

  private async handle(route: Route) {
    const request = route.request()
    const path = new URL(request.url()).pathname.replace('/api/v1', '')
    if (this.down) return route.abort('internetdisconnected')
    const body = request.postData() ? JSON.parse(request.postData()!) : {}
    switch (path) {
      case '/csrf/':
        return route.fulfill({
          ...json({ detail: 'ok' }),
          headers: { 'set-cookie': 'csrftoken=test-token; Path=/' },
        })
      case '/health/':
        return route.fulfill(json({ status: 'ok', database: 'ok' }))
      case '/auth/me/':
        return this.loggedIn
          ? route.fulfill(json(this.me()))
          : route.fulfill(json({ error: { code: 'not_authenticated', message: 'x' } }, 401))
      case '/auth/login/':
        this.loggedIn = true
        this.linked = false
        return route.fulfill(json(this.me()))
      case '/auth/logout/':
        this.loggedIn = false
        this.linked = false
        return route.fulfill(json({ detail: 'ok' }))
      case '/approvals/summary/':
        return route.fulfill(json({ pending: 0, unread_notifications: 0 }))
      case '/devices/mine/':
        return route.fulfill(json({ results: this.enrolled ? [this.deviceRow()] : [] }))
      case '/devices/enrol/':
        this.enrolled = true
        return route.fulfill(json({ device: this.deviceRow() }))
      case '/devices/challenge/':
        return route.fulfill(json({ challenge_id: 'c1', nonce: 'n1' }))
      case '/devices/link-session/':
        this.linked = true
        return route.fulfill(json({ detail: 'ok' }))
      case '/devices/check-in/':
        return route.fulfill(json({ wipe: true }))
      case '/sync/pull/':
        if (!this.loggedIn || !this.linked)
          return route.fulfill(json({ error: { code: 'not_authenticated', message: 'x' } }, 401))
        return route.fulfill(
          json({
            snapshot: false,
            cursor: `${this.requests.length}.e`,
            has_more: false,
            records: [],
            tombstones: [],
            purge: [],
            device: { lease_expires_at: null, lock_after_seconds: this.lockAfterSeconds },
          }),
        )
      case '/sync/push/':
        return this.push(route, body)
      case '/dashboard/':
        return route.fulfill(
          json({
            figures: [],
            approvals: null,
            finance: null,
            recent_activity: null,
            notifications: { unread: 0, latest: [] },
            department: null,
          }),
        )
      case '/sync/history/':
        return route.fulfill(json({ results: [] }))
      default:
        return route.fulfill(json({ count: 0, next: null, previous: null, results: [] }))
    }
  }

  private deviceRow() {
    return {
      id: 'dev-1',
      name: 'This browser',
      device_type: 'LAPTOP',
      status: 'ACTIVE',
      registered_at: '2026-11-20T08:00:00Z',
      enrolled_at: '2026-11-20T09:00:00Z',
      last_seen_at: null,
      lease_expires_at: null,
    }
  }

  private push(
    route: Route,
    body: {
      mutations: Array<{
        mutation_id: string
        entity_id: string
        operation: string
        changed_fields: Record<string, string>
      }>
    },
  ) {
    this.pushCalls++
    if (this.wipeOnPush) {
      return route.fulfill(
        json({
          results: [],
          device: { wipe: true, locked: true, can_sync: false, status: 'REVOKED' },
        }),
      )
    }
    const results = body.mutations.map((m) => {
      const known = this.seen.get(m.mutation_id)
      if (known)
        return {
          mutation_id: m.mutation_id,
          status: 'APPLIED',
          version: known.version,
          reason: '',
          conflict_id: null,
        }
      let row = this.requests.find((r) => r.id === m.entity_id)
      if (m.operation === 'CREATE') {
        row = { id: m.entity_id, title: m.changed_fields.title, status: 'DRAFT', mutationIds: [] }
        this.requests.push(row)
      }
      if (row) {
        row.mutationIds.push(m.mutation_id)
        if (m.changed_fields.status === 'SUBMITTED') row.status = 'SUBMITTED'
      }
      this.seen.set(m.mutation_id, { status: 'APPLIED', version: 1 })
      return {
        mutation_id: m.mutation_id,
        status: 'APPLIED',
        version: 1,
        reason: '',
        conflict_id: null,
      }
    })
    const answer = {
      results,
      device: { wipe: false, locked: false, can_sync: true, status: 'ACTIVE' },
    }
    if (this.dropNextPushResponse) {
      this.dropNextPushResponse = false // the server did the work; the answer never arrives
      return route.abort('connectionreset')
    }
    return route.fulfill(json(answer))
  }

  async attach(context: BrowserContext) {
    await context.route('**/api/v1/**', (route) => this.handle(route))
  }
}
