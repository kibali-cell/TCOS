import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'

interface StockItem {
  id: string
  code: string
  name: string
  unit: string
  category: string
  reorder_level: number
  stock: number
  low: boolean
}
interface Movement {
  id: string
  number: string
  item: { code: string; name: string; unit: string }
  kind_label: string
  quantity: number
  department: string | null
  reference: string
  reason: string
  recorded_by: string
  approved_by: string | null
  created_at: string
}
interface Dept {
  id: string
  name: string
}

export function StoresPage() {
  const can = useCan()
  const [items, setItems] = useState<StockItem[] | null>(null)
  const [moves, setMoves] = useState<Movement[]>([])
  const [departments, setDepartments] = useState<Dept[]>([])
  const [q, setQ] = useState('')
  const [lowOnly, setLowOnly] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState<{ id: string; number: string } | null>(null)

  const load = useCallback(() => {
    const fail = (e: unknown) => setError(describeError(e))
    const query = new URLSearchParams()
    if (q.trim()) query.set('q', q.trim())
    if (lowOnly) query.set('low', '1')
    api<{ results: StockItem[] }>(`/stores/items/?${query.toString()}`)
      .then((r) => setItems(r.results))
      .catch(fail)
    api<{ results: Movement[] }>('/stores/movements/')
      .then((r) => setMoves(r.results))
      .catch(fail)
    api<{ results: Dept[] }>('/stores/departments/')
      .then((r) => setDepartments(r.results))
      .catch(fail)
  }, [q, lowOnly])
  useEffect(load, [load])

  const itemOptions = (items ?? []).map((i) => (
    <option key={i.id} value={i.id}>
      {i.code} {i.name} ({i.stock} {i.unit})
    </option>
  ))

  return (
    <>
      <h1>Stores and Inventory</h1>
      <p className="muted">
        Stock is the total of every receipt, issue and approved adjustment. Nothing is edited in
        place, and stock cannot go below zero.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {sent && (
        <p role="status" className="card">
          Adjustment sent to the Executive Director as {sent.number}. Stock does not change until it
          is approved. <Link to={`/approvals/${sent.id}`}>Open the request</Link>
        </p>
      )}

      <section className="card" aria-label="Stock levels">
        <h2>Stock</h2>
        <div className="filters">
          <label htmlFor="st-q">Search</label>
          <input id="st-q" value={q} onChange={(e) => setQ(e.target.value)} />
          <label>
            <input
              type="checkbox"
              checked={lowOnly}
              onChange={(e) => setLowOnly(e.target.checked)}
            />{' '}
            Low stock only
          </label>
        </div>
        {items === null ? (
          <p className="muted">Loading…</p>
        ) : items.length === 0 ? (
          <p className="muted">No items yet. Add the first one below.</p>
        ) : (
          <ul className="plain-list">
            {items.map((i) => (
              <li key={i.id}>
                {i.code} · {i.name}: <strong>{i.stock}</strong> {i.unit}{' '}
                {i.low && <span className="badge warn">Low: reorder at {i.reorder_level}</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      {can('stores', 'CREATE') && (
        <>
          <PostForm
            title="Add a stock item"
            path="/stores/items/"
            button="Add item"
            onDone={load}
            initial={{ name: '', unit: '', category: '', reorder_level: '0' }}
            build={(v) => ({ ...v, reorder_level: Number(v.reorder_level || 0) })}
          >
            {(v, set) => (
              <>
                <Field id="i-name" label="Name">
                  <input
                    id="i-name"
                    value={v.name}
                    onChange={(e) => set('name', e.target.value)}
                    required
                  />
                </Field>
                <Field id="i-unit" label="Unit (kg, litre, piece…)">
                  <input
                    id="i-unit"
                    value={v.unit}
                    onChange={(e) => set('unit', e.target.value)}
                    required
                  />
                </Field>
                <Field id="i-cat" label="Category">
                  <input
                    id="i-cat"
                    value={v.category}
                    onChange={(e) => set('category', e.target.value)}
                  />
                </Field>
                <Field id="i-reorder" label="Reorder when stock falls to">
                  <input
                    id="i-reorder"
                    inputMode="numeric"
                    value={v.reorder_level}
                    onChange={(e) => set('reorder_level', e.target.value.replace(/\D/g, ''))}
                  />
                </Field>
              </>
            )}
          </PostForm>

          <PostForm
            title="Issue stock to a department"
            path="/stores/issue/"
            button="Issue"
            onDone={load}
            initial={{ item: '', quantity: '', department: '', reason: '' }}
            build={(v) => ({ ...v, quantity: Number(v.quantity) })}
          >
            {(v, set) => (
              <>
                <Field id="is-item" label="Item">
                  <select
                    id="is-item"
                    value={v.item}
                    onChange={(e) => set('item', e.target.value)}
                    required
                  >
                    <option value="">Choose an item</option>
                    {itemOptions}
                  </select>
                </Field>
                <Field id="is-qty" label="Quantity">
                  <input
                    id="is-qty"
                    inputMode="numeric"
                    value={v.quantity}
                    onChange={(e) => set('quantity', e.target.value.replace(/\D/g, ''))}
                    required
                  />
                </Field>
                <Field id="is-dept" label="To department">
                  <select
                    id="is-dept"
                    value={v.department}
                    onChange={(e) => set('department', e.target.value)}
                    required
                  >
                    <option value="">Choose a department</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field id="is-reason" label="What it is for">
                  <input
                    id="is-reason"
                    value={v.reason}
                    onChange={(e) => set('reason', e.target.value)}
                    required
                  />
                </Field>
              </>
            )}
          </PostForm>

          <PostForm
            title="Request a stock adjustment (count correction or write-off)"
            path="/stores/adjustments/"
            button="Send for approval"
            onDone={(r) => {
              const x = r as { request_id: string; request_number: string }
              setSent({ id: x.request_id, number: x.request_number })
              load()
            }}
            initial={{ item: '', quantity: '', reason: '' }}
            build={(v) => ({ ...v, quantity: Number(v.quantity) })}
          >
            {(v, set) => (
              <>
                <Field id="ad-item" label="Item">
                  <select
                    id="ad-item"
                    value={v.item}
                    onChange={(e) => set('item', e.target.value)}
                    required
                  >
                    <option value="">Choose an item</option>
                    {itemOptions}
                  </select>
                </Field>
                <Field id="ad-qty" label="Change in stock (minus to remove)">
                  <input
                    id="ad-qty"
                    inputMode="numeric"
                    value={v.quantity}
                    onChange={(e) => set('quantity', e.target.value.replace(/[^0-9-]/g, ''))}
                    required
                  />
                </Field>
                <Field id="ad-reason" label="Why (count, damage, expiry, loss)">
                  <input
                    id="ad-reason"
                    value={v.reason}
                    onChange={(e) => set('reason', e.target.value)}
                    required
                  />
                </Field>
              </>
            )}
          </PostForm>
        </>
      )}

      <section className="card" aria-label="Stock movements">
        <h2>Recent movements</h2>
        {moves.length === 0 ? (
          <p className="muted">No stock has moved yet.</p>
        ) : (
          <ul className="plain-list">
            {moves.slice(0, 30).map((m) => (
              <li key={m.id}>
                {formatDateTime(m.created_at)} · {m.number} · {m.kind_label}: {m.item.name}{' '}
                <strong>
                  {m.quantity > 0 ? '+' : ''}
                  {m.quantity}
                </strong>{' '}
                {m.item.unit}
                {m.department && <> to {m.department}</>}
                {m.reference && <> ({m.reference})</>} · by {m.recorded_by}
                {m.approved_by && <>, approved by {m.approved_by}</>}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}
