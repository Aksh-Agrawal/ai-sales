import { useState, type FormEvent } from 'react'
import { ArrowDownToLine, ChevronLeft, ChevronRight, Database, FolderPlus, Package, Plus, Search, Upload } from 'lucide-react'
import { api, dateTime, messageFrom, money, type Category, type Product, type ProductPage } from './api'
import { Badge, Card, Confirm, Empty, ErrorNote, Field, Json, Loading, Modal, PageTitle, useResource } from './ui'

type Notice = (message: string) => void

function ProductForm({ product, categories, currency, save, close }: {
  product?: Product; categories: Category[]; currency: string; save: () => void; close: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const handle = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const value = (key: string) => String(form.get(key) ?? '')
    const num = (key: string) => Number(value(key))
    setBusy(true); setError('')
    try {
      await api(product ? `/products/${product.id}` : '/products', product ? 'PUT' : 'POST', {
        name: value('name'), sku: value('sku'), category_id: num('category_id'), brand: value('brand'),
        description: value('description'), specs: value('specs'), price_paise: Math.round(num('price') * 100),
        quantity: num('quantity'), moq: num('moq'), low_stock: num('low_stock'), gst_bps: Math.round(num('gst') * 100),
        active: form.has('active'),
      })
      save(); close()
    } catch (cause) { setError(messageFrom(cause)); setBusy(false) }
  }
  return <Modal title={product ? 'Edit product' : 'Add product'} onClose={close}><form onSubmit={handle}>
    <div className="form-grid">
      <Field label="Product name"><input name="name" required maxLength={120} defaultValue={product?.name} /></Field>
      <Field label="SKU"><input name="sku" required maxLength={64} defaultValue={product?.sku} /></Field>
      <Field label="Category"><select name="category_id" required defaultValue={product?.category_id ?? ''}>
        <option value="" disabled>Select category</option>{categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
      <Field label="Brand"><input name="brand" maxLength={80} defaultValue={product?.brand} /></Field>
      <Field label={`Unit price (${currency})`}><input name="price" type="number" required min="0" step=".01" defaultValue={product == null ? '' : product.price_paise / 100} /></Field>
      <Field label="Available units"><input name="quantity" type="number" required min="0" defaultValue={product?.quantity ?? 0} /></Field>
      <Field label="Minimum order"><input name="moq" type="number" required min="1" defaultValue={product?.moq ?? 1} /></Field>
      <Field label="Low-stock threshold"><input name="low_stock" type="number" required min="0" defaultValue={product?.low_stock ?? 10} /></Field>
      <Field label="GST (%)"><input name="gst" type="number" required min="0" max="100" step=".01" defaultValue={(product?.gst_bps ?? 0) / 100} /></Field>
      <label className="checkbox-field"><input name="active" type="checkbox" defaultChecked={product?.active ?? true} /> Active product</label>
    </div>
    <Field label="Description"><textarea name="description" defaultValue={product?.description} maxLength={4000} rows={2} /></Field>
    <Field label="Specifications"><textarea name="specs" defaultValue={product?.specs} maxLength={4000} rows={2} /></Field>
    <ErrorNote message={error} /><div className="actions modal-actions"><button type="button" className="btn" onClick={close}>Cancel</button><button className="btn primary" disabled={busy}>{busy ? 'Saving…' : 'Save product'}</button></div>
  </form></Modal>
}

function ProductDetails({ id, currency, close, changed, edit, archive }: {
  id: number; currency: string; close: () => void; changed: () => void; edit: (p: Product) => void; archive: (p: Product) => void
}) {
  const { data, error, refresh } = useResource<Product>(`/products/${id}`)
  const [stockError, setStockError] = useState('')
  const [busy, setBusy] = useState(false)
  return <Modal title={data?.name ?? 'Product details'} onClose={close}>
    <ErrorNote message={error} />{!data && !error && <Loading />}
    {data && <>
      <div className="actions spread"><Badge tone="accent">{data.sku}</Badge><span className="muted">{data.brand} · {data.category}</span></div>
      <p>{data.description}</p><p className="muted">{data.specs}</p>
      <div className="mini-stats"><div><span>Unit price</span><strong>{money(data.price_paise, currency)}</strong></div><div><span>On hand</span><strong>{data.quantity}</strong></div><div><span>Minimum order</span><strong>{data.moq}</strong></div></div>
      <form className="form-grid" onSubmit={async event => {
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        setBusy(true); setStockError('')
        try {
          await api(`/products/${id}/stock`, 'POST', { delta: Number(form.get('delta')), reason: String(form.get('reason') || 'Manual adjustment') })
          changed(); refresh()
        } catch (cause) { setStockError(messageFrom(cause)) } finally { setBusy(false) }
      }}>
        <Field label="Stock change (± units)"><input name="delta" required type="number" placeholder="+10 or −10" /></Field>
        <Field label="Reason"><input name="reason" maxLength={200} placeholder="Manual adjustment" /></Field>
        <button className="btn" disabled={busy}>Apply adjustment</button>
      </form>
      <ErrorNote message={stockError} />
      <h3 className="subheading">Inventory history</h3>
      {data.history?.length ? data.history.map(entry => <div className="data-line" key={entry.id}>
        <span><strong>{entry.reason}</strong><small>{dateTime(entry.created_at)}</small></span>
        <span>{entry.previous} → {entry.quantity} units</span><span>{money(entry.previous_price_paise, currency)} → {money(entry.price_paise, currency)}</span>
      </div>) : <Empty title="No inventory updates" />}
      <div className="actions modal-actions">{data.active && <button className="btn" onClick={() => archive(data)}>Archive</button>}<button className="btn primary" onClick={() => edit(data)}>Edit product</button></div>
    </>}
  </Modal>
}

function Explorer({ close }: { close: () => void }) {
  const tables = useResource<{ name: string; count: number }[]>('/database')
  const [table, setTable] = useState('products')
  const contents = useResource<unknown[]>(`/database/${table}`)
  return <Modal title="Database explorer" onClose={close}>
    <p className="muted">Actual SQLite records · Read-only preview, up to 10 rows</p>
    <div className="table-tags">{tables.data?.map(item => <button className={`btn ${table === item.name ? 'selected' : ''}`} key={item.name} onClick={() => setTable(item.name)}>{item.name} <Badge>{item.count}</Badge></button>)}</div>
    <ErrorNote message={tables.error || contents.error} />{contents.data && <Json value={contents.data} />}
  </Modal>
}

function CategoryEditor({ categories, close, changed }: { categories: Category[]; close: () => void; changed: () => void }) {
  const [id, setId] = useState<number | null>(null)
  const [name, setName] = useState('')
  const [remove, setRemove] = useState<Category>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <Modal title="Manage categories" onClose={close}>
    <form className="actions" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError('')
      try {
        await api(id ? `/categories/${id}` : '/categories', id ? 'PUT' : 'POST', { name })
        changed(); setId(null); setName('')
      } catch (cause) { setError(messageFrom(cause)) } finally { setBusy(false) }
    }}><Field label={id ? 'Edit category name' : 'New category name'}><input value={name} onChange={event => setName(event.target.value)} required maxLength={80} /></Field>
      <button className="btn primary" disabled={busy}>{id ? 'Save category' : 'Add category'}</button>
      {id && <button className="btn" type="button" onClick={() => { setId(null); setName('') }}>Cancel edit</button>}</form>
    <ErrorNote message={error} />
    {categories.map(category => <div className="data-line" key={category.id}><strong>{category.name}</strong>
      <button className="btn" onClick={() => { setId(category.id); setName(category.name) }}>Edit</button>
      <button className="btn" onClick={() => setRemove(category)}>Delete</button></div>)}
    {remove && <Confirm title="Delete category?" description={`Delete ${remove.name}. Categories referenced by products or rules must be moved first.`} button="Delete category" onClose={() => setRemove(undefined)} onConfirm={async () => {
      await api(`/categories/${remove.id}`, 'DELETE'); changed()
    }} />}
  </Modal>
}

