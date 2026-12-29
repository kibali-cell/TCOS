import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate, formatTzs } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { FileUpload } from '../../components/FileUpload'
import { Field, PostForm } from '../children/ChildDetailPage'
import { today } from '../children/today'

interface Supplier {
  id: string
  name: string
  phone: string
  is_active: boolean
}
interface ReqLine {
  id: string
  description: string
  quantity: number
  unit: string
  estimated_unit_cost_tzs: number
}
interface Requisition {
  id: string
  number: string
  department: { id: string; name: string }
  requested_by: string
  justification: string
  estimated_total_tzs: number
  status: string
  status_label: string
  request_id: string | null
  approved_ceiling_tzs: number | null
  quotation_exception: boolean
  quotations: Quotation[]
  lines: ReqLine[]
}
interface Quotation {
  id: string
  supplier: { id: string; name: string }
  kind: string
  kind_label: string
  amount_tzs: number
  quoted_on: string
  note: string
}
interface Policy {
  provisional: boolean
  one_quotation_up_to_tzs: number
  two_quotations_up_to_tzs: number
  price_tolerance_percent: number
  aggregate_days: number
}
interface OrderLine {
  id: string
  description: string
  quantity: number
  unit: string
  unit_cost_tzs: number
  quantity_received: number
  stocked: boolean
}
interface Order {
  id: string
  number: string
  supplier: { name: string }
  total_tzs: number
  status: string
  status_label: string
  expected_date: string | null
  selection_note: string
  has_discrepancy: boolean
  lines: OrderLine[]
  receipts: { id: string; number: string; delivery_note: string; discrepancy_note: string }[]
}
interface StockItem {
  id: string
  code: string
  name: string
  unit: string
}

function OrderForm({
  req,
  suppliers,
  onDone,
}: {
  req: Requisition
  suppliers: Supplier[]
  onDone: () => void
}) {
  const [supplier, setSupplier] = useState('')
  const [prices, setPrices] = useState<Record<string, string>>(
    Object.fromEntries(req.lines.map((l) => [l.id, String(l.estimated_unit_cost_tzs)])),
  )
  const [selectionNote, setSelectionNote] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      await api('/procurement/orders/', {
        method: 'POST',
        body: {
          requisition: req.id,
          supplier,
          selection_note: selectionNote,
          prices: req.lines.map((l) => ({ line: l.id, unit_cost_tzs: Number(prices[l.id] || 0) })),
        },
      })
      onDone()
    } catch (e) {
      setError(describeError(e))
    }
  }
  return (
    <form onSubmit={(e) => void submit(e)} aria-label={`Place order for ${req.number}`}>
      <Field id={`o-sup-${req.id}`} label="Supplier">
        <select
          id={`o-sup-${req.id}`}
          value={supplier}
          onChange={(e) => setSupplier(e.target.value)}
          required
        >
          <option value="">Choose a supplier</option>
          {suppliers
            .filter((s) => s.is_active)
            .map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
        </select>
      </Field>
      {req.lines.map((l) => (
        <Field
          key={l.id}
          id={`o-p-${l.id}`}
          label={`Agreed unit price: ${l.description} (${l.quantity} ${l.unit})`}
        >
          <input
            id={`o-p-${l.id}`}
            inputMode="numeric"
            value={prices[l.id]}
            onChange={(e) => setPrices({ ...prices, [l.id]: e.target.value.replace(/\D/g, '') })}
            required
          />
        </Field>
      ))}
      <Field id={`o-note-${req.id}`} label="Why this supplier (needed if not the lowest quotation)">
        <input
          id={`o-note-${req.id}`}
          value={selectionNote}
          onChange={(e) => setSelectionNote(e.target.value)}
        />
      </Field>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <button type="submit" className="button primary">
        Place order
      </button>
    </form>
  )
}

