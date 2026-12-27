import { useState } from 'react'
import { ArrowDownToLine, Copy, FileText, Mail, MessageCircle, Plus } from 'lucide-react'
import { api, ApiError, dateTime, messageFrom, money, type Customer, type Item, type Quotation } from './api'
import { LineItems } from './Pricing'
import { Badge, Card, Confirm, Empty, ErrorNote, Field, Json, Loading, Modal, PageTitle, QuoteBreakdown, Rail, useResource } from './ui'

function QuoteEditor({ quote, customers, close, saved }: { quote?: Quotation; customers: Customer[]; close: () => void; saved: (quote: Quotation) => void }) {
  const [items, setItems] = useState<Item[]>(quote?.items.map(({ product_id, quantity }) => ({ product_id, quantity })) ?? [{ product_id: 0, quantity: 1 }])
  const [request] = useState(() => crypto.randomUUID())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <Modal title={quote ? `Revise ${quote.id}` : 'Create quotation'} onClose={close}>
    <form onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError('')
      const customer = new FormData(event.currentTarget).get('customer')
      try {
        saved(await api<Quotation>(quote ? `/quotations/${quote.id}` : '/quotations', quote ? 'PUT' : 'POST', quote
          ? { items } : { items, customer_id: Number(customer), request_id: request }))
      } catch (cause) { setError(messageFrom(cause)); setBusy(false) }
    }}>
      {quote && <p className="muted">Saving uses today's prices and discounts and gives the quotation a new seven-day expiry. Any special discount is removed.</p>}
      {!quote && <Field label="Customer"><select required name="customer" defaultValue=""><option value="" disabled>Select customer</option>
        {customers.map(customer => <option key={customer.id} value={customer.id}>{customer.name} {customer.company && `(${customer.company})`}</option>)}</select></Field>}
      <LineItems items={items} onChange={setItems} /><ErrorNote message={error} />
      <div className="actions modal-actions"><button className="btn primary" disabled={busy}>Save at current prices</button></div>
    </form>
  </Modal>
}

export function whatsappNumber(phone: string | null, currency: string) {
  if (!phone) return ''
  if (phone.startsWith('+')) return phone.slice(1)
  return currency === 'INR' && phone.length === 10 ? `91${phone}` : ''
}

function SharePanel({ quote, url, notify }: { quote: Quotation; url: string; notify: (message: string) => void }) {
  const [failed, setFailed] = useState(false)
  const { name, email, phone } = quote.customer_snapshot
  const text = `Hello ${name}, here is your quotation from ${quote.business_snapshot.name} for ${money(quote.total_paise, quote.currency)}. You can review and accept it here: ${url}`
  const local = ['localhost', '127.0.0.1'].includes(new URL(url).hostname)
  return <div className="share-panel">
    <h3 className="subheading">Send this link to {name}</h3>
    <div className="share-link"><input readOnly aria-label="Customer link" value={url} onFocus={event => event.target.select()} />
      <button className="btn" onClick={async () => {
        try { await navigator.clipboard.writeText(url); notify('Link copied') } catch { setFailed(true) }
      }}><Copy size={15} /> Copy link</button></div>
    <div className="actions">
      <a className="btn" target="_blank" rel="noreferrer" href={`https://wa.me/${whatsappNumber(phone, quote.currency)}?text=${encodeURIComponent(text)}`}><MessageCircle size={15} /> Open in WhatsApp</a>
      <a className="btn" href={`mailto:${email ?? ''}?subject=${encodeURIComponent(`Quotation ${quote.id}`)}&body=${encodeURIComponent(text)}`}><Mail size={15} /> Open in email</a>
    </div>
    {failed && <ErrorNote message="The browser blocked copying. Select the link and copy it yourself." />}
    {local && <p className="hint">This link opens only on this computer. To reach customers, host BizVoice and set PUBLIC_URL and OWNER_PASSWORD. The README explains how.</p>}
  </div>
}

const steps = ['Drafted', 'Approved', 'Sent', 'Accepted']
function step(quote: Quotation) {
  if (quote.status === 'Accepted') return 'Accepted'
  return quote.sent_at ? 'Sent' : quote.status === 'Approved' ? 'Approved' : 'Drafted'
}
export const quoteTone = (status: string) => ({ Accepted: 'good', Approved: 'accent', Rejected: 'bad', Expired: 'neutral' } as const)[status] ?? 'warn'

