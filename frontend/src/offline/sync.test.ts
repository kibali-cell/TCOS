import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '../lib/api'
import { wipeAll, listVaults } from './db'
import { getRecord, listOutbox } from './repo'
import { createDraft, listMine } from './requests'
import { getStatus, localHistory, resetStatus, syncNow } from './sync'
import * as vault from './vault'

const apiMock = vi.fn()
vi.mock('../lib/api', async (orig) => ({
  ...(await orig<typeof import('../lib/api')>()),
  api: (...args: unknown[]) => apiMock(...args),
}))
const ack = vi.fn().mockResolvedValue(undefined)
vi.mock('../lib/deviceLink', () => ({ acknowledgeWipe: () => ack() }))
vi.mock('../lib/deviceKey', () => ({ clearDeviceKey: () => Promise.resolve() }))

const device = { lease_expires_at: null, lock_after_seconds: 300 }
const emptyPull = {
  snapshot: false,
  cursor: '1.e',
  has_more: false,
  records: [],
  tombstones: [],
  purge: [],
  device,
}
const okDevice = { wipe: false, locked: false, can_sync: true, status: 'ACTIVE' }

type Call = { path: string; body?: { mutations?: Array<{ mutation_id: string }> } }
function server(handler: (c: Call) => unknown) {
  apiMock.mockImplementation(async (path: string, opts?: { body?: Call['body'] }) =>
    handler({ path, body: opts?.body }),
  )
}
const pushes = () => apiMock.mock.calls.filter((c) => c[0] === '/sync/push/')

beforeEach(async () => {
  apiMock.mockReset()
  ack.mockClear()
  vault.configureVault({ iterations: 1000, now: () => Date.now() })
  await vault.eraseEverything()
  await wipeAll()
  resetStatus()
  Object.defineProperty(navigator, 'onLine', { value: true, configurable: true })
  await vault.setup('u1', 'dev1', 'pw-long-enough', 300)
})

const draft = { title: 'Fuel', description: '', kind: 'PAYROLL', amount_tzs: 100 }

describe('sync engine', () => {
  it('sends queued changes once the connection is back, then shows the server copy', async () => {
    const id = await createDraft(draft, true)
    Object.defineProperty(navigator, 'onLine', { value: false, configurable: true })
    expect(await syncNow('manual')).toBeNull() // offline: nothing is sent, nothing is lost
    expect(pushes()).toHaveLength(0)
    expect(await listOutbox()).toHaveLength(2)

    Object.defineProperty(navigator, 'onLine', { value: true, configurable: true })
    server((c) => {
      if (c.path === '/sync/pull/') return emptyPull
      return {
        results: c.body!.mutations!.map((m, i) => ({
          mutation_id: m.mutation_id,
          status: 'APPLIED',
          version: i + 1,
          reason: '',
          conflict_id: null,
        })),
        device: okDevice,
      }
    })
    const run = await syncNow('reconnected')
    expect(run).toMatchObject({ applied: 2, error: null })
    expect(await listOutbox()).toHaveLength(0)
    expect((await listMine())[0].id).toBe(id)
    expect(getStatus().pending).toBe(0)
    expect((await localHistory())[0].applied).toBe(2)
  })

  it('resends the same mutation ids after a lost response (no duplicates)', async () => {
    await createDraft(draft, false)
    const seen: string[] = []
    let first = true
    server((c) => {
      if (c.path === '/sync/pull/') return emptyPull
      c.body!.mutations!.forEach((m) => seen.push(m.mutation_id))
      if (first) {
        first = false
        throw new ApiError(0, 'network_error', 'down')
      }
      return {
        results: c.body!.mutations!.map((m) => ({
          mutation_id: m.mutation_id,
          status: 'APPLIED',
          version: 1,
          reason: '',
          conflict_id: null,
        })),
        device: okDevice,
      }
    })
    const failed = await syncNow('a')
    expect(failed?.error).toMatch(/Could not reach/)
    expect(await listOutbox()).toHaveLength(1) // kept
    await syncNow('b', { force: true })
    expect(seen).toHaveLength(2)
    expect(seen[0]).toBe(seen[1])
    expect(await listOutbox()).toHaveLength(0)
  })

  it('keeps a refused change as an issue and does not resend it', async () => {
    await createDraft(draft, false)
    server((c) =>
      c.path === '/sync/pull/'
        ? emptyPull
        : {
            results: c.body!.mutations!.map((m) => ({
              mutation_id: m.mutation_id,
              status: 'CONFLICT',
              version: null,
              reason: 'Changed by someone else.',
              conflict_id: 'c1',
            })),
            device: okDevice,
          },
    )
    await syncNow('a')
    await syncNow('b', { force: true })
    expect(pushes()).toHaveLength(1)
    const [m] = await listOutbox()
    expect(m).toMatchObject({ state: 'CONFLICT', conflictId: 'c1' })
    expect(getStatus().issues).toBe(1)
  })

  it('does not overwrite an unsent local edit with the server copy', async () => {
    const id = await createDraft(draft, false)
    server((c) => {
      if (c.path === '/sync/pull/')
        return {
          ...emptyPull,
          records: [
            {
              entity_type: 'approvals.ApprovalRequest',
              entity_id: id,
              version: 9,
              data: { title: 'SERVER' },
            },
          ],
        }
      throw new ApiError(0, 'network_error', 'down')
    })
    await syncNow('a')
    expect((await getRecord('approvals.ApprovalRequest', id))?.data.title).toBe('Fuel')
  })

  it('erases everything and tells the server when the device is revoked', async () => {
    await createDraft(draft, false)
    server((c) =>
      c.path === '/sync/pull/'
        ? emptyPull
        : { results: [], device: { wipe: true, locked: true, can_sync: false, status: 'REVOKED' } },
    )
    await syncNow('a')
    expect(await listVaults()).toHaveLength(0)
    expect(ack).toHaveBeenCalled()
    expect(getStatus().wiped).toBe(true)
    expect(vault.getSnapshot().status).toBe('none')
  })

  it('asks for sign-in on 401 and for an update on 426, keeping local data', async () => {
    await createDraft(draft, false)
    server(() => {
      throw new ApiError(401, 'not_authenticated', 'no')
    })
    await syncNow('a')
    expect(getStatus().signInNeeded).toBe(true)
    server(() => {
      throw new ApiError(426, 'protocol', 'old')
    })
    await syncNow('b', { force: true })
    expect(getStatus().updateNeeded).toBe(true)
    expect(await listOutbox()).toHaveLength(1)
  })

  it('does nothing while locked', async () => {
    vault.lock()
    expect(await syncNow('a')).toBeNull()
    expect(apiMock).not.toHaveBeenCalled()
  })
})
