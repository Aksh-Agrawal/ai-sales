import { useState } from 'react'
import { ArrowDownToLine, PackageCheck } from 'lucide-react'
import { api, dateTime, messageFrom, money, type Order, type OrderSummary } from './api'
import { Badge, Card, Confirm, Empty, ErrorNote, Field, Loading, Modal, PageTitle, Rail, useResource } from './ui'

type Notify = (message: string) => void
export const orderSteps = ['Confirmed', 'Packed', 'Dispatched', 'Delivered']
const next: Record<string, { status: string; label: string; done: string }> = {
  Confirmed: { status: 'Packed', label: 'Mark as packed', done: 'Order packed' },
  Packed: { status: 'Dispatched', label: 'Dispatch order', done: 'Order dispatched' },
  Dispatched: { status: 'Delivered', label: 'Mark as delivered', done: 'Order delivered' },
}
const paymentTone = (status: string) => ({ Paid: 'good', 'Part paid': 'warn', Unpaid: 'warn', 'Refund due': 'bad' } as const)[status] ?? 'neutral'
const statusTone = (status: string) => ({ Delivered: 'good', Cancelled: 'neutral' } as const)[status] ?? 'accent'

function PaymentForm({ order, saved, close }: { order: Order; saved: (order: Order) => void; close: () => void }) {
  const refund = order.status === 'Cancelled'
  const most = refund ? order.paid_paise : order.balance_paise
  const [request] = useState(() => crypto.randomUUID())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <Modal title={refund ? 'Record refund' : 'Record payment'} onClose={close}><form onSubmit={async event => {
    event.preventDefault(); setBusy(true); setError('')
    const form = new FormData(event.currentTarget)
    try {
      saved(await api<Order>(`/orders/${order.id}/payments`, 'POST', {
        amount_paise: Math.round(Number(form.get('amount')) * 100), kind: refund ? 'refund' : 'payment',
        method: form.get('method'), reference: form.get('reference'), request_id: request,
      }))
    } catch (cause) { setError(messageFrom(cause)); setBusy(false) }
  }}>
    <p className="muted">{refund ? 'Record money you have already returned.' : 'Record money you have already received.'} BizVoice does not move money.</p>
    <div className="form-grid">
      <Field label={`Amount (${order.currency})`}><input name="amount" type="number" required min=".01" max={most / 100} step=".01" defaultValue={most / 100} /></Field>
      <Field label="Method"><select name="method">{['UPI', 'Bank transfer', 'Cash', 'Card', 'Cheque', 'Other'].map(method => <option key={method}>{method}</option>)}</select></Field>
    </div>
    <Field label="Reference (optional)"><input name="reference" maxLength={120} placeholder="Transaction ID or cheque number" /></Field>
    <ErrorNote message={error} />
    <div className="actions modal-actions"><button className="btn primary" disabled={busy}>{refund ? 'Record refund' : 'Record payment'}</button></div>
  </form></Modal>
}

