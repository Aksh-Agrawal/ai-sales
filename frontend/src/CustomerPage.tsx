import { useEffect, useState } from 'react'
import { ArrowDownToLine } from 'lucide-react'
import { api, dateTime, messageFrom, money, percent, type CustomerView } from './api'
import { orderSteps } from './Orders'
import { ErrorNote, Field, Loading, Rail, useResource } from './ui'

export function CustomerPage({ token }: { token: string }) {
  const path = `/public/quotes/${encodeURIComponent(token)}`
  const loaded = useResource<CustomerView>(path)
  const [updated, setUpdated] = useState<CustomerView>()
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const quote = updated ?? loaded.data
  const fmt = (value: number) => money(value, quote?.currency)
  useEffect(() => { if (quote) document.title = `${quote.id} from ${quote.business.name}` }, [quote?.id])
  async function answer(action: 'accept' | 'decline', body: object) {
    setBusy(true); setError('')
    try { setUpdated(await api<CustomerView>(`${path}/${action}`, 'POST', body)) }
    catch (cause) { setError(messageFrom(cause)) } finally { setBusy(false) }
  }
  if (!quote) return <main className="slip-page"><div className="slip">{loaded.error ? <ErrorNote message={loaded.error} /> : <Loading text="Opening your quotation…" />}</div></main>
  const { order } = quote
  return <main className="slip-page"><article className="slip">
    <header className="slip-head"><div><p className="slip-business">{quote.business.name}</p><p className="muted">{quote.business.contact}</p></div>
      <a className="btn" href={`/api${path}/pdf`}><ArrowDownToLine size={16} /> Download PDF</a></header>
    <h1>{order ? `Order ${order.id}` : `Quotation for ${quote.customer_name}`}</h1>
    <p className="muted">{order ? `Placed by ${quote.customer_name} from quotation ${quote.id}` : `${quote.id}, valid until ${dateTime(quote.expires_at)}`}</p>
    {order && <Rail steps={orderSteps} current={order.status} stopped={order.status === 'Cancelled' ? 'Cancelled' : undefined} />}
    {order?.tracking && <p className="note">Dispatch details: {order.tracking}</p>}
    <div className="table-wrap"><table><thead><tr><th>Item</th><th className="end wide">Units</th><th className="end wide">Unit price</th><th className="end wide">Discount</th><th className="end">Total with tax</th></tr></thead>
      <tbody>{quote.items.map(item => <tr key={item.sku}><td><strong>{item.name}</strong><small>{item.sku}</small>
        <small className="narrow">{item.quantity} × {fmt(item.unit_price_paise)}{item.discount_bps ? `, ${percent(item.discount_bps)} off` : ''}</small></td><td className="end wide">{item.quantity}</td>
        <td className="end wide">{fmt(item.unit_price_paise)}</td><td className="end wide">{item.discount_bps ? percent(item.discount_bps) : 'None'}</td><td className="numeric end">{fmt(item.total_paise)}</td></tr>)}</tbody></table></div>
    <dl className="money-list">
      <div><dt>Before tax</dt><dd>{fmt(quote.subtotal_paise - quote.discount_paise)}</dd></div><div><dt>Tax</dt><dd>{fmt(quote.tax_paise)}</dd></div>
      <div className="money-total"><dt>Total</dt><dd>{fmt(quote.total_paise)}</dd></div>
      {order && order.status !== 'Cancelled' && <><div><dt>Received</dt><dd>{fmt(order.paid_paise)}</dd></div><div className="money-total"><dt>Balance due</dt><dd>{fmt(order.balance_paise)}</dd></div></>}
    </dl>
    <ErrorNote message={error} />
    {order && order.status !== 'Cancelled' && order.balance_paise > 0 && <section className="tear"><h2>How to pay</h2>
      <p className="keep-lines">{order.payment_details || `Contact ${quote.business.name} for payment details.`}</p></section>}
    {quote.status === 'Approved' && !asking && <form className="tear" onSubmit={event => {
      event.preventDefault(); void answer('accept', { name: new FormData(event.currentTarget).get('name') })
    }}>
      <h2>Accept this quotation</h2><p className="muted">Accepting places the order and sets the items aside for you.</p>
      <Field label="Your name"><input name="name" required maxLength={120} autoComplete="name" /></Field>
      <div className="actions"><button className="btn primary" disabled={busy}>Accept and place order</button>
        <button type="button" className="btn" onClick={() => setAsking(true)}>Ask for changes</button></div>
    </form>}
    {quote.status === 'Approved' && asking && <form className="tear" onSubmit={event => {
      event.preventDefault(); void answer('decline', { message: new FormData(event.currentTarget).get('message') })
    }}>
      <h2>Ask for changes</h2>
      <Field label={`What should ${quote.business.name} change?`}><textarea name="message" required maxLength={1000} rows={4} /></Field>
      <div className="actions"><button className="btn primary" disabled={busy}>Send request</button>
        <button type="button" className="btn" onClick={() => setAsking(false)}>Back</button></div>
    </form>}
    {quote.status === 'Rejected' && <p className="note">This quotation is closed. {quote.business.name} can send you an updated one at this same link.</p>}
    {quote.status === 'Expired' && <p className="note">This quotation has expired. Contact {quote.business.name} for current prices.</p>}
  </article></main>
}
