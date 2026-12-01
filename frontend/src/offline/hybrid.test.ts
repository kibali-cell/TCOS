import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '../lib/api'
import { addMigrationForTest, closeDb, listVaults, wipeAll } from './db'
import { getRecord, listOutbox, putRecord } from './repo'
import { createDraft } from './requests'
import { getStatus, openConflicts, resetStatus, resolveConflict, syncNow } from './sync'
import * as vault from './vault'

const apiMock = vi.fn()
vi.mock('../lib/api', async (orig) => ({
  ...(await orig<typeof import('../lib/api')>()),
  api: (...args: unknown[]) => apiMock(...args),
}))
vi.mock('../lib/deviceLink', () => ({ acknowledgeWipe: () => Promise.resolve() }))
vi.mock('../lib/deviceKey', () => ({ clearDeviceKey: () => Promise.resolve() }))

const REQUEST = 'approvals.ApprovalRequest'
const device = { lease_expires_at: null, lock_after_seconds: 300 }
const page = (extra: object = {}) => ({
  snapshot: false,
  cursor: '5.2',
  has_more: false,
  records: [],
  tombstones: [],
  purge: [],
  device,
  ...extra,
})
const draft = { title: 'Fuel', description: '', kind: 'PAYROLL', amount_tzs: 100 }

beforeEach(async () => {
  apiMock.mockReset()
  vi.restoreAllMocks()
  vault.configureVault({ iterations: 1000, now: () => Date.now() })
  await vault.eraseEverything()
  await wipeAll()
  resetStatus()
  Object.defineProperty(navigator, 'onLine', { value: true, configurable: true })
  await vault.setup('u1', 'dev1', 'pw-long-enough', 300)
})

describe('upgrade of an older local database', () => {
  it('keeps queued changes and records when a later release changes the schema', async () => {
    const id = await createDraft(draft, true)
    await putRecord('x.Other', 'o1', 3, { n: 1 })
    const before = (await listOutbox()).map((m) => m.mutationId)
    expect(before).toHaveLength(2)
    await closeDb()

    // A later release: version 2 adds a store. Version 1's rows must come through untouched.
    const undo = addMigrationForTest((db) => {
      db.createObjectStore('extra', { keyPath: 'id' })
    })
    try {
      expect((await listOutbox()).map((m) => m.mutationId)).toEqual(before)
      expect((await getRecord('x.Other', 'o1'))?.data).toEqual({ n: 1 })
      expect((await getRecord(REQUEST, id))?.pending).toBe(true)
      expect(await listVaults()).toHaveLength(1)
      const names = await new Promise<string[]>((res) => {
        const r = indexedDB.open('tcos-offline')
        r.onsuccess = () => {
          const out = Array.from(r.result.objectStoreNames)
          r.result.close()
          res(out)
        }
      })
      expect(names).toContain('extra')
      expect(names).toEqual(expect.arrayContaining(['vault', 'records', 'outbox', 'kv']))
    } finally {
      await closeDb()
      await new Promise((res) => {
        const r = indexedDB.deleteDatabase('tcos-offline')
        r.onsuccess = r.onerror = r.onblocked = () => res(null)
      })
      undo()
    }
  })
})

describe('storage full', () => {
  it('says so plainly when saving fails, loses nothing already saved, and shows on the status', async () => {
    await createDraft(draft, false)
    const full = new DOMException('quota', 'QuotaExceededError')
    const put = vi.spyOn(IDBObjectStore.prototype, 'put').mockImplementation(() => {
      throw full
    })
    await expect(createDraft({ ...draft, title: 'Another' }, false)).rejects.toMatchObject({
      name: 'StorageFullError',
      message: expect.stringMatching(/not enough space/),
    })
    put.mockRestore()
    expect(await listOutbox()).toHaveLength(1) // what was saved before is still there
    // During a sync, running out of space is reported, not hidden.
    apiMock.mockImplementation(async (path: string) =>
      path === '/sync/pull/'
        ? page({
            records: [{ entity_type: REQUEST, entity_id: 'r9', version: 1, data: { title: 'T' } }],
          })
        : { results: [], device: { wipe: false, locked: false, can_sync: true } },
    )
    vi.spyOn(IDBObjectStore.prototype, 'put').mockImplementation(() => {
      throw full
    })
    await syncNow('a')
    expect(getStatus().storageFull).toBe(true)
  })
})

