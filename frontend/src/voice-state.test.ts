import { describe, expect, it } from 'vitest'
import { advance, microphoneLevel } from './voice-state'

describe('voice lifecycle', () => {
  it('moves through the supported call and tool states', () => {
    expect(advance('Idle', 'Connecting')).toBe('Connecting')
    expect(advance('Connecting', 'Speaking')).toBe('Speaking')
    expect(advance('Speaking', 'Listening')).toBe('Listening')
    expect(advance('Listening', 'Processing')).toBe('Processing')
    expect(advance('Processing', 'Executing tools')).toBe('Executing tools')
    expect(advance('Executing tools', 'Speaking')).toBe('Speaking')
    expect(advance('Speaking', 'Interrupted')).toBe('Interrupted')
    expect(advance('Interrupted', 'Listening')).toBe('Listening')
    expect(advance('Listening', 'Disconnected')).toBe('Disconnected')
  })

  it('rejects late tool callbacks after disconnection and supports a new call', () => {
    expect(advance('Disconnected', 'Speaking')).toBe('Disconnected')
    expect(advance('Disconnected', 'Connecting')).toBe('Connecting')
    expect(advance('Error', 'Processing')).toBe('Processing')
  })

  it('computes the RMS level from the input frames', () => {
    expect(microphoneLevel(new Float32Array(20))).toBe(0)
    expect(microphoneLevel(Float32Array.of(-.5, .5, -.5, .5))).toBe(.5)
  })
})