function QuoteDetails({ quote, close, revise, changed, notify }: {
  quote: Quotation; close: () => void; revise: () => void; changed: () => void; notify: (message: string) => void
}) {
  const [asking, setAsking] = useState<'Accepted' | 'Rejected'>()
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<{ message: string; data?: unknown }>()
  const pending = ['Draft', 'Pending approval'].includes(quote.status)
  async function run(action: () => Promise<unknown>) {
    setBusy(true); setFailure(undefined)
    try { await action(); changed() }
    catch (cause) { setFailure({ message: messageFrom(cause), data: cause instanceof ApiError ? cause.data : null }) }
    finally { setBusy(false) }
  }
  const setStatus = (status: string, message: string) => run(async () => {
    await api(`/quotations/${quote.id}/status`, 'POST', { status }); notify(message)
  })
  return <Modal title={`Quotation ${quote.id}`} onClose={close}>
    <Rail steps={steps} current={step(quote)} stopped={['Rejected', 'Expired'].includes(quote.status) ? quote.status : undefined} />
    <div className="actions spread"><p><strong>{quote.customer_snapshot.name}</strong> {quote.customer_snapshot.company}</p>
      <span className="muted">{quote.status === 'Accepted' ? 'Accepted' : `Valid until ${dateTime(quote.expires_at)}`}</span></div>
    {quote.decision_note && <p className="note">{quote.decision_note}</p>}
    <QuoteBreakdown quote={quote} />
    <ErrorNote message={failure?.message ?? ''} />
    {failure?.data != null && <details className="chunk"><summary>What changed</summary><Json value={failure.data} /></details>}
    {url && <SharePanel quote={quote} url={url} notify={notify} />}
    <div className="actions modal-actions">
      <a className="btn" href={`/api/quotations/${quote.id}/pdf`}><ArrowDownToLine size={16} /> Download PDF</a>
      {quote.status !== 'Accepted' && quote.customer_id && <button className="btn" onClick={revise}>Revise</button>}
      {(pending || ['Approved', 'Expired'].includes(quote.status)) && <button className="btn" disabled={busy} onClick={() => setAsking('Rejected')}>Close as lost</button>}
      {quote.status === 'Approved' && <button className="btn" disabled={busy} onClick={() => setAsking('Accepted')}>Customer said yes</button>}
      {pending && <button className="btn primary" disabled={busy} onClick={() => void setStatus('Approved', 'Quotation approved')}>Approve quotation</button>}
      {quote.status === 'Approved' && !url && <button className="btn primary" disabled={busy} onClick={() => void run(async () => {
        setUrl((await api<{ url: string }>(`/quotations/${quote.id}/share`, 'POST')).url)
        if (!quote.sent_at) notify('Marked as sent. Follow-up set for two days from now')
      })}>{quote.sent_at ? 'Show customer link' : 'Create customer link'}</button>}
      {quote.order_id && <a className="btn primary" href={`#orders/${quote.order_id}`}>Open order {quote.order_id}</a>}
    </div>
    {asking && <Confirm title={asking === 'Accepted' ? 'Create the order?' : 'Close this quotation as lost?'}
      description={asking === 'Accepted' ? 'This accepts the quotation on the customer’s behalf, creates an order and takes the units out of stock.' : 'The lead moves to Lost. You can still revise the quotation later.'}
      button={asking === 'Accepted' ? 'Create order' : 'Close as lost'} tone={asking === 'Accepted' ? 'primary' : 'danger'}
      onClose={() => setAsking(undefined)} onConfirm={async () => {
        await api(`/quotations/${quote.id}/status`, 'POST', { status: asking })
        notify(asking === 'Accepted' ? 'Order created' : 'Quotation closed'); changed()
      }} />}
  </Modal>
}

export function Quotations({ detail, notify }: { detail: string; notify: (message: string) => void }) {
  const quotes = useResource<Quotation[]>('/quotations'), customers = useResource<Customer[]>('/customers')
  const [editing, setEditing] = useState<Quotation | 'new'>()
  const [status, setStatus] = useState('')
  const selected = quotes.data?.find(quote => quote.id === detail)
  const shown = quotes.data?.filter(quote => !status || quote.status === status)
  return <>
    <PageTitle title="Quotations">
      <button className="btn primary" disabled={!customers.data?.length} onClick={() => setEditing('new')}><Plus size={16} /> Create quotation</button>
    </PageTitle>
    <Card>
      <div className="filters"><select aria-label="Quotation status" value={status} onChange={event => setStatus(event.target.value)}>
        <option value="">All statuses</option>{['Pending approval', 'Approved', 'Accepted', 'Rejected', 'Expired'].map(value => <option key={value}>{value}</option>)}</select></div>
      <ErrorNote message={quotes.error || customers.error || (detail && quotes.data && !selected ? `Quotation ${detail} was not found` : '')} />
      {!shown && !quotes.error && <Loading />}
      {shown?.length ? <div className="table-wrap"><table><thead><tr><th>Quotation</th><th>Customer</th><th>Status</th><th className="end">Discount</th><th className="end">Total</th><th>Expires</th></tr></thead>
        <tbody>{shown.map(quote => <tr key={quote.id}><td><a className="table-product" href={`#quotations/${quote.id}`}>
          <span className="item-icon"><FileText size={17} /></span><span><strong>{quote.id}</strong><small>{dateTime(quote.created_at)}</small></span></a></td>
          <td>{quote.customer_snapshot.name}<small>{quote.customer_snapshot.company}</small></td>
          <td><Badge tone={quoteTone(quote.status)}>{quote.status === 'Approved' ? quote.sent_at ? 'With customer' : 'Ready to send' : quote.status}</Badge></td>
          <td className="end">{money(quote.discount_paise, quote.currency)}</td><td className="numeric end">{money(quote.total_paise, quote.currency)}</td>
          <td>{quote.expires_at.slice(0, 10)}</td></tr>)}</tbody></table></div>
        : shown && <Empty title="No quotations here" detail={customers.data?.length ? 'Create one, or confirm one during a voice call.' : 'Add a customer first, or take a call in the voice desk.'} />}
    </Card>
    {selected && !editing && <QuoteDetails key={selected.id} quote={selected} close={() => { location.hash = 'quotations' }} revise={() => setEditing(selected)} changed={quotes.refresh} notify={notify} />}
    {editing && <QuoteEditor quote={editing === 'new' ? undefined : editing} close={() => setEditing(undefined)} customers={customers.data ?? []}
      saved={quote => { setEditing(undefined); quotes.refresh(); location.hash = `quotations/${quote.id}`; notify('Quotation saved') }} />}
  </>
}
