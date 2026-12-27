import { useState } from 'react'
import { Building2, Inbox, Plus, Search, Trash2, UsersRound } from 'lucide-react'
import { api, dateTime, messageFrom, money, percent, type Customer, type Item, type Lead } from './api'
import { LineItems } from './Pricing'
import { Badge, Card, Confirm, Empty, ErrorNote, Field, Loading, Modal, PageTitle, useResource } from './ui'

type Notify = (message: string) => void
const leadStatuses = ['New', 'Contacted', 'Qualified', 'Quotation sent', 'Negotiation', 'Converted', 'Lost']

function CustomerForm({ existing, close, saved }: { existing?: Customer; close: () => void; saved: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <Modal title={existing ? 'Edit customer' : 'Add customer'} onClose={close}>
    <form onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError('')
      const value = Object.fromEntries(new FormData(event.currentTarget))
      try {
        await api(existing ? `/customers/${existing.id}` : '/customers', existing ? 'PUT' : 'POST',
          { ...value, email: value.email || null, phone: value.phone || null })
        saved(); close()
      } catch (cause) { setError(messageFrom(cause)); setBusy(false) }
    }}>
      <div className="form-grid">
        <Field label="Name"><input name="name" required maxLength={120} defaultValue={existing?.name} /></Field>
        <Field label="Company"><input name="company" maxLength={120} defaultValue={existing?.company} /></Field>
        <Field label="Email"><input name="email" type="email" defaultValue={existing?.email ?? ''} /></Field>
        <Field label="Phone"><input name="phone" type="tel" defaultValue={existing?.phone ?? ''} /></Field>
      </div>
      <ErrorNote message={error} /><div className="actions modal-actions"><button className="btn primary" disabled={busy}>Save customer</button></div>
    </form>
  </Modal>
}

function LeadForm({ lead, customers, currency, close, saved }: { lead?: Lead; customers: Customer[]; currency: string; close: () => void; saved: () => void }) {
  const [items, setItems] = useState<Item[]>(lead?.interests ?? [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <Modal title={lead ? 'Edit lead' : 'Add lead'} onClose={close}>
    <form onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError('')
      const form = new FormData(event.currentTarget)
      const values = {
        requirements: String(form.get('requirements')), interests: items, expected_purchase_date: form.get('date') || null,
        budget_paise: form.get('budget') ? Math.round(Number(form.get('budget')) * 100) : null,
      }
      try {
        await api(lead ? `/leads/${lead.id}` : '/leads', lead ? 'PUT' : 'POST', lead
          ? { ...values, status: form.get('status'), follow_up_date: form.get('follow_up') || null }
          : { ...values, customer_id: Number(form.get('customer_id')) })
        saved(); close()
      } catch (cause) { setError(messageFrom(cause)); setBusy(false) }
    }}>
      <div className="form-grid">
        {!lead && <Field label="Customer"><select name="customer_id" required defaultValue=""><option value="" disabled>Select a customer</option>
          {customers.map(customer => <option key={customer.id} value={customer.id}>{customer.name}</option>)}</select></Field>}
        {lead && <Field label="Stage"><select name="status" defaultValue={lead.status}>{leadStatuses.map(status => <option key={status}>{status}</option>)}</select></Field>}
        <Field label={`Budget (${currency})`}><input type="number" name="budget" min={0} step=".01" defaultValue={lead?.budget_paise != null ? lead.budget_paise / 100 : ''} /></Field>
        <Field label="Expected purchase date"><input name="date" type="date" defaultValue={lead?.expected_purchase_date ?? ''} /></Field>
        {lead && <Field label="Follow-up date"><input name="follow_up" type="date" defaultValue={lead.follow_up_date ?? ''} /></Field>}
      </div>
      <Field label="Requirements"><textarea name="requirements" maxLength={4000} rows={3} required defaultValue={lead?.requirements} /></Field>
      {items.length ? <><LineItems items={items} onChange={setItems} /><button type="button" className="btn small" onClick={() => setItems([])}>Clear product interests</button></>
        : <button type="button" className="btn small" onClick={() => setItems([{ product_id: 0, quantity: 1 }])}><Plus size={14} /> Add product interest</button>}
      <ErrorNote message={error} /><div className="actions modal-actions"><button className="btn primary" disabled={busy}>Save lead</button></div>
    </form>
  </Modal>
}

type Approval = { id: number; customer_name: string; product_name: string; quantity: number; requested_bps: number; status: string; quotation_id: string | null; created_at: string }
type Ticket = { id: number; customer: Customer; issue: string; created_at: string; resolved_at: string | null }