describe('permission reduced while offline', () => {
  it('removes what the server no longer lets this person see, and keeps their own pending work', async () => {
    await putRecord(REQUEST, 'seen', 2, { title: 'Was visible' }, false)
    const mine = await createDraft(draft, false)
    apiMock.mockImplementation(async (path: string) =>
      path === '/sync/pull/'
        ? page({ purge: [{ entity_type: REQUEST, entity_id: 'seen' }] })
        : { results: [], device: { wipe: false, locked: false, can_sync: true } },
    )
    const run = await syncNow('a')
    expect(run?.removed).toBeGreaterThanOrEqual(1)
    expect(await getRecord(REQUEST, 'seen')).toBeNull()
    expect(await getRecord(REQUEST, mine)).not.toBeNull()
  })

  it('a push for something no longer permitted is kept as an issue, not applied or lost', async () => {
    await createDraft(draft, false)
    apiMock.mockImplementation(
      async (path: string, opts?: { body?: { mutations: Array<{ mutation_id: string }> } }) =>
        path === '/sync/pull/'
          ? page()
          : {
              results: opts!.body!.mutations.map((m) => ({
                mutation_id: m.mutation_id,
                status: 'REJECTED',
                version: null,
                reason: 'You no longer have permission to do this.',
                conflict_id: null,
              })),
              device: { wipe: false, locked: false, can_sync: true },
            },
    )
    await syncNow('a')
    const [m] = await listOutbox()
    expect(m).toMatchObject({ state: 'REJECTED' })
    expect(m.reason).toMatch(/permission/)
    expect(getStatus().issues).toBe(1)
  })
})

describe('after the server was restored from a backup', () => {
  it('a snapshot replaces synchronised copies (records that no longer exist) but keeps pending work', async () => {
    await putRecord(REQUEST, 'ghost', 4, { title: 'Created after the backup' }, false)
    const mine = await createDraft(draft, false)
    apiMock.mockImplementation(async (path: string) =>
      path === '/sync/pull/'
        ? page({
            snapshot: true,
            records: [
              { entity_type: REQUEST, entity_id: 'real', version: 1, data: { title: 'Kept' } },
            ],
          })
        : { results: [], device: { wipe: false, locked: false, can_sync: true } },
    )
    await syncNow('a')
    expect(await getRecord(REQUEST, 'ghost')).toBeNull()
    expect((await getRecord(REQUEST, 'real'))?.data).toEqual({ title: 'Kept' })
    expect(await getRecord(REQUEST, mine)).not.toBeNull()
  })
})

describe('conflicts', () => {
  it("lists the server version and resolves by the person's choice; nothing is overwritten silently", async () => {
    await createDraft(draft, false)
    apiMock.mockImplementation(
      async (path: string, opts?: { body?: { mutations: Array<{ mutation_id: string }> } }) => {
        if (path === '/sync/pull/') return page()
        if (path === '/sync/push/')
          return {
            results: opts!.body!.mutations.map((m) => ({
              mutation_id: m.mutation_id,
              status: 'CONFLICT',
              version: null,
              reason: 'Changed by someone else.',
              conflict_id: 'c1',
            })),
            device: { wipe: false, locked: false, can_sync: true },
          }
        if (path === '/sync/conflicts/')
          return { results: [{ id: 'c1', server_snapshot: { title: 'Theirs' } }] }
        if (path === '/sync/conflicts/c1/resolve/') return { resolved: true, result: null }
        throw new ApiError(404, 'nf', 'x')
      },
    )
    await syncNow('a')
    const [m] = await listOutbox()
    expect(m.state).toBe('CONFLICT')
    const [view] = await openConflicts()
    expect(view.server_snapshot.title).toBe('Theirs')
    const result = await resolveConflict(m, 'KEEP_SERVER')
    expect(result.resolved).toBe(true)
    expect(await listOutbox()).toHaveLength(0)
    const resolveCall = apiMock.mock.calls.find((c) => String(c[0]).includes('/resolve/'))
    expect(resolveCall?.[1].body).toMatchObject({ resolution: 'KEEP_SERVER' })
  })
})