function ReceiveForm({ order, onDone }: { order: Order; onDone: () => void }) {
  const [qty, setQty] = useState<Record<string, string>>({})
  const [note, setNote] = useState('')
  const [discrepancy, setDiscrepancy] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      await api('/procurement/receipts/', {
        method: 'POST',
        body: {
          order: order.id,
          delivery_note: note,
          discrepancy_note: discrepancy,
          lines: order.lines.map((l) => ({ order_line: l.id, quantity: Number(qty[l.id] || 0) })),
        },
      })
      setQty({})
      setDiscrepancy('')
      onDone()
    } catch (e) {
      setError(describeError(e))
    }
  }
  return (
    <form onSubmit={(e) => void submit(e)} aria-label={`Receive goods for ${order.number}`}>
      <Field id={`r-note-${order.id}`} label="Delivery note number">
        <input id={`r-note-${order.id}`} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <Field
        id={`r-disc-${order.id}`}
        label="Discrepancy (short, damaged or wrong goods; leave empty if none)"
      >
        <input
          id={`r-disc-${order.id}`}
          value={discrepancy}
          onChange={(e) => setDiscrepancy(e.target.value)}
        />
      </Field>
      {order.lines.map((l) => (
        <Field
          key={l.id}
          id={`r-q-${l.id}`}
          label={`${l.description}: received now (${l.quantity - l.quantity_received} still expected)`}
        >
          <input
            id={`r-q-${l.id}`}
            inputMode="numeric"
            value={qty[l.id] ?? ''}
            onChange={(e) => setQty({ ...qty, [l.id]: e.target.value.replace(/\D/g, '') })}
          />
        </Field>
      ))}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <button type="submit" className="button primary">
        Record goods received
      </button>
    </form>
  )
}

function RequestForm({
  req,
  kind,
  onDone,
}: {
  req: Requisition
  kind: 'variance' | 'exception'
  onDone: (requestId: string) => void
}) {
  const [total, setTotal] = useState('')
  const [basis, setBasis] = useState('EMERGENCY')
  const [why, setWhy] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      const body =
        kind === 'variance'
          ? { requisition: req.id, requested_total_tzs: Number(total), justification: why }
          : { requisition: req.id, kind: basis, justification: why }
      const r = await api<{ request_id: string }>(`/procurement/orders/${kind}/`, {
        method: 'POST',
        body,
      })
      setWhy('')
      onDone(r.request_id)
    } catch (e) {
      setError(describeError(e))
    }
  }
  const label =
    kind === 'variance'
      ? 'Ask for approval of a higher total'
      : 'Ask for an exception to quotations'
  return (
    <form onSubmit={(e) => void submit(e)} aria-label={`${label} for ${req.number}`}>
      <h4>{label}</h4>
      {kind === 'variance' ? (
        <Field id={`v-total-${req.id}`} label="Highest total you need (TZS)">
          <input
            id={`v-total-${req.id}`}
            inputMode="numeric"
            value={total}
            onChange={(e) => setTotal(e.target.value.replace(/\D/g, ''))}
            required
          />
        </Field>
      ) : (
        <Field id={`x-kind-${req.id}`} label="Reason type">
          <select id={`x-kind-${req.id}`} value={basis} onChange={(e) => setBasis(e.target.value)}>
            <option value="EMERGENCY">Emergency</option>
            <option value="SOLE_SOURCE">Only one supplier can provide it</option>
          </select>
        </Field>
      )}
      <Field id={`x-why-${req.id}`} label="Documented justification">
        <input
          id={`x-why-${req.id}`}
          value={why}
          onChange={(e) => setWhy(e.target.value)}
          required
        />
      </Field>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <button type="submit" className="button">
        Send for approval
      </button>
    </form>
  )
}

