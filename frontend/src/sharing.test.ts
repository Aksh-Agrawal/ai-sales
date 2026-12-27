import { afterEach, expect, it, vi } from 'vitest'
import { api } from './api'
import { whatsappNumber } from './Quotations'

afterEach(() => vi.unstubAllGlobals())

it('adds the country code only when the number is clearly Indian', () => {
  expect(whatsappNumber('+447700900123', 'INR')).toBe('447700900123')
  expect(whatsappNumber('9000000001', 'INR')).toBe('919000000001')
  expect(whatsappNumber('9000000001', 'USD')).toBe('')
  expect(whatsappNumber(null, 'INR')).toBe('')
})

it('announces an ended sign-in, but not a wrong password', async () => {
  const dispatchEvent = vi.fn()
  vi.stubGlobal('window', { dispatchEvent })
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail: 'Sign in to continue' }, { status: 401 })))
  await expect(api('/login', 'POST', {})).rejects.toMatchObject({ status: 401 })
  expect(dispatchEvent).not.toHaveBeenCalled()
  await expect(api('/orders')).rejects.toThrow('Sign in to continue')
  expect(dispatchEvent).toHaveBeenCalledOnce()
})
