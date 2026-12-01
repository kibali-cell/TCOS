/**
 * Approval requests on a device: create, edit a draft, submit. Decisions (approve, reject,
 * review, cancel) are never available here: they are online only (rule 14).
 *
 * Changes are queued in the outbox. Unsent changes to the same request are combined, so the
 * server sees at most one CREATE and one UPDATE per request and the version numbers line up.
 */

import { newId } from './crypto'
import {
  addMutation,
  getRecord,
  listOutbox,
  listRecords,
  putRecord,
  removeMutation,
  updateMutation,
  type LocalRecord,
  type QueuedMutation,
} from './repo'
import * as vault from './vault'

export const REQUEST_TYPE = 'approvals.ApprovalRequest'

export interface DraftInput {
  title: string
  description: string
  amount_tzs: number | null
  kind: string
}

export interface LocalRequest {
  id: string
  title: string
  description: string
  amount_tzs: number | null
  kind: string
  status: string
  request_number: string | null
  requester_id: string
  created_offline: boolean
  submit_queued?: boolean
}

export class NotEditable extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'NotEditable'
  }
}

function toData(id: string, input: DraftInput, extra: Partial<LocalRequest> = {}): LocalRequest {
  return {
    id,
    title: input.title,
    description: input.description,
    amount_tzs: input.amount_tzs,
    kind: input.kind,
    status: 'DRAFT',
    request_number: null,
    requester_id: vault.userId(),
    created_offline: true,
    ...extra,
  }
}

const content = (input: DraftInput) => ({
  title: input.title,
  description: input.description,
  amount_tzs: input.amount_tzs,
  kind: input.kind,
})

export async function createDraft(input: DraftInput, submit: boolean): Promise<string> {
  const id = newId()
  const created = await addMutation({
    entityType: REQUEST_TYPE,
    entityId: id,
    operation: 'CREATE',
    baseVersion: null,
    changedFields: { ...content(input), local_reference: `L-${id.slice(0, 8)}` },
  })
  try {
    await putRecord(REQUEST_TYPE, id, 1, toData(id, input, { submit_queued: submit }), true)
  } catch (error) {
    // Never leave a queued change with no local copy (e.g. storage full).
    await removeMutation(created.seq).catch(() => undefined)
    throw error
  }
  if (submit) {
    await addMutation({
      entityType: REQUEST_TYPE,
      entityId: id,
      operation: 'UPDATE',
      baseVersion: 1,
      changedFields: { status: 'SUBMITTED' },
    })
  }
  return id
}

async function mutable(id: string): Promise<LocalRecord> {
  const record = await getRecord(REQUEST_TYPE, id)
  if (!record) throw new NotEditable('That request is not on this device.')
  const data = record.data as unknown as LocalRequest
  if (data.requester_id !== vault.userId()) {
    throw new NotEditable('Only the person who raised a request can change it.')
  }
  if (data.status !== 'DRAFT' || data.submit_queued) {
    throw new NotEditable('Only a draft that has not been submitted can be edited.')
  }
  return record
}

function mergeInto(m: QueuedMutation, fields: Record<string, unknown>): QueuedMutation {
  return { ...m, changedFields: { ...m.changedFields, ...fields } }
}

async function queueUpdate(record: LocalRecord, fields: Record<string, unknown>): Promise<void> {
  const outbox = (await listOutbox()).filter(
    (m) => m.entityId === record.id && m.state === 'PENDING',
  )
  const create = outbox.find((m) => m.operation === 'CREATE')
  const update = outbox.find((m) => m.operation === 'UPDATE')
  const isSubmit = fields.status === 'SUBMITTED'
  if (create && !isSubmit) {
    await updateMutation(mergeInto(create, fields)) // still unsent: just part of the create
  } else if (update) {
    await updateMutation(mergeInto(update, fields))
  } else {
    await addMutation({
      entityType: REQUEST_TYPE,
      entityId: record.id,
      operation: 'UPDATE',
      baseVersion: record.version,
      changedFields: fields,
    })
  }
}

export async function editDraft(id: string, input: DraftInput, submit: boolean): Promise<void> {
  const record = await mutable(id)
  const base =
    record.base ?? (record.pending ? null : { version: record.version, data: record.data })
  await queueUpdate(record, content(input))
  if (submit) await queueUpdate(record, { status: 'SUBMITTED' })
  const data = toData(id, input, {
    created_offline: (record.data as unknown as LocalRequest).created_offline,
    request_number: (record.data as unknown as LocalRequest).request_number,
    submit_queued: submit,
  })
  await putRecord(REQUEST_TYPE, id, record.version, data, true, base)
}

export async function submitDraft(id: string): Promise<void> {
  const record = await mutable(id)
  const base =
    record.base ?? (record.pending ? null : { version: record.version, data: record.data })
  await queueUpdate(record, { status: 'SUBMITTED' })
  const data = { ...(record.data as unknown as LocalRequest), submit_queued: true }
  await putRecord(REQUEST_TYPE, id, record.version, data, true, base)
}

export async function listMine(): Promise<Array<LocalRecord & { request: LocalRequest }>> {
  const records = await listRecords(REQUEST_TYPE)
  return records
    .map((r) => ({ ...r, request: r.data as unknown as LocalRequest }))
    .sort((a, b) => a.request.title.localeCompare(b.request.title))
}
