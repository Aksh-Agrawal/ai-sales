import { useState } from 'react'
import { ArrowDownToLine, ArrowUpRight, Clock3, RotateCcw, Search, Trash2 } from 'lucide-react'
import { api, dateTime, messageFrom, type Session, type Settings, type Trace } from './api'
import { Badge, Card, Confirm, Empty, ErrorNote, Field, Json, Loading, Modal, PageTitle, TraceRow, useResource } from './ui'

type Notify = (message: string) => void

function HistoryDetails({ id, close }: { id: string; close: () => void }) {
  const call = useResource<Session>(`/sessions/${id}`)
  return <Modal title="Call details" onClose={close}><ErrorNote message={call.error} />{!call.data && !call.error && <Loading />}
    {call.data && <>
      <div className="actions spread"><Badge tone="accent">{call.data.intent ?? 'General enquiry'}</Badge><span className="muted">{call.data.duration_seconds} seconds · {dateTime(call.data.started_at)}</span></div>
      <h3 className="subheading">Summary</h3>
      {Object.keys(call.data.summary).length ? <Json value={call.data.summary} /> : <p className="muted">A summary is generated when the call ends.</p>}
      {call.data.quotations?.map(quote => <a key={quote.id} className="btn" href={`/api/quotations/${quote.id}/pdf`}><ArrowDownToLine size={15} /> {quote.id}</a>)}
      <h3 className="subheading">Transcript</h3>
      {call.data.messages?.map((message, index) => <div className="data-line" key={index}><span><strong>{message.role === 'user' ? 'Customer' : 'Agent'}</strong><p>{message.content}</p>
        {message.sources?.map(source => <Badge key={source.chunk_id}>{source.source} · #{source.chunk_id}</Badge>)}</span></div>)}
      <h3 className="subheading">Tool audit trail</h3>
      {call.data.events?.length ? call.data.events.map(event => <TraceRow key={event.id} event={event} />) : <Empty title="No tools executed" />}
    </>}
  </Modal>
}

export function History({ notify }: { notify: Notify }) {
  const list = useResource<Session[]>('/sessions')
  const [selected, setSelected] = useState('')
  const [remove, setRemove] = useState<Session>()
  const [ending, setEnding] = useState<Session>()
  return <>
    <PageTitle title="Call history" />
    <Card title="Call sessions" description={`${list.data?.length ?? '—'} recent sessions`}>
      <ErrorNote message={list.error} />{!list.data && !list.error && <Loading />}
      {list.data?.length ? <div className="table-wrap"><table><thead><tr><th>Session</th><th>Started</th><th>Intent</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>{list.data.map(call => <tr key={call.id}><td><button className="table-product" onClick={() => setSelected(call.id)}>
          <span className="item-icon"><Clock3 size={16} /></span><strong>{call.id.slice(0, 8)}</strong></button></td><td>{dateTime(call.started_at)}</td>
          <td>{call.intent ?? 'General enquiry'}</td><td><Badge tone={call.ended_at ? 'neutral' : 'good'}>{call.ended_at ? 'Completed' : 'Open'}</Badge></td>
          <td><div className="actions"><button className="btn small" onClick={() => setSelected(call.id)}>View call <ArrowUpRight size={14} /></button>
            {call.ended_at ? <button className="icon-btn" aria-label={`Delete call ${call.id.slice(0, 8)}`} onClick={() => setRemove(call)}><Trash2 size={16} /></button>
              : <button className="btn small" onClick={() => setEnding(call)}>End call</button>}</div></td></tr>)}</tbody></table></div>
        : list.data && <Empty title="No calls yet" detail="Start a call in the voice desk to begin a transcript." />}
    </Card>
    {selected && <HistoryDetails id={selected} close={() => setSelected('')} />}
    {remove && <Confirm title="Delete call history?" description="Remove this call's transcript, summary, and tool execution history." button="Delete call" onClose={() => setRemove(undefined)}
      onConfirm={async () => { await api(`/sessions/${remove.id}`, 'DELETE'); list.refresh(); notify('Call history deleted') }} />}
    {ending && <Confirm title="End this session?" description="Finalize the session and calculate its summary." button="End session" onClose={() => setEnding(undefined)}
      onConfirm={async () => { await api(`/sessions/${ending.id}/end`, 'POST'); list.refresh(); notify('Session ended') }} />}
  </>
}

export function ActivityFeed() {
  const [status, setStatus] = useState('')
  const [query, setQuery] = useState('')
  const list = useResource<Trace[]>(`/activity${status ? '?success=' + status : ''}`)
  const shown = list.data?.filter(event => (event.tool + event.session_id + event.table_names).toLowerCase().includes(query.toLowerCase()))
  return <>
    <PageTitle title="Activity log"><button className="btn" onClick={list.refresh}>Refresh activity</button></PageTitle>
    <Card title="Tool calls" description={`${shown?.length ?? '—'} matching recent events`}>
      <div className="filters"><label className="search-input"><Search size={17} /><input aria-label="Search executions" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search tool, session, or table…" /></label>
        <select aria-label="Tool outcome" value={status} onChange={event => setStatus(event.target.value)}><option value="">All outcomes</option><option value="true">Success</option><option value="false">Failed</option></select></div>
      <ErrorNote message={list.error} />{!shown && !list.error && <Loading />}
      {shown?.length ? shown.map(event => <TraceRow key={event.id} event={event} />) : shown && <Empty title="No matching activity" />}
    </Card>
  </>
}

const settingsText = [
  ['name', 'Business name'], ['industry', 'Industry'], ['contact', 'Business contact'], ['hours', 'Business hours'], ['currency', 'Currency code'], ['agent_name', 'Agent name'],
] as const
const scoreFields = [
  ['lead_intent_points', 'Qualified intent points'], ['lead_budget_points', 'Budget points'],
  ['lead_quantity_points', 'Bulk quantity points'], ['lead_timeline_points', 'Timeline points'],
  ['lead_bulk_quantity', 'Bulk quantity threshold'],
] as const

function SettingsForm({ config, saved, notify }: { config: Settings; saved: () => void; notify: Notify }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <form className="save-stack" onSubmit={async event => {
    event.preventDefault(); const form = new FormData(event.currentTarget); setBusy(true); setError('')
    const available = config.available_tools
    const payload = {
      ...Object.fromEntries(form), max_discount_bps: Math.round(Number(form.get('max_discount_bps')) * 100),
      require_quote_approval: form.has('require_quote_approval'), stack_discounts: form.has('stack_discounts'),
      disabled_tools: available.filter(tool => !form.getAll('enabled_tools').includes(tool)),
      ...Object.fromEntries(scoreFields.map(([key]) => [key, Number(form.get(key))])),
    }
    delete (payload as { enabled_tools?: unknown }).enabled_tools
    try { await api('/settings', 'PUT', payload); saved(); notify('Business settings saved') }
    catch (cause) { setError(messageFrom(cause)) } finally { setBusy(false) }
  }}>
    <div className="overview-grid even">
      <Card title="Business profile"><div className="form-grid">
        {settingsText.slice(0, 5).map(([key, label]) => <Field label={label} key={key}>
          <input name={key} defaultValue={config[key]} required={key === 'name' || key === 'currency'} pattern={key === 'currency' ? '[A-Z]{3}' : undefined} />
        </Field>)}</div>
        <Field label="Business description"><textarea name="description" rows={3} defaultValue={config.description} /></Field>
        <Field label="Sales policy"><textarea name="sales_policy" rows={3} defaultValue={config.sales_policy} /></Field>
        <Field label="Payment details shown on accepted orders"><textarea name="payment_details" rows={3} maxLength={1000} placeholder="UPI ID, or bank name, account and IFSC" defaultValue={config.payment_details} /></Field>
      </Card>
      <Card title="Voice settings">
        <div className="form-grid">
          <Field label="Agent name"><input name="agent_name" required defaultValue={config.agent_name} /></Field>
          <Field label="Preferred language"><select name="language" defaultValue={config.language}>
            <option value="en-IN">English (India)</option><option value="en-US">English (US)</option><option value="hi-IN">Hindi</option>
          </select></Field>
        </div>
        <Field label="Greeting"><textarea name="greeting" required rows={3} defaultValue={config.greeting} /></Field>
        <Field label="Personality"><textarea name="personality" required rows={3} defaultValue={config.personality} /></Field>
        <label className="checkbox-field"><input type="checkbox" name="require_quote_approval" defaultChecked={config.require_quote_approval} /> New quotations require owner approval</label>
      </Card>
      <Card title="Discount policy">
        <Field label="Maximum effective discount (%)"><input name="max_discount_bps" type="number" min={0} max={100} step=".01" required defaultValue={config.max_discount_bps / 100} /></Field>
        <label className="checkbox-field"><input type="checkbox" name="stack_discounts" defaultChecked={config.stack_discounts} /> Stack matching scopes up to the maximum discount</label>
        <a className="quiet-link" href="#pricing">Manage individual tiers <ArrowUpRight size={14} /></a>
      </Card>
      <Card title="Lead scoring"><div className="form-grid">
        {scoreFields.map(([key, label]) => <Field label={label} key={key}><input name={key} type="number" required
          min={key === 'lead_bulk_quantity' ? 1 : 0} max={key === 'lead_bulk_quantity' ? 1000000 : 100} defaultValue={config[key]} /></Field>)}
      </div></Card>
    </div>
    <Card title="Agent tools" action={<a className="quiet-link" href="#knowledge">Manage policy documents <ArrowUpRight size={14} /></a>}>
      <div className="tool-checkboxes">{config.available_tools.map(tool => <label className="checkbox-field" key={tool}>
        <input type="checkbox" name="enabled_tools" value={tool} defaultChecked={!config.disabled_tools.includes(tool)} /> {tool}
      </label>)}</div>
    </Card>
    <ErrorNote message={error} /><div className="actions"><button className="btn primary" disabled={busy}>{busy ? 'Saving…' : 'Save business settings'}</button></div>
  </form>
}

export function Business({ settings, passwordSet, saved, notify }: { settings?: Settings; passwordSet: boolean; saved: () => void; notify: Notify }) {
  const [reset, setReset] = useState<'RESET DEMO' | 'START EMPTY'>()
  return <>
    <PageTitle title="Business settings">
      <a className="btn" href="/api/docs" target="_blank" rel="noreferrer">API documentation</a>
    </PageTitle>
    {!passwordSet && <p className="hint">No owner password is set, so BizVoice answers only to this computer. Set OWNER_PASSWORD in .env and restart before you host it.</p>}
    {settings ? <SettingsForm key={JSON.stringify(settings)} config={settings} saved={saved} notify={notify} /> : <Loading />}
    <Card className="approval-grid" title="Start over" description="Both options replace everything in this workspace. The current database is copied to data/backups first.">
      <div className="actions"><button className="btn" onClick={() => setReset('START EMPTY')}><RotateCcw size={16} /> Start with an empty workspace</button>
        <button className="btn" onClick={() => setReset('RESET DEMO')}><RotateCcw size={16} /> Load the demo shop</button></div>
    </Card>
    {reset && <Confirm title={reset === 'RESET DEMO' ? 'Load the demo shop?' : 'Start with an empty workspace?'}
      description={`This removes all products, customers, calls, quotations, orders and documents from the workspace. ${reset === 'RESET DEMO' ? 'The fictional Nova Electronics shop replaces them.' : 'Next, enter your business profile, then import your products.'}`}
      button={reset === 'RESET DEMO' ? 'Load demo shop' : 'Clear workspace'} onClose={() => setReset(undefined)} onConfirm={async () => {
        const result = await api<{ backup: string }>('/demo/reset', 'POST', { confirmation: reset }); saved(); notify(`Done. Backup saved as ${result.backup}`)
      }} />}
  </>
}
