import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, fetchSpeech, streamTurn } from './api'

afterEach(() => vi.unstubAllGlobals())

it('returns the speech provider error instead of hiding why playback fell back', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({
    detail: 'Fish Audio rejected the API key (401). Check FISH_API_KEY in .env',
  }, { status: 503 })))
  await expect(fetchSpeech('session', 'Hello.', new AbortController().signal))
    .rejects.toThrow('Fish Audio rejected the API key (401)')
})

describe('dashboard API interactions', () => {
  it('sends stock and price updates as JSON and loads catalog filters through the proxy path', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ quantity: 18, price_paise: 90000 })))
    vi.stubGlobal('fetch', fetchMock)
    await api('/products/101', 'PUT', { quantity: 18, price_paise: 90000 })
    expect(fetchMock).toHaveBeenCalledWith('/api/products/101', expect.objectContaining({
      method: 'PUT', body: '{"quantity":18,"price_paise":90000}',
    }))
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ items: [], total: 0 })))
    await api('/products?q=wireless&stock=low&page=2')
    expect(fetchMock).toHaveBeenLastCalledWith('/api/products?q=wireless&stock=low&page=2', expect.objectContaining({ method: 'GET' }))
  })

  it('retains available inventory in API errors for failed quotations', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      detail: 'Wireless Keyboard has 18 available', data: { available_quantity: 18 },
    }), { status: 409 })))
    await expect(api('/quotations/calculate', 'POST', { items: [{ product_id: 101, quantity: 25 }] }))
      .rejects.toMatchObject({ message: 'Wireless Keyboard has 18 available', data: { available_quantity: 18 } })
  })
})

describe('live events', () => {
  it('dispatches split SSE frames and waits for a final response', async () => {
    const encoder = new TextEncoder()
    const response = new Response(new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode('event: tool\ndata: {"tool":"check_'))
        controller.enqueue(encoder.encode('inventory"}\n\n: ping\n\nevent: final\ndata: {"message":"Ready"}\n\n'))
        controller.close()
      },
    }))
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response))
    const received = vi.fn()
    await streamTurn('session', 'Check stock', 'request-id', received, new AbortController().signal)
    expect(received.mock.calls).toEqual([['tool', { tool: 'check_inventory' }], ['final', { message: 'Ready' }]])
  })

  it('reports an unavailable model without synthesizing a response', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(
      'event: error\ndata: {"message":"Model provider is unreachable"}\n\n',
    )))
    const received = vi.fn()
    await expect(streamTurn('session', 'Check stock', 'request-id', received, new AbortController().signal))
      .rejects.toThrow('Model provider is unreachable')
    expect(received).not.toHaveBeenCalled()
  })
})