function QuotationPanel({
  req,
  suppliers,
  onChange,
}: {
  req: Requisition
  suppliers: Supplier[]
  onChange: () => void
}) {
  return (
    <div>
      <h4>Quotations</h4>
      {req.quotation_exception && (
        <p className="badge">Exception approved: normal quotations are not required</p>
      )}
      {req.quotations.length === 0 ? (
        <p className="muted small">None recorded yet.</p>
      ) : (
        <ul className="plain-list">
          {req.quotations.map((q) => (
            <li key={q.id}>
              {q.supplier.name}: {formatTzs(q.amount_tzs)} ({q.kind_label},{' '}
              {formatDate(q.quoted_on)}){q.note && <> · {q.note}</>}
              {q.kind === 'WRITTEN' && (
                <FileUpload
                  parentType="procurement_quotation"
                  parentId={q.id}
                  onUploaded={onChange}
                  hint="Attach the written quotation."
                />
              )}
            </li>
          ))}
        </ul>
      )}
      <PostForm
        title="Record a quotation"
        path="/procurement/quotations/"
        button="Record quotation"
        onDone={onChange}
        initial={{
          supplier: '',
          kind: 'WRITTEN',
          amount_tzs: '',
          quoted_on: today(),
          note: '',
        }}
        build={(v) => ({ ...v, requisition: req.id, amount_tzs: Number(v.amount_tzs) })}
      >
        {(v, set) => (
          <>
            <Field id={`qt-sup-${req.id}`} label="Supplier">
              <select
                id={`qt-sup-${req.id}`}
                value={v.supplier}
                onChange={(e) => set('supplier', e.target.value)}
                required
              >
                <option value="">Choose a supplier</option>
                {suppliers
                  .filter((s) => s.is_active)
                  .map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
              </select>
            </Field>
            <Field id={`qt-kind-${req.id}`} label="Type">
              <select
                id={`qt-kind-${req.id}`}
                value={v.kind}
                onChange={(e) => set('kind', e.target.value)}
              >
                <option value="WRITTEN">Written quotation</option>
                <option value="MARKET_CHECK">Documented market-price check</option>
              </select>
            </Field>
            <Field id={`qt-amt-${req.id}`} label="Total quoted (TZS)">
              <input
                id={`qt-amt-${req.id}`}
                inputMode="numeric"
                value={v.amount_tzs}
                onChange={(e) => set('amount_tzs', e.target.value.replace(/\D/g, ''))}
                required
              />
            </Field>
            <Field id={`qt-date-${req.id}`} label="Date quoted">
              <input
                id={`qt-date-${req.id}`}
                type="date"
                max={today()}
                value={v.quoted_on}
                onChange={(e) => set('quoted_on', e.target.value)}
                required
              />
            </Field>
            <Field id={`qt-note-${req.id}`} label="Note (where and when, for a market check)">
              <input
                id={`qt-note-${req.id}`}
                value={v.note}
                onChange={(e) => set('note', e.target.value)}
              />
            </Field>
          </>
        )}
      </PostForm>
    </div>
  )
}

export function ProcurementPage() {
  const can = useCan()
  const [suppliers, setSuppliers] = useState<Supplier[]>([])
  const [reqs, setReqs] = useState<Requisition[] | null>(null)
  const [orders, setOrders] = useState<Order[]>([])
  const [departments, setDepartments] = useState<{ id: string; name: string }[]>([])
  const [items, setItems] = useState<StockItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState<{ id: string; number: string } | null>(null)
  const [policy, setPolicy] = useState<Policy | null>(null)
  const [asked, setAsked] = useState<string | null>(null)

  const load = useCallback(() => {
    const fail = (e: unknown) => setError(describeError(e))
    api<Policy>('/procurement/policy/').then(setPolicy).catch(fail)
    api<{ results: Supplier[] }>('/procurement/suppliers/')
      .then((r) => setSuppliers(r.results))
      .catch(fail)
    api<{ results: Requisition[] }>('/procurement/requisitions/')
      .then((r) => setReqs(r.results))
      .catch(fail)
    api<{ results: Order[] }>('/procurement/orders/')
      .then((r) => setOrders(r.results))
      .catch(fail)
    api<{ results: { id: string; name: string }[] }>('/procurement/departments/')
      .then((r) => setDepartments(r.results))
      .catch(fail)
    if (can('stores', 'VIEW'))
      api<{ results: StockItem[] }>('/stores/items/')
        .then((r) => setItems(r.results))
        .catch(fail)
  }, [can])
  useEffect(load, [load])

  return (
    <>
      <h1>Procurement</h1>
      <p className="muted">
        A requisition is approved by the head of the department. Whoever raised it cannot place the
        order, and whoever placed the order cannot receive the goods. Payment is requested
        separately in Finance and must name the purchase order.
      </p>
      {policy && (
        <p className="muted small">
          Quotations needed{policy.provisional ? ' (provisional until the Home confirms them)' : ''}
          : one up to {formatTzs(policy.one_quotation_up_to_tzs)}, two written up to{' '}
          {formatTzs(policy.two_quotations_up_to_tzs)}, three written above that. An order may cost
          up to {policy.price_tolerance_percent}% more than the approved estimate. Orders to the
          same supplier for the same department in {policy.aggregate_days} days are added together.
        </p>
      )}
      {asked && (
        <p role="status" className="card">
          Sent for approval. <Link to={`/approvals/${asked}`}>Open the request</Link>
        </p>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {sent && (
        <p role="status" className="card">
          Requisition sent for approval as {sent.number}.{' '}
          <Link to={`/approvals/${sent.id}`}>Open the request</Link>
        </p>
      )}

      <section className="card" aria-label="Requisitions">
        <h2>Requisitions</h2>
        {reqs === null ? (
          <p className="muted">Loading…</p>
        ) : reqs.length === 0 ? (
          <p className="muted">No requisitions yet.</p>
        ) : (
          reqs.map((r) => (
            <div key={r.id} className="card">
              <strong>{r.number}</strong> · {r.department.name} · {formatTzs(r.estimated_total_tzs)}{' '}
              <span className="badge">{r.status_label}</span>
              <br />
              <span className="muted small">
                {r.justification} · raised by {r.requested_by}
              </span>
              <ul className="plain-list">
                {r.lines.map((l) => (
                  <li key={l.id}>
                    {l.quantity} {l.unit} {l.description} at {formatTzs(l.estimated_unit_cost_tzs)}
                  </li>
                ))}
              </ul>
              {r.request_id && <Link to={`/approvals/${r.request_id}`}>Approval request</Link>}
              {r.approved_ceiling_tzs && (
                <p className="muted small">
                  Higher total approved: up to {formatTzs(r.approved_ceiling_tzs)}
                </p>
              )}
              {r.status === 'APPROVED' && can('procurement', 'CREATE') && (
                <>
                  <QuotationPanel req={r} suppliers={suppliers} onChange={load} />
                  <OrderForm req={r} suppliers={suppliers} onDone={load} />
                  <RequestForm
                    req={r}
                    kind="variance"
                    onDone={(id) => {
                      setAsked(id)
                      load()
                    }}
                  />
                  <RequestForm
                    req={r}
                    kind="exception"
                    onDone={(id) => {
                      setAsked(id)
                      load()
                    }}
                  />
                </>
              )}
            </div>
          ))
        )}
      </section>

      <section className="card" aria-label="Purchase orders">
        <h2>Purchase orders</h2>
        {orders.length === 0 ? (
          <p className="muted">No orders yet.</p>
        ) : (
          orders.map((o) => (
            <div key={o.id} className="card">
              <strong>{o.number}</strong> · {o.supplier.name} · {formatTzs(o.total_tzs)}{' '}
              <span className="badge">{o.status_label}</span>
              {o.expected_date && <> · expected {formatDate(o.expected_date)}</>}
              {o.has_discrepancy && <span className="badge warn">Discrepancy reported</span>}
              {o.selection_note && (
                <p className="muted small">Why this supplier: {o.selection_note}</p>
              )}
              <ul className="plain-list">
                {o.lines.map((l) => (
                  <li key={l.id}>
                    {l.description}: {l.quantity_received} of {l.quantity} {l.unit} received
                    {l.stocked && ' (adds to stock)'}
                  </li>
                ))}
              </ul>
              {o.receipts.length > 0 && (
                <p className="muted small">
                  Receipts:{' '}
                  {o.receipts
                    .map((g) => g.number + (g.discrepancy_note ? ` (${g.discrepancy_note})` : ''))
                    .join(', ')}
                </p>
              )}
              {['ISSUED', 'PARTLY_RECEIVED'].includes(o.status) && can('stores', 'CREATE') && (
                <ReceiveForm order={o} onDone={load} />
              )}
            </div>
          ))
        )}
      </section>

      {(can('procurement', 'CREATE') || can('stores', 'CREATE')) && (
        <PostForm
          title="Raise a purchase requisition"
          path="/procurement/requisitions/"
          button="Send for approval"
          onDone={(r) => {
            const x = r as { request_id: string; number: string }
            setSent({ id: x.request_id, number: x.number })
            load()
          }}
          initial={{
            department: '',
            justification: '',
            item: '',
            description: '',
            unit: '',
            quantity: '',
            cost: '',
          }}
          build={(v) => ({
            department: v.department,
            justification: v.justification,
            lines: [
              {
                item: v.item || null,
                description: v.description,
                unit: v.unit,
                quantity: Number(v.quantity),
                estimated_unit_cost_tzs: Number(v.cost),
              },
            ],
          })}
        >
          {(v, set) => (
            <>
              <Field id="q-dept" label="Department that needs it">
                <select
                  id="q-dept"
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
              <Field id="q-why" label="Why it is needed">
                <input
                  id="q-why"
                  value={v.justification}
                  onChange={(e) => set('justification', e.target.value)}
                  required
                />
              </Field>
              {items.length > 0 && (
                <Field id="q-item" label="Stock item (or describe a new item below)">
                  <select id="q-item" value={v.item} onChange={(e) => set('item', e.target.value)}>
                    <option value="">Not a stock item</option>
                    {items.map((i) => (
                      <option key={i.id} value={i.id}>
                        {i.code} {i.name}
                      </option>
                    ))}
                  </select>
                </Field>
              )}
              {!v.item && (
                <>
                  <Field id="q-desc" label="Description">
                    <input
                      id="q-desc"
                      value={v.description}
                      onChange={(e) => set('description', e.target.value)}
                      required
                    />
                  </Field>
                  <Field id="q-unit" label="Unit">
                    <input
                      id="q-unit"
                      value={v.unit}
                      onChange={(e) => set('unit', e.target.value)}
                      required
                    />
                  </Field>
                </>
              )}
              <Field id="q-qty" label="Quantity">
                <input
                  id="q-qty"
                  inputMode="numeric"
                  value={v.quantity}
                  onChange={(e) => set('quantity', e.target.value.replace(/\D/g, ''))}
                  required
                />
              </Field>
              <Field id="q-cost" label="Estimated cost per unit (TZS)">
                <input
                  id="q-cost"
                  inputMode="numeric"
                  value={v.cost}
                  onChange={(e) => set('cost', e.target.value.replace(/\D/g, ''))}
                  required
                />
              </Field>
            </>
          )}
        </PostForm>
      )}

      <section className="card" aria-label="Suppliers">
        <h2>Suppliers</h2>
        {suppliers.length === 0 ? (
          <p className="muted">No suppliers yet.</p>
        ) : (
          <ul className="plain-list">
            {suppliers.map((s) => (
              <li key={s.id}>
                {s.name} {s.phone && <>· {s.phone}</>}{' '}
                {!s.is_active && <span className="badge warn">Not in use</span>}
              </li>
            ))}
          </ul>
        )}
      </section>
      {can('procurement', 'CREATE') && (
        <PostForm
          title="Add a supplier"
          path="/procurement/suppliers/"
          button="Add supplier"
          onDone={load}
          initial={{ name: '', contact_person: '', phone: '', email: '', tin: '' }}
          build={(v) => v}
        >
          {(v, set) => (
            <>
              <Field id="s-name" label="Name">
                <input
                  id="s-name"
                  value={v.name}
                  onChange={(e) => set('name', e.target.value)}
                  required
                />
              </Field>
              <Field id="s-contact" label="Contact person">
                <input
                  id="s-contact"
                  value={v.contact_person}
                  onChange={(e) => set('contact_person', e.target.value)}
                />
              </Field>
              <Field id="s-phone" label="Phone">
                <input
                  id="s-phone"
                  value={v.phone}
                  onChange={(e) => set('phone', e.target.value)}
                />
              </Field>
              <Field id="s-email" label="Email">
                <input
                  id="s-email"
                  value={v.email}
                  onChange={(e) => set('email', e.target.value)}
                />
              </Field>
              <Field id="s-tin" label="Tax identification number (TIN)">
                <input id="s-tin" value={v.tin} onChange={(e) => set('tin', e.target.value)} />
              </Field>
            </>
          )}
        </PostForm>
      )}
    </>
  )
}
