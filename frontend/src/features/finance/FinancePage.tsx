import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../lib/api'
import { formatDate, formatTzs } from '../../lib/format'
import { describeError } from '../approvals/describeError'
import { useCan } from '../auth/usePermissions'
import { Field, PostForm } from '../children/ChildDetailPage'
import { today } from '../children/today'
import {
  ACCOUNT_KINDS,
  type Account,
  type Category,
  type PayableOrder,
  type Pending,
  type Summary,
} from './types'

function AmountField({ id, v, set }: { id: string; v: string; set: (x: string) => void }) {
  return (
    <Field id={id} label="Amount (whole shillings)">
      <input
        id={id}
        inputMode="numeric"
        value={v}
        onChange={(e) => set(e.target.value.replace(/[^0-9]/g, ''))}
        required
      />
    </Field>
  )
}

export function FinancePage() {
  const can = useCan()
  const [accounts, setAccounts] = useState<Account[] | null>(null)
  const [categories, setCategories] = useState<Category[]>([])
  const [pending, setPending] = useState<Pending[]>([])
  const [summary, setSummary] = useState<Summary | null>(null)
  const [orders, setOrders] = useState<PayableOrder[]>([])
  const [projects, setProjects] = useState<{ id: string; number: string; title: string }[]>([])
  const [gifts, setGifts] = useState<{ id: string; number: string; amount_tzs: number }[]>([])
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState<{ id: string; number: string } | null>(null)
  const [mode, setMode] = useState<'EXPENSE' | 'TRANSFER'>('EXPENSE')

  const load = useCallback(() => {
    const fail = (e: unknown) => setError(describeError(e))
    api<{ results: Account[] }>('/finance/accounts/')
      .then((r) => setAccounts(r.results))
      .catch(fail)
    api<{ results: Category[] }>('/finance/categories/')
      .then((r) => setCategories(r.results))
      .catch(fail)
    api<{ results: Pending[] }>('/finance/pending/')
      .then((r) => setPending(r.results))
      .catch(fail)
    api<Summary>('/finance/summary/').then(setSummary).catch(fail)
    api<{ results: { id: string; number: string; amount_tzs: number }[] }>(
      '/donors/contributions/?status=RECORDED',
    )
      .then((r) => setGifts(r.results))
      .catch(() => setGifts([]))
    api<{ results: { id: string; number: string; title: string; status: string }[] }>(
      '/projects/projects/?status=ACTIVE',
    )
      .then((r) => setProjects(r.results))
      .catch(() => setProjects([]))
    api<{ results: PayableOrder[] }>('/finance/purchase-orders/')
      .then((r) => setOrders(r.results))
      .catch(() => setOrders([]))
  }, [])
  useEffect(load, [load])

  const open = (accounts ?? []).filter((a) => a.is_active)
  const incomeCats = categories.filter((c) => c.kind === 'INCOME')
  const expenseCats = categories.filter((c) => c.kind === 'EXPENSE')
  const accountOptions = (
    <>
      <option value="">Choose an account</option>
      {open.map((a) => (
        <option key={a.id} value={a.id}>
          {a.name} ({formatTzs(a.balance_tzs)})
        </option>
      ))}
    </>
  )
  const sentRequest = (r: unknown) => {
    const x = r as { request_id: string; request_number: string }
    setSent({ id: x.request_id, number: x.request_number })
    load()
  }

  return (
    <>
      <h1>Finance</h1>
      <p className="muted">
        Amounts are whole Tanzanian shillings. Money going out, transfers and corrections wait for
        approval in the Approval Centre; nothing is posted until then.
      </p>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {sent && (
        <div className="notice" role="status">
          Sent as {sent.number}. Nothing is posted until it is approved.{' '}
          <Link to={`/approvals/${sent.id}`}>Open the request</Link> to attach the receipt or bank
          statement (income cannot be confirmed without it).
        </div>
      )}

      <section aria-labelledby="acc-h">
        <h2 id="acc-h">Accounts</h2>
        {accounts === null && !error && <p>Loading…</p>}
        {accounts && accounts.length === 0 && (
          <div className="card">
            No accounts yet. Add the Home&apos;s cash box, bank and mobile-money accounts.
          </div>
        )}
        {accounts && accounts.length > 0 && (
          <table className="audit-table">
            <thead>
              <tr>
                <th>Account</th>
                <th>Type</th>
                <th>Balance</th>
              </tr>
            </thead>
            <tbody>
              {accounts.map((a) => (
                <tr key={a.id}>
                  <td data-label="Account">
                    {a.name}
                    {!a.is_active ? ' (closed)' : ''}
                  </td>
                  <td data-label="Type">{a.kind_label}</td>
                  <td data-label="Balance">{formatTzs(a.balance_tzs)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {accounts && accounts.length > 0 && (
          <p className="muted small">
            Opening balances are as entered by the Finance Officer and are not yet reconciled with
            bank statements.
          </p>
        )}
        {can('finance', 'EDIT') && (
          <PostForm
            title="Add an account"
            path="/finance/accounts/"
            button="Add account"
            initial={{ name: '', kind: 'BANK', opening_balance_tzs: '0', opening_date: today() }}
            build={(v) => ({ ...v, opening_balance_tzs: Number(v.opening_balance_tzs || 0) })}
            onDone={load}
          >
            {(v, set) => (
              <>
                <Field id="ac-name" label="Account name">
                  <input
                    id="ac-name"
                    value={v.name}
                    onChange={(e) => set('name', e.target.value)}
                    required
                  />
                </Field>
                <Field id="ac-kind" label="Type">
                  <select id="ac-kind" value={v.kind} onChange={(e) => set('kind', e.target.value)}>
                    {ACCOUNT_KINDS.map(([code, label]) => (
                      <option key={code} value={code}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
                <AmountField
                  id="ac-open"
                  v={v.opening_balance_tzs}
                  set={(x) => set('opening_balance_tzs', x)}
                />
                <Field id="ac-date" label="Balance as at">
                  <input
                    id="ac-date"
                    type="date"
                    max={today()}
                    value={v.opening_date}
                    onChange={(e) => set('opening_date', e.target.value)}
                    required
                  />
                </Field>
              </>
            )}
          </PostForm>
        )}
      </section>

      {summary && (
        <section aria-labelledby="sum-h">
          <h2 id="sum-h">This month</h2>
          <div className="card">
            <p>
              Income {formatTzs(summary.income_tzs)} · Spending {formatTzs(summary.expense_tzs)} ·
              Net {formatTzs(summary.net_tzs)}
            </p>
            <p className="muted small">
              From {formatDate(summary.from)} to {formatDate(summary.to)}. Transfers between your
              own accounts are not counted as income or spending.
            </p>
          </div>
        </section>
      )}

      <section aria-labelledby="pen-h">
        <h2 id="pen-h">Waiting for approval</h2>
        {pending.length === 0 && <div className="card">Nothing is waiting.</div>}
        {pending.map((p) => (
          <div className="card" key={p.request_id}>
            <strong>{p.request_number}</strong> · {p.what} · {formatTzs(p.amount_tzs)}{' '}
            <span className="badge">{p.risk_level} risk</span>
            <p>{p.title}</p>
            <Link to={`/approvals/${p.request_id}`}>Open the request</Link>
          </div>
        ))}
      </section>

      {can('finance', 'CREATE') && (
        <section aria-labelledby="rec-h">
          <h2 id="rec-h">Record money</h2>
          <PostForm
            title="Record income received (needs verification)"
            path="/finance/income/"
            button="Send for verification"
            initial={{
              entry_date: today(),
              account: '',
              category: '',
              amount_tzs: '',
              description: '',
              payee: '',
              reference: '',
              contribution: '',
            }}
            build={(v) => ({
              ...v,
              amount_tzs: Number(v.amount_tzs),
              contribution: v.contribution || null,
            })}
            onDone={sentRequest}
          >
            {(v, set) => (
              <>
                <Field id="in-date" label="Date received">
                  <input
                    id="in-date"
                    type="date"
                    max={today()}
                    value={v.entry_date}
                    onChange={(e) => set('entry_date', e.target.value)}
                    required
                  />
                </Field>
                <Field id="in-account" label="Paid into">
                  <select
                    id="in-account"
                    value={v.account}
                    onChange={(e) => set('account', e.target.value)}
                    required
                  >
                    {accountOptions}
                  </select>
                </Field>
                <Field id="in-cat" label="Category">
                  <select
                    id="in-cat"
                    value={v.category}
                    onChange={(e) => set('category', e.target.value)}
                    required
                  >
                    <option value="">Choose a category</option>
                    {incomeCats.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <AmountField id="in-amount" v={v.amount_tzs} set={(x) => set('amount_tzs', x)} />
                <Field id="in-desc" label="What it was for">
                  <input
                    id="in-desc"
                    value={v.description}
                    onChange={(e) => set('description', e.target.value)}
                    required
                  />
                </Field>
                {gifts.length > 0 && (
                  <Field id="in-gift" label="Donor gift this confirms (optional)">
                    <select
                      id="in-gift"
                      value={v.contribution}
                      onChange={(e) => {
                        set('contribution', e.target.value)
                        const g = gifts.find((x) => x.id === e.target.value)
                        if (g) set('amount_tzs', String(g.amount_tzs))
                      }}
                    >
                      <option value="">Not a recorded donor gift</option>
                      {gifts.map((g) => (
                        <option key={g.id} value={g.id}>
                          {g.number}, {formatTzs(g.amount_tzs)}
                        </option>
                      ))}
                    </select>
                  </Field>
                )}
                <Field id="in-payee" label="Received from (optional)">
                  <input
                    id="in-payee"
                    value={v.payee}
                    onChange={(e) => set('payee', e.target.value)}
                  />
                </Field>
                <Field id="in-ref" label="Receipt number (optional)">
                  <input
                    id="in-ref"
                    value={v.reference}
                    onChange={(e) => set('reference', e.target.value)}
                  />
                </Field>
              </>
            )}
          </PostForm>

          <div className="card">
            <h3>Money going out</h3>
            <div className="button-row">
              <button
                type="button"
                className={`button${mode === 'EXPENSE' ? ' primary' : ''}`}
                onClick={() => setMode('EXPENSE')}
              >
                Pay for something
              </button>
              <button
                type="button"
                className={`button${mode === 'TRANSFER' ? ' primary' : ''}`}
                onClick={() => setMode('TRANSFER')}
              >
                Move money between accounts
              </button>
            </div>
          </div>
          <PostForm
            key={mode}
            title={mode === 'EXPENSE' ? 'Request a payment' : 'Request a transfer'}
            path="/finance/payments/"
            button="Send for approval"
            initial={{
              kind: mode,
              entry_date: today(),
              account: '',
              to_account: '',
              category: '',
              amount_tzs: '',
              description: '',
              payee: '',
              reference: '',
              out_of_budget: '',
              budget_note: '',
              purchase_order: '',
              project: '',
              non_procurement_reason: '',
              non_procurement_note: '',
              exception_type: '',
              exception_reason: '',
            }}
            build={(v) => ({
              ...v,
              out_of_budget: v.out_of_budget === 'yes',
              budget_note: v.out_of_budget === 'yes' ? v.budget_note : '',
              purchase_order: mode === 'EXPENSE' && v.purchase_order ? v.purchase_order : null,
              project: mode === 'EXPENSE' && v.project ? v.project : null,
              non_procurement_reason:
                mode === 'EXPENSE' && !v.purchase_order ? v.non_procurement_reason : '',
              non_procurement_note: !v.purchase_order ? v.non_procurement_note : '',
              exception_type: v.purchase_order ? v.exception_type : '',
              exception_reason: v.purchase_order && v.exception_type ? v.exception_reason : '',
              amount_tzs: Number(v.amount_tzs),
              to_account: mode === 'TRANSFER' ? v.to_account : null,
              category: mode === 'EXPENSE' ? v.category : null,
            })}
            onDone={sentRequest}
          >
            {(v, set) => (
              <>
                <Field id="pay-date" label="Date">
                  <input
                    id="pay-date"
                    type="date"
                    max={today()}
                    value={v.entry_date}
                    onChange={(e) => set('entry_date', e.target.value)}
                    required
                  />
                </Field>
                <Field id="pay-account" label="Pay from">
                  <select
                    id="pay-account"
                    value={v.account}
                    onChange={(e) => set('account', e.target.value)}
                    required
                  >
                    {accountOptions}
                  </select>
                </Field>
                {mode === 'TRANSFER' ? (
                  <Field id="pay-to" label="Move to">
                    <select
                      id="pay-to"
                      value={v.to_account}
                      onChange={(e) => set('to_account', e.target.value)}
                      required
                    >
                      {accountOptions}
                    </select>
                  </Field>
                ) : (
                  <Field id="pay-cat" label="Category">
                    <select
                      id="pay-cat"
                      value={v.category}
                      onChange={(e) => set('category', e.target.value)}
                      required
                    >
                      <option value="">Choose a category</option>
                      {expenseCats.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                  </Field>
                )}
                <AmountField id="pay-amount" v={v.amount_tzs} set={(x) => set('amount_tzs', x)} />
                <Field id="pay-desc" label={mode === 'EXPENSE' ? 'What it is for' : 'Why'}>
                  <input
                    id="pay-desc"
                    value={v.description}
                    onChange={(e) => set('description', e.target.value)}
                    required
                  />
                </Field>
                {mode === 'EXPENSE' && (
                  <>
                    {projects.length > 0 && (
                      <Field id="pay-project" label="Charge to a project (optional)">
                        <select
                          id="pay-project"
                          value={v.project}
                          onChange={(e) => set('project', e.target.value)}
                        >
                          <option value="">Not charged to a project</option>
                          {projects.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.number}, {p.title}
                            </option>
                          ))}
                        </select>
                      </Field>
                    )}
                    <Field id="pay-po" label="Purchase order this pays">
                      <select
                        id="pay-po"
                        value={v.purchase_order}
                        onChange={(e) => set('purchase_order', e.target.value)}
                      >
                        <option value="">Not a purchase order payment</option>
                        {orders.map((o) => (
                          <option key={o.id} value={o.id}>
                            {o.number}, {o.supplier}, {o.status_label}
                            {o.has_discrepancy ? ' (discrepancy reported)' : ''}, TZS{' '}
                            {o.remaining_tzs.toLocaleString('en-US')} left to pay
                          </option>
                        ))}
                      </select>
                    </Field>
                    {v.purchase_order ? (
                      <>
                        <p className="muted">
                          A normal payment needs the goods fully received and confirmed by the
                          Storekeeper, and the supplier&apos;s invoice attached to the request after
                          you send it. An advance, deposit, service or part-delivery payment needs a
                          documented exception approved by the Executive Director.
                        </p>
                        <Field id="pay-exc" label="Type of payment">
                          <select
                            id="pay-exc"
                            value={v.exception_type}
                            onChange={(e) => set('exception_type', e.target.value)}
                          >
                            <option value="">Normal payment (goods received)</option>
                            <option value="ADVANCE">Advance</option>
                            <option value="DEPOSIT">Deposit</option>
                            <option value="SERVICE">Service</option>
                            <option value="PARTIAL_DELIVERY">Part delivery</option>
                            <option value="DISCREPANCY">Goods received with a discrepancy</option>
                          </select>
                        </Field>
                        {v.exception_type && (
                          <Field id="pay-exc-reason" label="Reason for the exception">
                            <input
                              id="pay-exc-reason"
                              value={v.exception_reason}
                              onChange={(e) => set('exception_reason', e.target.value)}
                              required
                            />
                          </Field>
                        )}
                      </>
                    ) : (
                      <>
                        <Field id="pay-why" label="Why this is not a purchase">
                          <select
                            id="pay-why"
                            value={v.non_procurement_reason}
                            onChange={(e) => set('non_procurement_reason', e.target.value)}
                            required
                          >
                            <option value="">Choose a reason</option>
                            <option value="PAYROLL">Payroll</option>
                            <option value="UTILITIES">Utilities</option>
                            <option value="STATUTORY">Statutory payment</option>
                            <option value="REFUND">Refund</option>
                            <option value="OTHER">Other (explain)</option>
                          </select>
                        </Field>
                        {v.non_procurement_reason === 'OTHER' && (
                          <Field id="pay-why-note" label="Explain what it is for">
                            <input
                              id="pay-why-note"
                              value={v.non_procurement_note}
                              onChange={(e) => set('non_procurement_note', e.target.value)}
                              required
                            />
                          </Field>
                        )}
                      </>
                    )}
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={v.out_of_budget === 'yes'}
                        onChange={(e) => set('out_of_budget', e.target.checked ? 'yes' : '')}
                      />{' '}
                      This is outside the approved budget (it will be escalated)
                    </label>
                    {v.out_of_budget === 'yes' && (
                      <Field id="pay-budget-note" label="Why it is outside the budget">
                        <input
                          id="pay-budget-note"
                          value={v.budget_note}
                          onChange={(e) => set('budget_note', e.target.value)}
                          required
                        />
                      </Field>
                    )}
                    <Field id="pay-payee" label="Paid to (optional)">
                      <input
                        id="pay-payee"
                        value={v.payee}
                        onChange={(e) => set('payee', e.target.value)}
                      />
                    </Field>
                    <Field id="pay-ref" label="Invoice or receipt number (optional)">
                      <input
                        id="pay-ref"
                        value={v.reference}
                        onChange={(e) => set('reference', e.target.value)}
                      />
                    </Field>
                  </>
                )}
              </>
            )}
          </PostForm>
        </section>
      )}

      <p>
        <Link to="/finance/ledger">Open the ledger</Link>
      </p>
    </>
  )
}