export function Inventory({ notify, currency }: { notify: Notice; currency: string }) {
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('')
  const [stock, setStock] = useState('')
  const [sort, setSort] = useState('')
  const [page, setPage] = useState(1)
  const [details, setDetails] = useState<number>()
  const [editor, setEditor] = useState<Product | 'new'>()
  const [archiving, setArchiving] = useState<Product>()
  const [showExplorer, setShowExplorer] = useState(false)
  const [showCategories, setShowCategories] = useState(false)
  const [showImport, setShowImport] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [busy, setBusy] = useState(false)
  const params = new URLSearchParams({ q: query, stock, sort, page: String(page) })
  if (category) params.set('category_id', category)
  const catalog = useResource<ProductPage>(`/products?${params}`)
  const categories = useResource<Category[]>('/categories')
  return <>
    <PageTitle title="Products & stock">
      <button className="btn" onClick={() => setShowExplorer(true)}><Database size={16} /> Database explorer</button>
      <button className="btn primary" onClick={() => setEditor('new')}><Plus size={17} /> Add product</button>
    </PageTitle>
    <Card title="Product catalog" description={catalog.data ? `${catalog.data.total} matching products` : undefined} action={<div className="actions">
      <button className="btn" onClick={() => setShowCategories(true)}><FolderPlus size={15} /> Categories</button>
      <a className="btn" href="/api/products/export"><ArrowDownToLine size={15} /> Export CSV</a>
      <button className="btn" onClick={() => { setUploadError(''); setShowImport(true) }}><Upload size={15} /> Import CSV</button>
    </div>}>
      <div className="filters">
        <label className="search-input"><Search size={17} /><input aria-label="Search products" value={query} onChange={event => { setQuery(event.target.value); setPage(1) }} placeholder="Search name, SKU, or brand…" /></label>
        <select aria-label="Category" value={category} onChange={event => { setCategory(event.target.value); setPage(1) }}><option value="">All categories</option>
          {categories.data?.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        <select aria-label="Stock status" value={stock} onChange={event => { setStock(event.target.value); setPage(1) }}>
          <option value="">All active stock</option><option value="available">In stock</option><option value="low">Low stock</option><option value="out">Out of stock</option><option value="archived">Archived</option>
        </select>
        <select aria-label="Sort products" value={sort} onChange={event => { setSort(event.target.value); setPage(1) }}>
          <option value="">Default order</option><option value="name">Name</option><option value="price_asc">Price ↑</option><option value="price_desc">Price ↓</option>
          <option value="quantity_asc">Quantity ↑</option><option value="quantity_desc">Quantity ↓</option>
        </select>
      </div>
      <ErrorNote message={catalog.error || categories.error} />
      {!catalog.data && !catalog.error && <Loading />}
      {catalog.data && (catalog.data.items.length ? <>
        <div className="table-wrap"><table><thead><tr><th>Product</th><th>Category</th><th>Price</th><th>Stock</th><th>Status</th><th><span className="sr-only">Edit</span></th></tr></thead>
          <tbody>{catalog.data.items.map(product => <tr key={product.id}>
            <td><button className="table-product" onClick={() => setDetails(product.id)}><span className="item-icon"><Package size={17} /></span>
              <span><strong>{product.name}</strong><small>{product.sku} · {product.brand || 'Unbranded'}</small></span></button></td>
            <td>{product.category}</td><td className="numeric">{money(product.price_paise, currency)}</td><td>{product.quantity} units</td>
            <td><Badge tone={!product.active ? 'neutral' : !product.quantity ? 'bad' : product.quantity <= product.low_stock ? 'warn' : 'good'}>
              {!product.active ? 'Archived' : !product.quantity ? 'Out of stock' : product.quantity <= product.low_stock ? 'Low stock' : 'In stock'}
            </Badge></td><td><button className="btn small" onClick={() => setEditor(product)}>Edit</button></td>
          </tr>)}</tbody></table></div>
        <div className="pagination"><span>Page {page} of {Math.max(1, Math.ceil(catalog.data.total / catalog.data.size))}</span><div className="actions">
          <button className="icon-btn" aria-label="Previous page" disabled={page === 1} onClick={() => setPage(page - 1)}><ChevronLeft size={17} /></button>
          <button className="icon-btn" aria-label="Next page" disabled={page * catalog.data.size >= catalog.data.total} onClick={() => setPage(page + 1)}><ChevronRight size={17} /></button></div></div>
      </> : <Empty title="No products match these filters" />)}
    </Card>
    {editor && <ProductForm product={editor === 'new' ? undefined : editor} categories={categories.data ?? []} currency={currency}
      close={() => setEditor(undefined)} save={() => { catalog.refresh(); notify('Product saved') }} />}
    {details !== undefined && <ProductDetails id={details} currency={currency} close={() => setDetails(undefined)}
      changed={() => { catalog.refresh(); notify('Stock updated') }} edit={product => { setDetails(undefined); setEditor(product) }}
      archive={product => { setDetails(undefined); setArchiving(product) }} />}
    {archiving && <Confirm title="Archive product?" description={`${archiving.name} will be hidden from agent searches and new quotations.`}
      button="Archive product" onClose={() => setArchiving(undefined)} onConfirm={async () => {
        await api(`/products/${archiving.id}`, 'DELETE'); setPage(1); catalog.refresh(); notify('Product archived')
      }} />}
    {showExplorer && <Explorer close={() => setShowExplorer(false)} />}
    {showCategories && <CategoryEditor categories={categories.data ?? []} close={() => setShowCategories(false)}
      changed={() => { categories.refresh(); catalog.refresh() }} />}
    {showImport && <Modal title="Import products" onClose={() => setShowImport(false)}><p className="muted">Use a CSV with the columns sku, name, category, price and quantity. Prices are in your currency, not paise. You can add gst (percent), brand, description, specs, moq and low_stock. New categories are created. A row with an existing SKU replaces that product.</p>
      <form onSubmit={async event => {
        event.preventDefault(); setBusy(true); setUploadError('')
        const form = new FormData(event.currentTarget)
        try {
          const result = await api<{ imported: number }>('/products/import', 'POST', form)
          setShowImport(false); setPage(1); catalog.refresh(); notify(`${result.imported} products imported`)
        } catch (cause) { setUploadError(messageFrom(cause)) } finally { setBusy(false) }
      }}><Field label="CSV file"><input name="file" type="file" accept=".csv,text/csv" required /></Field>
        <ErrorNote message={uploadError} /><div className="actions modal-actions"><button className="btn primary" disabled={busy}>Import products</button></div>
      </form></Modal>}
  </>
}
