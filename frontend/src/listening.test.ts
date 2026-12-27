import { describe, expect, it } from 'vitest'
import { draftText, emptyDraft, millisecondsUntilSend, recognitionEnded, updateDraft } from './listening'

const segment = (transcript: string, isFinal = true) => ({ 0: { transcript }, isFinal })

describe('voice turn buffering', () => {
  it('keeps a final fragment open during a one-second gap and includes the continuation', () => {
    const beginning = updateDraft(emptyDraft(), [segment('I want to know')], 100)
    expect(millisecondsUntilSend(beginning, 1100)).toBeGreaterThan(0)
    const complete = updateDraft(beginning, [segment('I want to know'), segment('which keyboards you have')], 1400)
    expect(draftText(complete)).toBe('I want to know which keyboards you have')
    expect(millisecondsUntilSend(complete, 2499)).toBeGreaterThan(0)
    expect(millisecondsUntilSend(complete, 2500)).toBe(0)
  })

  it('preserves text across recognition restarts and holds unfinished sentences longer', () => {
    const partial = updateDraft(emptyDraft(), [segment('I need a keyboard with')], 100)
    const restarted = recognitionEnded(partial)
    expect(millisecondsUntilSend(restarted, 2100)).toBeGreaterThan(0)
    const complete = updateDraft(restarted, [segment('a number pad')], 2400)
    expect(draftText(complete)).toBe('I need a keyboard with a number pad')
    expect(millisecondsUntilSend(complete, 3500)).toBe(0)
  })

  it('replaces interim text and ignores repeated recognition snapshots', () => {
    const first = updateDraft(emptyDraft(), [segment('what keys', false)], 100)
    const final = updateDraft(first, [segment('what keyboards')], 200)
    expect(updateDraft(final, [segment('what keyboards')], 750)).toEqual(final)
    expect(draftText(final)).toBe('what keyboards')
    expect(millisecondsUntilSend(emptyDraft(), 1000)).toBeNull()
  })

  it('does not restart the quiet countdown when existing words become final', () => {
    const interim = updateDraft(emptyDraft(), [segment('How much is the keyboard', false)], 100)
    const finalized = updateDraft(interim, [segment('How much is the keyboard')], 900)
    expect(millisecondsUntilSend(finalized, 900)).toBe(300)
  })
})
