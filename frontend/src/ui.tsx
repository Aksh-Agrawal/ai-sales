import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { AlertCircle, ArrowUpRight, Check, Database, LoaderCircle, X } from 'lucide-react'
import { api, dateTime, messageFrom, money, percent, type Calculation, type Trace } from './api'

export function useResource<T>(path: string) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const request = new AbortController()
    setError('')
    api<T>(path, 'GET', undefined, request.signal).then(value => {
      if (!request.signal.aborted) setData(value)
    }).catch(cause => {
      if (!request.signal.aborted) setError(messageFrom(cause))
    })
    return () => request.abort()
  }, [path, revision])
  return { data, error, refresh: () => setRevision(value => value + 1) }
}

export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="page-title"><h1>{title}</h1>{children && <div className="actions">{children}</div>}</div>
}
export function Card({ children, title, description, action, className = '' }: {
  children: ReactNode; title?: string; description?: string; action?: ReactNode; className?: string
}) {
  return <section className={`card ${className}`}>{title && <div className="card-title">
    <div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}
  </div>}{children}</section>
}
export function Empty({ title, detail }: { title: string; detail?: string }) {
  return <div className="empty"><strong>{title}</strong>{detail && <span>{detail}</span>}</div>
}
export function ErrorNote({ message }: { message: string }) {
  return message ? <div className="error-note" role="alert"><AlertCircle size={17} /><span>{message}</span></div> : null
}
export function Loading({ text = 'Loading data…' }: { text?: string }) {
  return <div className="empty" role="status"><LoaderCircle className="spin" size={23} /><span>{text}</span></div>
}
export function Badge({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'good' | 'warn' | 'bad' | 'accent' }) {
  return <span className={`badge ${tone}`}>{children}</span>
}
export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}</label>
}
export function Json({ value }: { value: unknown }) {
  return <pre className="json">{JSON.stringify(value, null, 2)}</pre>
}
export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])
  return <dialog ref={dialog} className="modal" aria-labelledby={id} onCancel={event => { event.preventDefault(); onClose() }}>
    <div className="modal-heading"><h2 id={id}>{title}</h2><button className="icon-btn" aria-label="Close dialog" onClick={onClose}><X size={19} /></button></div>
    <div className="modal-body">{children}</div>
  </dialog>
}

export function Rail({ steps, current, stopped }: { steps: string[]; current: string; stopped?: string }) {
  const at = steps.indexOf(current)
  return <ol className={`rail ${stopped ? 'stopped' : ''}`}>{stopped
    ? <li className="current" aria-current="step"><X size={15} aria-hidden="true" />{stopped}</li>
    : steps.map((name, index) => <li key={name} className={index < at ? 'done' : index === at ? 'current' : ''} aria-current={index === at ? 'step' : undefined}>
      {index <= at && <Check size={15} aria-hidden="true" />}{name}</li>)}</ol>
}

export function Confirm({ title, description, button, tone = 'danger', children, onClose, onConfirm }: {
  title: string; description: string; button: string; tone?: 'danger' | 'primary'; children?: ReactNode; onClose: () => void; onConfirm: () => Promise<void>
}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return <Modal title={title} onClose={onClose}><p className="muted">{description}</p>{children}<ErrorNote message={error} />
    <div className="actions modal-actions"><button className="btn" onClick={onClose}>Cancel</button>
      <button className={`btn ${tone}`} disabled={busy} onClick={async () => {
        setBusy(true); setError('')
        try { await onConfirm(); onClose() } catch (cause) { setError(messageFrom(cause)); setBusy(false) }
      }}>{busy ? 'Working…' : button}</button></div></Modal>
}

export function TraceRow({ event }: { event: Trace }) {
  return <details className="trace-row">
    <summary><span className={`trace-mark ${event.success ? 'good' : 'bad'}`}>{event.success ? <Check size={14} /> : <X size={14} />}</span>
      <span><strong>{event.tool}</strong><small>{event.table_names || 'Tool registry'} · {dateTime(event.created_at)}</small></span>
      <Badge tone={event.success ? 'good' : 'bad'}>{event.success ? 'Success' : 'Failed'}</Badge><span className="trace-time">{event.duration_ms} ms</span>
    </summary>
    <div className="trace-detail"><p><Database size={14} /> {event.query_description}</p>
      <p>{event.matches === null ? '—' : `${event.matches} matching records`} · {event.provider} / {event.model} · Session {event.session_id}</p>
      <h4>Arguments</h4><Json value={event.arguments} /><h4>Result</h4><Json value={event.result} />
    </div>
  </details>
}

export function QuoteBreakdown({ quote }: { quote: Calculation }) {
  const fmt = (value: number) => money(value, quote.currency)
  return <div className="quote-breakdown">
    {quote.items.map(line => <div className="quote-line" key={line.product_id}>
      <div><strong>{line.name}</strong><span>{line.quantity} × {fmt(line.unit_price_paise)} · {line.sku}</span></div>
      <Badge tone="accent">{percent(line.discount_bps)} discount</Badge>
      {line.next_tier && <div className="next-tier"><ArrowUpRight size={16} /><span>
        Add {line.next_tier.additional_units} to unlock {percent(line.next_tier.discount_bps)} at {line.next_tier.quantity} units. {fmt(line.next_tier.before_tax_paise)} before tax.
      </span></div>}
    </div>)}
    <dl className="money-list">
      <div><dt>Subtotal</dt><dd>{fmt(quote.subtotal_paise)}</dd></div>
      <div><dt>Discount</dt><dd>−{fmt(quote.discount_paise)}</dd></div>
      <div><dt>Before tax</dt><dd>{fmt(quote.subtotal_paise - quote.discount_paise)}</dd></div>
      <div><dt>Tax</dt><dd>{fmt(quote.tax_paise)}</dd></div>
      <div className="money-total"><dt>Total</dt><dd>{fmt(quote.total_paise)}</dd></div>
    </dl>
  </div>
}