function Requests({ notify }: { notify: Notify }) {
  const { data, error, refresh } = useResource<{ requests: Approval[]; tickets: Ticket[] }>('/approvals')
  const [decision, setDecision] = useState<{ item: Approval; action: 'approve' | 'decline' }>()
  const [failure, setFailure] = useState('')
  return <><ErrorNote message={error || failure} />{!data && !error && <Loading />}
    {data && <div className="overview-grid even">
      <section><h3 className="subheading">Special discounts</h3>
        {data.requests.length ? data.requests.map(item => <div className="data-line" key={item.id}>
          <span><strong>{item.customer_name} asked for {percent(item.requested_bps)} off</strong><small>{item.quantity} × {item.product_name}, {dateTime(item.created_at)}</small></span>
          {item.status === 'Pending review' ? <div className="actions"><button className="btn small" onClick={() => setDecision({ item, action: 'decline' })}>Decline</button>
            <button className="btn small primary" onClick={() => setDecision({ item, action: 'approve' })}>Approve</button></div>
            : item.quotation_id ? <a className="quiet-link" href={`#quotations/${item.quotation_id}`}>{item.quotation_id}</a> : <Badge>{item.status}</Badge>}
        </div>) : <Empty title="No discount requests" detail="The voice agent sends one here when a buyer asks for more than your rules allow." />}</section>
      <section><h3 className="subheading">Support</h3>
        {data.tickets.length ? data.tickets.map(ticket => <div className="data-line" key={ticket.id}>
          <span><strong>{ticket.customer.name}</strong><small>{[ticket.customer.phone, ticket.customer.email].filter(Boolean).join(', ')}, {dateTime(ticket.created_at)}</small><p>{ticket.issue}</p></span>
          {ticket.resolved_at ? <Badge tone="good">Resolved</Badge> : <button className="btn small" onClick={async () => {
            setFailure('')
            try { await api(`/tickets/${ticket.id}/resolve`, 'POST'); refresh(); notify('Ticket resolved') } catch (cause) { setFailure(messageFrom(cause)) }
          }}>Mark resolved</button>}
        </div>) : <Empty title="No support requests" />}</section>
    </div>}
    {decision && <Confirm title={decision.action === 'approve' ? `Approve ${percent(decision.item.requested_bps)} off?` : 'Decline this request?'} tone={decision.action === 'approve' ? 'primary' : 'danger'}
      description={decision.action === 'approve' ? `This creates an approved quotation for ${decision.item.quantity} × ${decision.item.product_name} at that discount, ready to send.` : `${decision.item.customer_name} keeps the standard prices.`}
      button={decision.action === 'approve' ? 'Approve discount' : 'Decline'} onClose={() => setDecision(undefined)} onConfirm={async () => {
        await api(`/approvals/${decision.item.id}/${decision.action}`, 'POST'); refresh(); notify(decision.action === 'approve' ? 'Quotation created at the special price' : 'Request declined')
      }} />}
  </>
}

