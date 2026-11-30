import { beforeEach, describe, expect, it } from 'vitest'

import { open, seal, createWrappedDek, unwrapDek } from './crypto'
import { listVaults, wipeAll } from './db'
import { addMutation, getRecord, listOutbox, putRecord } from './repo'
import {
  createDraft,
  editDraft,
  listMine,
  submitDraft,
  NotEditable,
  REQUEST_TYPE,
} from './requests'
import * as vault from './vault'

const SENTINEL = 'SENTINEL-confidential-text-91827'
const input = { title: SENTINEL, description: 'x', kind: 'PAYROLL', amount_tzs: 5000 }

async function allStoredText(): Promise<string> {
  const names = await new Promise<IDBDatabaseInfo[]>((res) => {
    indexedDB.databases().then(res)
  })
  let text = ''
  for (const info of names) {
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
}

beforeEach(async () => {
  vault.configureVault({ iterations: 1000, maxFailures: 5, now: () => Date.now() })
  await vault.eraseEverything()
  await wipeAll()
})

describe('crypto', () => {
  it('round-trips and rejects a wrong password, wrong record or tampering', async () => {
    const { wrapped, dek } = await createWrappedDek('correct horse', 1000)
    expect(await unwrapDek(wrapped, 'wrong')).toBeNull()
    const again = await unwrapDek(wrapped, 'correct horse')
    const sealed = await seal(dek, 'u1', 'T', 'id1', { a: 1 })
    expect(await open(again!, 'u1', 'T', 'id1', sealed)).toEqual({ a: 1 })
    expect(await open(again!, 'u1', 'T', 'id2', sealed)).toBeNull() // moved to another record
    expect(await open(again!, 'u2', 'T', 'id1', sealed)).toBeNull() // another user
    const bytes = new Uint8Array(sealed.data as ArrayBuffer)
    bytes[0] ^= 1
    expect(await open(again!, 'u1', 'T', 'id1', sealed)).toBeNull()
  })
})

describe('vault', () => {
  it('creates, locks, unlocks, throttles and wipes after too many wrong passwords', async () => {
    expect(await vault.setup('u1', 'dev1', 'pw-long-enough', 300)).toBe('created')
    expect(vault.isUnlocked()).toBe(true)
    vault.lock()
    expect(vault.getSnapshot().status).toBe('locked')
    for (let i = 1; i <= 2; i++) {
      const r = await vault.unlock('u1', 'bad')
      expect(r).toMatchObject({ ok: false, reason: 'wrong', failures: i, waitMs: 0 })
    }
    const third = await vault.unlock('u1', 'bad')
    expect(third).toMatchObject({ reason: 'wrong', failures: 3 })
    expect(await vault.unlock('u1', 'pw-long-enough')).toMatchObject({ reason: 'throttled' })
    // advance the clock past the wait
    const t = Date.now() + 120_000
    vault.configureVault({ now: () => t })
    expect(await vault.unlock('u1', 'pw-long-enough')).toEqual({ ok: true })
    vault.lock()
    let last
    for (let i = 0; i < 5; i++) {
      last = await vault.unlock('u1', 'bad')
      vault.configureVault({ now: () => t + (i + 1) * 3_600_000 })
    }
    expect(last).toMatchObject({ reason: 'wiped' })
    expect(await listVaults()).toHaveLength(0)
  })

  it('erases everything when the offline period has run out', async () => {
    await vault.setup('u1', 'dev1', 'pw-long-enough', 300, Date.now() + 1000)
    vault.lock()
    vault.configureVault({ now: () => Date.now() + 10_000 })
    expect(await vault.unlock('u1', 'pw-long-enough')).toMatchObject({ reason: 'lease_expired' })
    expect(await listVaults()).toHaveLength(0)
  })

  it('replaces data it cannot open and keeps data across a password change', async () => {
    await vault.setup('u1', 'dev1', 'old-password-1', 300)
    await putRecord('T', 'a', 1, { n: 1 })
    expect(await vault.changePassword('u1', 'old-password-1', 'new-password-2')).toBe(true)
    vault.lock()
    expect(await vault.unlock('u1', 'new-password-2')).toEqual({ ok: true })
    expect((await getRecord('T', 'a'))?.data).toEqual({ n: 1 })
    expect(await vault.setup('u1', 'dev1', 'a-third-password', 300)).toBe('replaced')
    expect(await getRecord('T', 'a')).toBeNull()
  })

  it('refuses reads while locked', async () => {
    await vault.setup('u1', 'dev1', 'pw-long-enough', 300)
    vault.lock()
    await expect(getRecord('T', 'a')).rejects.toBeInstanceOf(vault.LockedError)
  })
})

describe('local storage holds no plaintext', () => {
  it('keeps requests and queued changes unreadable in IndexedDB', async () => {
    await vault.setup('u1', 'dev1', 'pw-long-enough', 300)
    await createDraft(input, true)
    await addMutation({
      entityType: 'approvals.Notification',
      entityId: 'n1',
      operation: 'UPDATE',
      baseVersion: 1,
      changedFields: { note: SENTINEL },
    })
    const raw = await allStoredText()
    expect(raw.length).toBeGreaterThan(100)
    expect(raw).not.toContain(SENTINEL)
    expect(raw).not.toContain('PAYROLL')
    expect(JSON.stringify(localStorage)).not.toContain(SENTINEL)
    expect(JSON.stringify(sessionStorage)).not.toContain(SENTINEL)
  })
})

describe('offline requests', () => {
  beforeEach(async () => {
    await vault.setup('u1', 'dev1', 'pw-long-enough', 300)
  })

  it('queues a create plus submit, and shows it as waiting', async () => {
    const id = await createDraft(input, true)
    const outbox = await listOutbox()
    expect(outbox.map((m) => m.operation)).toEqual(['CREATE', 'UPDATE'])
    expect(new Set(outbox.map((m) => m.mutationId)).size).toBe(2)
    const [mine] = await listMine()
    expect(mine.id).toBe(id)
    expect(mine.pending).toBe(true)
    expect(mine.request.submit_queued).toBe(true)
  })

  it('folds edits to an unsent draft into its create', async () => {
    const id = await createDraft(input, false)
    await editDraft(id, { ...input, title: 'Changed' }, false)
    const outbox = await listOutbox()
    expect(outbox).toHaveLength(1)
    expect(outbox[0].changedFields.title).toBe('Changed')
    await submitDraft(id)
    expect((await listOutbox()).length).toBe(2)
  })

  it('refuses to edit a request that is submitted or not mine', async () => {
    const id = await createDraft(input, true)
    await expect(editDraft(id, input, false)).rejects.toBeInstanceOf(NotEditable)
    await putRecord(REQUEST_TYPE, 'other', 3, {
      id: 'other',
      requester_id: 'someone-else',
      status: 'DRAFT',
      title: 't',
    })
    await expect(editDraft('other', input, false)).rejects.toBeInstanceOf(NotEditable)
  })
})
