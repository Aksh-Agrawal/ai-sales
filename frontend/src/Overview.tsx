import { lazy, Suspense } from 'react'
import { ChevronRight, Mic, RefreshCw } from 'lucide-react'
import { integer, money, type Dashboard, type Point, type Today } from './api'
import { Badge, Card, Empty, ErrorNote, Loading, PageTitle, TraceRow, useResource } from './ui'

const TrendChart = lazy(() => import('./TrendChart'))

function Trend({ data, currency }: { data: Point[]; currency?: string }) {
  if (!data.some(point => point.value)) return <Empty title="No activity in the last seven days" />
  return <Suspense fallback={<Loading text="Loading chart…" />}><TrendChart data={data} currency={currency} /></Suspense>
}

function Ranking({ points, empty }: { points: Point[]; empty: string }) {
  if (!points.some(point => point.value)) return <Empty title={empty} />
  const maximum = Math.max(...points.map(point => point.value))
  return <ul className="ranking">{points.map(point =>
    <li className="ranking-row" key={point.name}>
      <span>{point.name}</span>
      <span className="ranking-track" aria-hidden="true"><span style={{ width: `${100 * point.value / maximum}%` }} /></span>
      <strong>{integer(point.value)}</strong>
    </li>)}</ul>
}

type Metric = { label: string; value: string; detail?: string }

function Metrics({ items }: { items: Metric[] }) {
  return <dl className="metric-grid">{items.map(({ label, value, detail }) =>
    <div className="metric" key={label}>
      <dt>{label}</dt>
      <dd><strong>{value}</strong>{detail && <small>{detail}</small>}</dd>
    </div>)}</dl>
}

function Reports({ data, currency }: { data: Dashboard; currency: string }) {
  const value = (key: string) => data.metrics[key] ?? 0
  const count = (key: string) => integer(value(key))
  return <>
    <section aria-labelledby="sales-summary">
      <div className="section-label"><h2 id="sales-summary">Sales</h2></div>
      <Metrics items={[
        { label: 'Order value', value: money(value('sales_paise'), currency), detail: `${count('orders')} orders` },
        { label: 'Money received', value: money(value('collected_paise'), currency), detail: `${money(value('outstanding_paise'), currency)} still due` },
        { label: 'Open quotations', value: money(value('quotation_paise'), currency), detail: `${count('quotations')} quotations in total` },
        { label: 'Quotations won', value: data.metrics.win_rate == null ? 'None yet' : `${value('win_rate')}%`, detail: 'Of those accepted, closed or expired' },
      ]} />
      <div className="overview-grid even">
        <Card title="Order value" description="Last 7 days"><Trend data={data.sales} currency={currency} /></Card>
        <Card title="Enquiries" description="Last 7 days"><Trend data={data.enquiries} /></Card>
        <Card title="Most requested products"><Ranking points={data.requests} empty="No product enquiries yet" /></Card>
        <Card title="Lead stages"><Ranking points={data.leads} empty="No leads yet" /></Card>
      </div>
    </section>
    <section aria-labelledby="stock-summary">
      <div className="section-label"><h2 id="stock-summary">Stock</h2><a href="#inventory" className="quiet-link">Open products and stock</a></div>
      <Metrics items={[
        { label: 'Products', value: count('products'), detail: `${count('categories')} categories` },
        { label: 'Units in stock', value: count('units') },
        { label: 'Inventory value', value: money(value('inventory_paise'), currency), detail: 'At current selling prices' },
        { label: 'Running low', value: count('low_stock'), detail: `${count('out_of_stock')} more out of stock` },
      ]} />
      <div className="overview-grid even">
        <Card title="Stock by category"><Ranking points={data.stock} empty="No stock to display" /></Card>
        <Card title="Restock first">
          {data.low_stock_products.length ? <ul className="alert-list">{data.low_stock_products.map(item =>
            <li key={item.id} className="alert-row">
              <div><strong>{item.name}</strong><small>{item.sku}</small></div>
              <Badge tone={item.quantity ? 'warn' : 'bad'}>{item.quantity ? `${integer(item.quantity)} left` : 'Out of stock'}</Badge>
            </li>)}</ul> : <Empty title="No low-stock items" />}
        </Card>
      </div>
    </section>
    <details className="card dashboard-details">
      <summary>Voice agent performance</summary>
      <Metrics items={[
        { label: 'Completed calls', value: count('completed_calls') },
        { label: 'Average reply time', value: data.metrics.average_latency_ms == null ? 'No replies yet' : `${(value('average_latency_ms') / 1000).toFixed(1)} s` },
        { label: 'Successful lookups', value: count('successful_tools') },
        { label: 'Failed lookups', value: count('failed_tools') },
      ]} />
      <div className="overview-grid even">
        <Card title="Lookups used"><Ranking points={data.tool_usage} empty="No lookups yet" /></Card>
        <Card title="Recent lookups" action={<a href="#activity" className="quiet-link">Open activity log</a>}>
          {data.recent_activity.length ? data.recent_activity.map(event => <TraceRow key={event.id} event={event} />) : <Empty title="No lookups yet" />}
        </Card>
      </div>
    </details>
  </>
}

// Stages where the next move is the owner's. The others wait on the customer or the courier.
const yours = ['Enquiries', 'To send', 'To ship', 'To collect']
const taskTone = (kind: string) => kind === 'Refund' ? 'bad' : ['Pack', 'Dispatch', 'Approve', 'Decide', 'Send'].includes(kind) ? 'warn' : 'neutral'

export function Overview({ today, currency }: { today: { data?: Today; error: string; refresh: () => void }; currency: string }) {
  const report = useResource<Dashboard>('/dashboard')
  const work = today.data
  return <>
    <PageTitle title="Today">
      <button className="btn" onClick={() => { today.refresh(); report.refresh() }}><RefreshCw size={15} /> Refresh</button>
      <a className="btn primary" href="#live"><Mic size={16} /> Open voice desk</a>
    </PageTitle>
    <ErrorNote message={today.error || report.error} />
    {!work && !today.error && <Loading />}
    <div className="overview-sections">
      {work && <>
        <nav className="slips" aria-label="Open sales by stage">{work.pipeline.map(stage => <a key={stage.name} href={stage.href} className={stage.count ? yours.includes(stage.name) ? 'filled yours' : 'filled' : ''}>
          <span>{stage.name}</span><strong>{integer(stage.count)}</strong><small>{stage.value_paise ? money(stage.value_paise, currency) : ' '}</small></a>)}</nav>
        <section aria-labelledby="waiting">
          <div className="section-label"><h2 id="waiting">Waiting for you</h2></div>
          {work.tasks.length ? <ul className="tasks">{work.tasks.map((task, index) => <li key={`${task.kind}${task.href}${index}`}><a href={task.href}>
            <Badge tone={taskTone(task.kind)}>{task.kind}</Badge><span><strong>{task.title}</strong><small>{task.detail}</small></span>
            <span className="numeric">{task.value_paise != null && money(task.value_paise, currency)}</span><ChevronRight size={17} aria-hidden="true" /></a></li>)}</ul>
            : <Card><Empty title="Nothing is waiting for you" detail="New quotations, orders to pack and follow-ups due appear here." /></Card>}
        </section>
      </>}
      {report.data && <Reports data={report.data} currency={currency} />}
    </div>
  </>
}