export function CRM({ currency, detail, notify }: { currency: string; detail: string; notify: Notify }) {
  const leads = useResource<Lead[]>('/leads'), customers = useResource<Customer[]>('/customers')
  const tab = detail === 'requests' || detail === 'customers' ? detail : 'leads'
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [sort, setSort] = useState('')
  const [leadEdit, setLeadEdit] = useState<Lead | 'new'>()
  const [customerEdit, setCustomerEdit] = useState<Customer | 'new'>()
  const [remove, setRemove] = useState<Customer>()
  const inspect = leads.data?.find(lead => String(lead.id) === detail)
  const match = (value: string) => value.toLowerCase().includes(query.toLowerCase())
  const list = leads.data?.filter(lead => (!status || lead.status === status) && match(lead.customer.name + lead.requirements + lead.customer.company))
  if (sort === 'score') list?.sort((a, b) => b.score - a.score)
  if (sort === 'budget') list?.sort((a, b) => (b.budget_paise ?? 0) - (a.budget_paise ?? 0))
  const contacts = customers.data?.filter(customer => match([customer.name, customer.email, customer.phone, customer.company].join(' ')))
  return <>
    <PageTitle title="Leads & customers">
      <button className="btn" onClick={() => setCustomerEdit('new')}><Plus size={16} /> Add customer</button>
      <button className="btn primary" disabled={!customers.data?.length} onClick={() => setLeadEdit('new')}><Plus size={16} /> Add lead</button>
    </PageTitle>
    <Card title={{ leads: 'Sales pipeline', customers: 'Customer directory', requests: 'Requests from customers' }[tab]} action={<div className="tabs">
      <a className={tab === 'leads' ? 'active' : ''} aria-current={tab === 'leads' || undefined} href="#crm"><UsersRound size={15} /> Leads</a>
      <a className={tab === 'customers' ? 'active' : ''} aria-current={tab === 'customers' || undefined} href="#crm/customers"><Building2 size={15} /> Customers</a>
      <a className={tab === 'requests' ? 'active' : ''} aria-current={tab === 'requests' || undefined} href="#crm/requests"><Inbox size={15} /> Requests</a>
    </div>}>
      {tab !== 'requests' && <div className="filters"><label className="search-input"><Search size={17} /><input aria-label="Search records" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search name, company, or requirements…" /></label>
        {tab === 'leads' && <>
          <select aria-label="Lead stage" value={status} onChange={event => setStatus(event.target.value)}><option value="">All stages</option>{leadStatuses.map(value => <option key={value}>{value}</option>)}</select>
          <select aria-label="Sort leads" value={sort} onChange={event => setSort(event.target.value)}><option value="">Newest first</option><option value="score">Highest score</option><option value="budget">Highest budget</option></select>
        </>}
      </div>}
      <ErrorNote message={leads.error || customers.error} />
      {tab === 'requests' ? <Requests notify={notify} /> : tab === 'leads' ? (list === undefined ? !leads.error && <Loading /> : !list.length ? <Empty title="No matching leads" detail="Confirmed voice quotations can create qualified leads here." /> :
        <div className="table-wrap"><table><thead><tr><th>Customer</th><th>Requirements</th><th>Budget</th><th>Stage</th><th>Score</th><th>Follow-up</th><th>Actions</th></tr></thead>
          <tbody>{list.map(lead => <tr key={lead.id}><td><a className="text-button" href={`#crm/${lead.id}`}>{lead.customer.name}</a><small>{lead.customer.company}</small></td>
            <td>{lead.requirements}</td><td>{lead.budget_paise != null ? money(lead.budget_paise, currency) : '—'}</td><td><Badge tone={lead.status === 'Converted' ? 'good' : lead.status === 'Lost' ? 'neutral' : 'accent'}>{lead.status}</Badge></td>
            <td><Badge>{lead.score} / 100</Badge></td><td>{lead.follow_up_date ?? '—'}</td><td><button className="btn small" onClick={() => setLeadEdit(lead)}>Edit</button></td>
          </tr>)}</tbody></table></div>) :
        (contacts === undefined ? !customers.error && <Loading /> : !contacts.length ? <Empty title="No matching customers" /> :
          <div className="table-wrap"><table><thead><tr><th>Name</th><th>Company</th><th>Email</th><th>Phone</th><th>Actions</th></tr></thead>
            <tbody>{contacts.map(customer => <tr key={customer.id}><td><strong>{customer.name}</strong></td><td>{customer.company || '—'}</td>
              <td>{customer.email || '—'}</td><td>{customer.phone || '—'}</td><td><div className="actions">
                <button className="btn small" onClick={() => setCustomerEdit(customer)}>Edit</button><button className="icon-btn" aria-label={`Delete ${customer.name}`} onClick={() => setRemove(customer)}><Trash2 size={15} /></button></div></td></tr>)}</tbody></table></div>)}
    </Card>
    {customerEdit && <CustomerForm existing={customerEdit === 'new' ? undefined : customerEdit} close={() => setCustomerEdit(undefined)}
      saved={() => { customers.refresh(); leads.refresh(); notify('Customer saved') }} />}
    {leadEdit && <LeadForm lead={leadEdit === 'new' ? undefined : leadEdit} customers={customers.data ?? []} currency={currency} close={() => setLeadEdit(undefined)}
      saved={() => { leads.refresh(); notify('Lead saved') }} />}
    {inspect && <Modal title={inspect.customer.name} onClose={() => { location.hash = 'crm' }}>
      <p className="muted">{[inspect.customer.company, inspect.customer.phone, inspect.customer.email].filter(Boolean).join(', ')}</p>
      <p>{inspect.requirements}</p>{inspect.summary && <p>{inspect.summary}</p>}
      <dl className="money-list"><div><dt>Stage</dt><dd>{inspect.status}</dd></div><div><dt>Follow up on</dt><dd>{inspect.follow_up_date ?? 'No date set'}</dd></div>
        {inspect.quotation_id && <div><dt>Quotation</dt><dd><a className="quiet-link" href={`#quotations/${inspect.quotation_id}`}>{inspect.quotation_id}</a></dd></div>}</dl>
      <h3 className="subheading">Score breakdown · {inspect.score}/100</h3>
      {inspect.score_reasons.length ? inspect.score_reasons.map(reason => <div key={reason.reason} className="data-line"><strong>{reason.reason}</strong><Badge>+{reason.points}</Badge></div>)
        : <Empty title="No qualifying signals recorded" />}
      <div className="actions modal-actions"><button className="btn primary" onClick={() => { setLeadEdit(inspect); location.hash = 'crm' }}>Edit lead</button></div>
    </Modal>}
    {remove && <Confirm title="Delete customer details?" description={`Remove ${remove.name}, linked leads and call transcripts. Saved quotations keep their commercial totals with the customer anonymized.`}
      button="Delete customer" onClose={() => setRemove(undefined)} onConfirm={async () => {
        await api(`/customers/${remove.id}`, 'DELETE'); customers.refresh(); leads.refresh(); notify('Customer details removed')
      }} />}
  </>
}
