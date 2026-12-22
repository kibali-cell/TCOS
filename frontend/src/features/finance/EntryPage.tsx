import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { FileAttachments } from '../../components/FileAttachments'
import { api } from '../../lib/api'
import { formatDate, formatTzs } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import type { Entry } from './types'

export function EntryPage() {
  const { id } = useParams()
  const can = useCan()
  const [entry, setEntry] = useState<Entry | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState<{ id: string; number: string } | null>(null)
  const load = useCallback(() => {
    api<Entry>(`/finance/entries/${id}/`)
      .then((e) => {
        setEntry(e)
        setError(null)
      })
      .catch((e) => setError(describeError(e)))
  }, [id])
  useEffect(load, [load])

  if (error)
    return (
      <>
        <p>
          <Link to="/finance/ledger">← Ledger</Link>
        </p>
        <p role="alert" className="form-error">
          {error}
        </p>
      </>
    )
  if (!entry) return <p>Loading…</p>

  return (
    <>
      <p>
        <Link to="/finance/ledger">← Ledger</Link>
      </p>
      <h1>{entry.number}</h1>
      <div className="card">
        <p>
          <strong>{entry.kind_label}</strong> · {formatTzs(entry.amount_tzs)} ·{' '}
          {formatDate(entry.entry_date)}
        </p>
        <p>{entry.description}</p>
        <p className="muted small">
          {entry.account}
          {entry.to_account ? ` → ${entry.to_account}` : ''}
          {entry.category ? ` · ${entry.category}` : ''}
          {entry.payee ? ` · ${entry.payee}` : ''}
          {entry.reference ? ` · ref ${entry.reference}` : ''}
        </p>
        <p className="muted small">
          Recorded by {entry.recorded_by ?? 'unknown'}
          {entry.approved_by ? `, approved by ${entry.approved_by}` : ''}
          {entry.request_id && (
            <>
              {' '}
              · <Link to={`/approvals/${entry.request_id}`}>approval record</Link>
            </>
          )}
        </p>
        {entry.reverses && <p>This entry reverses {entry.reverses}.</p>}
        {entry.is_reversed && <p>This entry has been reversed.</p>}
      </div>

      {can('finance', 'CREATE') && !entry.reverses && !entry.is_reversed && (
        <>
          {sent && (
            <div className="notice" role="status">
              Sent for approval as {sent.number}.{' '}
              <Link to={`/approvals/${sent.id}`}>Open the request</Link>
            </div>
          )}
          <PostForm
            title="Request a reversal"
            path={`/finance/entries/${entry.id}/reverse/`}
            button="Send for approval"
            initial={{ reason: '' }}
            build={(v) => v}
            onDone={(r) => {
              const x = r as { request_id: string; request_number: string }
              setSent({ id: x.request_id, number: x.request_number })
            }}
          >
            {(v, set) => (
              <Field id="rev-reason" label="Why this entry must be undone">
                <input
                  id="rev-reason"
                  value={v.reason}
                  onChange={(e) => set('reason', e.target.value)}
                  required
                />
              </Field>
            )}
          </PostForm>
        </>
      )}

      <section aria-labelledby="rc-h">
        <h2 id="rc-h">Receipts and invoices</h2>
        <FileAttachments
          parentType="ledger_entry"
          parentId={entry.id}
          files={entry.attachments ?? []}
          canAttach={Boolean(entry.can_attach_files)}
          onChange={load}
        />
      </section>
    </>
  )
}
