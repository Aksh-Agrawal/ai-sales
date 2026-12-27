export class ApiError extends Error {
  constructor(message: string, public data: unknown = null, public status = 0) { super(message) }
}

async function error(response: Response) {
  const data = await response.json().catch(() => ({}))
  const message = typeof data.detail === 'string' ? data.detail
    : Array.isArray(data.detail) ? data.detail.map((field: { loc: string[]; msg: string }) => field.loc.slice(1).join('.') + ': ' + field.msg).join('. ')
    : `Backend returned HTTP ${response.status}`
  return new ApiError(message, data.data, response.status)
}

export async function api<T>(path: string, method = 'GET', data?: unknown, signal?: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch('/api' + path, {
      method, signal,
      headers: data instanceof FormData || data === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: data instanceof FormData ? data : data === undefined ? undefined : JSON.stringify(data),
    })
  } catch (cause) {
    if (cause instanceof Error && cause.name === 'AbortError') throw cause
    throw new ApiError('Could not reach the backend. Check that BizVoice is running.')
  }
  if (response.status === 401 && path !== '/login') window.dispatchEvent(new Event('bizvoice-signed-out'))
  if (!response.ok) throw await error(response)
  return response.json()
}

export async function streamTurn(session: string, input: string, requestId: string,
  onEvent: (event: string, value: unknown) => void, signal: AbortSignal) {
  const response = await fetch(`/api/sessions/${session}/turn`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: input, request_id: requestId }), signal,
  })
  if (!response.ok) throw await error(response)
  const reader = response.body?.getReader()
  if (!reader) throw new ApiError('The backend returned no event stream')
  const decoder = new TextDecoder()
  let buffer = ''
  let completed = false
  try {
    while (true) {
      const chunk = await reader.read()
      if (chunk.done) break
      buffer += decoder.decode(chunk.value, { stream: true })
      const frames = buffer.split('\n\n')
      buffer = frames.pop() ?? ''
      for (const frame of frames) {
        const name = frame.split('\n').find(line => line.startsWith('event: '))?.slice(7)
        const data = frame.split('\n').find(line => line.startsWith('data: '))?.slice(6)
        if (!name || !data) continue
        if (name === 'error') {
          const issue = JSON.parse(data)
          throw new ApiError(issue.message, issue.data)
        }
        if (name === 'final') completed = true
        onEvent(name, JSON.parse(data))
      }
    }
    if (!completed) throw new ApiError('The live connection ended before the agent replied')
  } finally {
    void reader.cancel().catch(() => undefined)
  }
}

export async function fetchSpeech(session: string, text: string, signal: AbortSignal) {
  const response = await fetch(`/api/sessions/${session}/speech`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }), signal,
  })
  if (!response.ok) {
    const issue = await error(response)
    if (response.status === 404 && issue.message === 'Not Found') {
      throw new ApiError('BizVoice could not find the speech endpoint. Restart the backend')
    }
    throw issue
  }
  return response
}

export type Product = {
  id: number; sku: string; name: string; category: string; category_id: number; brand: string
  description: string; specs: string; price_paise: number; quantity: number; moq: number
  low_stock: number; gst_bps: number; active: boolean; updated_at: string; history?: Movement[]
}
export type Movement = { id: number; previous: number; quantity: number; previous_price_paise: number; price_paise: number; reason: string; created_at: string }
export type Category = { id: number; name: string }
export type ProductPage = { items: Product[]; total: number; page: number; size: number }
export type Rule = { id: number; name: string; category_id: number | null; product_id: number | null
  min_quantity: number; max_quantity: number | null; discount_bps: number; starts_on: string | null; ends_on: string | null; active: boolean }
