import { useState } from 'react'
import { Calculator, Plus, Trash2 } from 'lucide-react'
import { api, messageFrom, percent, type Calculation, type Category, type Item, type ProductPage, type Rule, type Settings } from './api'
import { Badge, Card, Confirm, Empty, ErrorNote, Field, Loading, Modal, PageTitle, QuoteBreakdown, useResource } from './ui'

export function LineItems({ items, onChange }: { items: Item[]; onChange: (items: Item[]) => void }) {
  const [query, setQuery] = useState('')
  const results = useResource<ProductPage>('/products?size=40&q=' + encodeURIComponent(query))
  function edit(index: number, values: Partial<Item>) {
    onChange(items.map((item, at) => at === index ? { ...item, ...values } : item))
  }
  return <>
    <Field label="Find product"><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search catalog for product options" /></Field>
    <ErrorNote message={results.error} />
    {items.map((item, index) => <div className="line-items" key={index}>
      <Field label="Product"><select required value={item.product_id || ''} onChange={event => edit(index, { product_id: Number(event.target.value) })}>
        <option value="" disabled>Choose a product</option>
        {item.product_id > 0 && !results.data?.items.some(product => product.id === item.product_id) && <option value={item.product_id}>Product #{item.product_id}</option>}
        {results.data?.items.map(product => <option key={product.id} value={product.id}>{product.name} · {product.quantity} available</option>)}
      </select></Field>
      <Field label="Units"><input type="number" min={1} max={1000000} required value={item.quantity} onChange={event => edit(index, { quantity: Number(event.target.value) })} /></Field>
      <button type="button" className="icon-btn" aria-label="Remove item" disabled={items.length === 1} onClick={() => onChange(items.filter((_, at) => at !== index))}><Trash2 size={16} /></button>
    </div>)}
    <button type="button" className="btn small" disabled={items.length >= 30} onClick={() => onChange([...items, { product_id: 0, quantity: 1 }])}><Plus size={14} /> Add item</button>
  </>
}

function RuleForm({ rule, close, save, settings }: { rule?: Rule; close: () => void; save: () => void; settings?: Settings }) {
  const categories = useResource<Category[]>('/categories')
  const [scope, setScope] = useState(rule?.product_id ? 'product' : rule?.category_id ? 'category' : 'business')
  const [product, setProduct] = useState<Item[]>([{ product_id: rule?.product_id ?? 0, quantity: 1 }])
  const [query, setQuery] = useState('')
  const products = useResource<ProductPage>('/products?size=60&q=' + encodeURIComponent(query))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return <Modal title={rule ? 'Edit discount tier' : 'Add discount tier'} onClose={close}>
    <form onSubmit={async event => {
      event.preventDefault(); setError(''); setBusy(true)
      const form = new FormData(event.currentTarget)
      const val = (key: string) => String(form.get(key) ?? '')
      try {
        await api(rule ? `/rules/${rule.id}` : '/rules', rule ? 'PUT' : 'POST', {
          name: val('name'), category_id: scope === 'category' ? Number(val('category_id')) : null,
          product_id: scope === 'product' ? product[0].product_id : null,
          min_quantity: Number(val('min')), max_quantity: val('max') ? Number(val('max')) : null,
          discount_bps: Math.round(Number(val('discount')) * 100), starts_on: val('starts') || null,
          ends_on: val('ends') || null, active: form.has('active'),
        })
        save(); close()
      } catch (cause) { setError(messageFrom(cause)); setBusy(false) }
    }}>
      <div className="form-grid">
        <Field label="Rule name"><input required name="name" maxLength={120} defaultValue={rule?.name} /></Field>
        <Field label="Applies to"><select value={scope} onChange={event => setScope(event.target.value)}>
          <option value="business">Whole business</option><option value="category">Category</option><option value="product">Product</option>
        </select></Field>
        {scope === 'category' && <Field label="Category"><select name="category_id" required defaultValue={rule?.category_id ?? ''}>
          <option value="" disabled>Select category</option>{categories.data?.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>}
        {scope === 'product' && <>
          <Field label="Search catalog"><input value={query} onChange={event => setQuery(event.target.value)} /></Field>
          <Field label="Product"><select required value={product[0].product_id || ''} onChange={event => setProduct([{ product_id: Number(event.target.value), quantity: 1 }])}>
            <option value="" disabled>Select product</option>
            {product[0].product_id > 0 && !products.data?.items.some(item => item.id === product[0].product_id) && <option value={product[0].product_id}>Product #{product[0].product_id}</option>}
            {products.data?.items.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></Field>
        </>}
        <Field label="Minimum quantity"><input required name="min" type="number" min={1} defaultValue={rule?.min_quantity ?? 1} /></Field>
        <Field label="Maximum quantity"><input name="max" type="number" min={1} placeholder="No upper limit" defaultValue={rule?.max_quantity ?? ''} /></Field>
        <Field label="Discount (%)"><input required name="discount" type="number" min={0} max={(settings?.max_discount_bps ?? 10000) / 100} step=".01" defaultValue={(rule?.discount_bps ?? 0) / 100} /></Field>
        <label className="checkbox-field"><input type="checkbox" name="active" defaultChecked={rule?.active ?? true} /> Active</label>
        <Field label="Starts on"><input name="starts" type="date" defaultValue={rule?.starts_on ?? ''} /></Field>
        <Field label="Ends on"><input name="ends" type="date" defaultValue={rule?.ends_on ?? ''} /></Field>
      </div>
      <ErrorNote message={error} /><div className="actions modal-actions"><button className="btn primary" disabled={busy}>Save discount tier</button></div>
    </form>
  </Modal>
}

export function Pricing({ notify, settings }: { notify: (text: string) => void; settings?: Settings }) {
  const rules = useResource<Rule[]>('/rules')
  const categories = useResource<Category[]>('/categories')
  const [edit, setEdit] = useState<Rule | 'new'>()
  const [remove, setRemove] = useState<Rule>()
  const [items, setItems] = useState<Item[]>([{ product_id: 0, quantity: 23 }])
  const [result, setResult] = useState<Calculation>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return <>
    <PageTitle title="Pricing & discounts">
      <button className="btn primary" onClick={() => setEdit('new')}><Plus size={16} /> Add discount tier</button>
    </PageTitle>
    <div className="overview-grid">
      <Card title="Discount rules" description={`Product → category → business · ${settings?.stack_discounts ? 'Stacking enabled' : 'Single tier'} · ${percent(settings?.max_discount_bps ?? 2000)} maximum`}>
        <ErrorNote message={rules.error} />
        {!rules.data && !rules.error && <Loading />}
        {rules.data?.length ? <div className="table-wrap"><table><thead><tr><th>Rule</th><th>Quantity</th><th>Discount</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>{rules.data.map(rule => <tr key={rule.id}>
            <td><strong>{rule.name}</strong><small>#{rule.id} · {rule.product_id ? `Product #${rule.product_id}` : rule.category_id ? categories.data?.find(c => c.id === rule.category_id)?.name : 'Business-wide'}</small>
              {(rule.starts_on || rule.ends_on) && <small>{rule.starts_on ?? 'Any date'} → {rule.ends_on ?? 'No end'}</small>}</td>
            <td>{rule.min_quantity}{rule.max_quantity ? `–${rule.max_quantity}` : '+'}</td><td><Badge tone="accent">{percent(rule.discount_bps)}</Badge></td>
            <td><Badge tone={rule.active ? 'good' : 'neutral'}>{rule.active ? 'Enabled' : 'Inactive'}</Badge></td>
            <td><div className="actions"><button className="btn small" onClick={() => setEdit(rule)}>Edit</button>
              <button className="icon-btn" aria-label={`Remove ${rule.name}`} onClick={() => setRemove(rule)}><Trash2 size={15} /></button></div></td>
          </tr>)}</tbody></table></div> : rules.data && <Empty title="No discount tiers configured" />}
      </Card>
      <Card title="Quotation calculator" action={<Calculator size={20} className="muted" />}>
        <form onSubmit={async event => {
          event.preventDefault(); setBusy(true); setError(''); setResult(undefined)
          try { setResult(await api<Calculation>('/quotations/calculate', 'POST', { items })) }
          catch (cause) { setError(messageFrom(cause)) } finally { setBusy(false) }
        }}>
          <LineItems items={items} onChange={updated => { setItems(updated); setResult(undefined) }} />
          <button className="btn primary full-button" disabled={busy}>{busy ? 'Calculating…' : 'Calculate quotation'}</button>
        </form>
        <ErrorNote message={error} />{result && <QuoteBreakdown quote={result} />}
      </Card>
    </div>
    {edit && <RuleForm rule={edit === 'new' ? undefined : edit} close={() => setEdit(undefined)} settings={settings} save={() => { rules.refresh(); setResult(undefined); notify('Discount tier saved') }} />}
    {remove && <Confirm title="Remove this tier?" description={`Future calculations will stop using ${remove.name}.`}
      button="Remove tier" onClose={() => setRemove(undefined)} onConfirm={async () => {
        await api(`/rules/${remove.id}`, 'DELETE'); rules.refresh(); setResult(undefined); notify('Discount tier removed')
      }} />}
  </>
}