function OrderDetails({ id, close, changed, notify }: { id: string; close: () => void; changed: () => void; notify: Notify }) {
  const { data: order, error, refresh } = useResource<Order>(`/orders/${encodeURIComponent(id)}`)
  const [step, setStep] = useState<'advance' | 'cancel' | 'payment'>()
  const [note, setNote] = useState('')
  const saved = (message: string) => { setStep(undefined); setNote(''); refresh(); changed(); notify(message) }
  const fmt = (value: number) => money(value, order?.currency)
  const move = order && next[order.status]
  const target = step === 'cancel' ? { status: 'Cancelled', label: 'Cancel order', done: 'Order cancelled and stock returned' } : move
  return <Modal title={`Order ${id}`} onClose={close}>
    <ErrorNote message={error} />{!order && !error && <Loading />}
    {order && <>
      <Rail steps={orderSteps} current={order.status} stopped={order.status === 'Cancelled' ? 'Cancelled' : undefined} />
      <div className="actions spread"><p><strong>{order.customer_snapshot.name}</strong> {order.customer_snapshot.company}</p>
        <a className="quiet-link" href={`#quotations/${order.quotation_id}`}>Quotation {order.quotation_id}</a></div>
      <p className="muted">{[order.customer_snapshot.phone, order.customer_snapshot.email].filter(Boolean).join(', ')}</p>
      {order.tracking && <p className="note">Dispatch details: {order.tracking}</p>}
      <div className="table-wrap"><table><thead><tr><th>Item</th><th className="end">Units</th><th className="end">Total with tax</th></tr></thead>
        <tbody>{order.items.map(item => <tr key={item.product_id}><td><strong>{item.name}</strong><small>{item.sku}</small></td><td className="end">{item.quantity}</td><td className="numeric end">{fmt(item.total_paise)}</td></tr>)}</tbody></table></div>
      <dl className="money-list">
        <div><dt>Order total</dt><dd>{fmt(order.total_paise)}</dd></div>
        <div><dt>Received</dt><dd>{fmt(order.paid_paise)}</dd></div>
        <div className="money-total"><dt>{order.status === 'Cancelled' ? 'Refund due' : 'Balance due'}</dt><dd>{fmt(Math.abs(order.balance_paise))}</dd></div>
      </dl>
      <div className="overview-grid even">
        <section><h3 className="subheading">Payments</h3>
          {order.payments.length ? order.payments.map(payment => <div className="data-line" key={payment.id}>
            <span><strong>{payment.amount_paise < 0 ? 'Refund by ' : ''}{payment.method}</strong><small>{dateTime(payment.created_at)} {payment.reference}</small></span><strong>{fmt(payment.amount_paise)}</strong></div>)
            : <p className="muted">No payments recorded.</p>}</section>
        <section><h3 className="subheading">History</h3>
          {order.events.map(event => <div className="data-line" key={event.id}><span><strong>{event.status}</strong><small>{dateTime(event.created_at)}</small>{event.note && <small>{event.note}</small>}</span></div>)}</section>
      </div>
      <div className="actions modal-actions">
        <a className="btn" href={`/api/orders/${order.id}/pdf`}><ArrowDownToLine size={16} /> Order summary PDF</a>
        {['Confirmed', 'Packed'].includes(order.status) && <button className="btn" onClick={() => setStep('cancel')}>Cancel order</button>}
        {order.balance_paise !== 0 && <button className={`btn ${move ? '' : 'primary'}`} onClick={() => setStep('payment')}>{order.status === 'Cancelled' ? 'Record refund' : 'Record payment'}</button>}
        {move && <button className="btn primary" onClick={() => setStep('advance')}>{move.label}</button>}
      </div>
      {step === 'payment' && <PaymentForm order={order} close={() => setStep(undefined)} saved={() => saved(order.status === 'Cancelled' ? 'Refund recorded' : 'Payment recorded')} />}
      {(step === 'advance' || step === 'cancel') && target && <Confirm title={`${target.label}?`} button={target.label} tone={step === 'cancel' ? 'danger' : 'primary'}
        description={step === 'cancel' ? `All units go back into stock.${order.paid_paise ? ` You will need to refund ${fmt(order.paid_paise)}.` : ''}`
          : target.status === 'Dispatched' && order.balance_paise ? `${fmt(order.balance_paise)} is still unpaid. Dispatch only if you agreed credit with this customer.`
          : `Order ${order.id} for ${order.customer_snapshot.name}.`}
        onClose={() => { setStep(undefined); setNote('') }} onConfirm={async () => {
          await api(`/orders/${order.id}/status`, 'POST', { status: target.status, note }); saved(target.done)
        }}>
        {(step === 'cancel' || target.status === 'Dispatched') && <Field label={step === 'cancel' ? 'Reason (kept private)' : 'Courier and tracking number (the customer sees this)'}>
          <input value={note} maxLength={200} onChange={event => setNote(event.target.value)} /></Field>}
      </Confirm>}
    </>}
  </Modal>
}

export function Orders({ detail, notify }: { detail: string; notify: Notify }) {
  const { data, error, refresh } = useResource<OrderSummary[]>('/orders')
  const [filter, setFilter] = useState('')
  const shown = data?.filter(order => !filter || order.status === filter || (filter === 'due' && order.balance_paise !== 0))
  return <>
    <PageTitle title="Orders" />
    <Card>
      <div className="filters"><select aria-label="Order status" value={filter} onChange={event => setFilter(event.target.value)}>
        <option value="">All orders</option><option value="due">Money still due</option>{[...orderSteps, 'Cancelled'].map(status => <option key={status}>{status}</option>)}</select></div>
      <ErrorNote message={error} />{!shown && !error && <Loading />}
      {shown?.length ? <div className="table-wrap"><table><thead><tr><th>Order</th><th>Customer</th><th>Status</th><th>Payment</th><th className="end">Total</th><th className="end">Balance</th></tr></thead>
        <tbody>{shown.map(order => <tr key={order.id}><td><a className="table-product" href={`#orders/${order.id}`}><span className="item-icon"><PackageCheck size={17} /></span>
          <span><strong>{order.id}</strong><small>{dateTime(order.created_at)}</small></span></a></td>
          <td>{order.customer_snapshot.name}<small>{order.customer_snapshot.company}</small></td><td><Badge tone={statusTone(order.status)}>{order.status}</Badge></td>
          <td><Badge tone={paymentTone(order.payment_status)}>{order.payment_status}</Badge></td>
          <td className="numeric end">{money(order.total_paise, order.currency)}</td><td className="numeric end">{money(order.balance_paise, order.currency)}</td></tr>)}</tbody></table></div>
        : shown && <Empty title={data?.length ? 'No orders match this filter' : 'No orders yet'} detail={data?.length ? undefined : 'An order appears here when a customer accepts a quotation.'} />}
    </Card>
    {detail && <OrderDetails key={detail} id={detail} close={() => { location.hash = 'orders' }} changed={refresh} notify={notify} />}
  </>
}