export type Item = { product_id: number; quantity: number }
export type QuoteLine = Item & {
  name: string; sku: string; unit_price_paise: number; available_quantity: number; subtotal_paise: number
  discount_bps: number; discount_paise: number; tax_paise: number; total_paise: number; before_tax_paise: number
  rule_ids: number[]; next_tier: { quantity: number; additional_units: number; discount_bps: number; before_tax_paise: number } | null
}
export type Calculation = { items: QuoteLine[]; currency: string; subtotal_paise: number; discount_paise: number; before_tax_paise?: number; tax_paise: number; total_paise: number }
export type Customer = { id: number; name: string; email: string | null; phone: string | null; company: string; created_at: string }
export type Quotation = Calculation & {
  id: string; customer_id: number | null; customer_snapshot: Contact; business_snapshot: BusinessCard
  status: string; created_at: string; expires_at: string; sent_at: string | null; decision_note: string | null; order_id: number | null
}
export type Contact = Omit<Customer, 'id' | 'created_at'>
export type BusinessCard = { name: string; contact: string }
export type OrderSummary = {
  id: number; quotation_id: string; status: string; tracking: string; created_at: string; customer_snapshot: Contact; currency: string
  total_paise: number; paid_paise: number; balance_paise: number; payment_status: string
}
export type Order = OrderSummary & {
  items: QuoteLine[]; tax_paise: number
  payments: { id: number; amount_paise: number; method: string; reference: string; created_at: string }[]
  events: { id: number; status: string; note: string; created_at: string }[]
}
export type CustomerView = {
  id: string; status: string; currency: string; created_at: string; expires_at: string; business: BusinessCard; customer_name: string
  subtotal_paise: number; discount_paise: number; tax_paise: number; total_paise: number
  items: Pick<QuoteLine, 'name' | 'sku' | 'quantity' | 'unit_price_paise' | 'discount_bps' | 'total_paise'>[]
  order: null | Pick<OrderSummary, 'id' | 'status' | 'tracking' | 'paid_paise' | 'balance_paise' | 'payment_status'> & {
    events: { status: string; created_at: string }[]; payment_details: string
  }
}
export type Task = { kind: string; title: string; detail: string; href: string; value_paise: number | null }
export type Today = { currency: string; tasks: Task[]; pipeline: { name: string; count: number; value_paise: number; href: string }[] }
export type Lead = {
  id: number; customer_id: number; customer: Customer; requirements: string; budget_paise: number | null; interests: Item[]
  expected_purchase_date: string | null; follow_up_date: string | null; status: string; score: number; summary: string
  score_reasons: { reason: string; points: number }[]; quotation_id: string | null
}
export type Trace = {
  id: number; session_id: string; tool: string; arguments: Record<string, unknown>; result: Record<string, unknown>
  table_names: string; query_description: string; matches: number | null; duration_ms: number; success: boolean
  provider: string; model: string; created_at: string
}
export type Health = { connected: boolean; provider: string; model: string; message?: string }
export type Source = { chunk_id: number; document_id: number; source: string; page: number | null; score?: number; text?: string }
export type Message = { id?: number; role: 'user' | 'assistant'; content: string; sources?: Source[] }
export type Pending = { token: string; kind: 'create_customer' | 'create_quotation'; preview: Record<string, unknown>; expires_at: string }
export type AgentContext = {
  intent?: string; customer_id?: number; quotation_id?: string
  inventory?: { product_id: number; product_name: string; available_quantity: number; requested_quantity: number; unit_price_paise: number }
  cart?: { product_id: number; name: string; quantity: number }[]
}
export type Session = {
  id: string; started_at: string; ended_at: string | null; summary: Record<string, unknown>; intent?: string
  duration_seconds?: number; messages?: Message[]; events?: Trace[]; quotations?: Quotation[]; context?: AgentContext
}
export type Settings = {
  name: string; description: string; industry: string; contact: string; hours: string; currency: string
  agent_name: string; greeting: string; personality: string; language: string; sales_policy: string; payment_details: string
  disabled_tools: string[]; available_tools: string[]; max_discount_bps: number; stack_discounts: boolean
  require_quote_approval: boolean; lead_intent_points: number; lead_budget_points: number
  lead_quantity_points: number; lead_timeline_points: number; lead_bulk_quantity: number
}
export type Point = { name: string; value: number }
export type Dashboard = {
  metrics: Record<string, number | null>; stock: Point[]; low_stock_products: Product[]
  requests: Point[]; enquiries: Point[]; sales: Point[]; leads: Point[]; tool_usage: Point[]; recent_activity: Trace[]
}

export function money(paise: number, currency = 'INR') {
  return new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', {
    style: 'currency', currency, minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2,
  }).format(paise / 100)
}
export const integer = (value: number) => new Intl.NumberFormat('en-IN').format(value)
export const percent = (bps: number) => `${bps / 100}%`
export const dateTime = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
export function messageFrom(cause: unknown) { return cause instanceof Error ? cause.message : 'The request failed' }
