import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createTurnAcknowledgementScheduler } from './turnAcknowledgement'

describe('spoken turn acknowledgments', () => {
  let scheduleTurnAcknowledgement: ReturnType<typeof createTurnAcknowledgementScheduler>
  beforeEach(() => {
    vi.useFakeTimers()
    scheduleTurnAcknowledgement = createTurnAcknowledgementScheduler()
  })
  afterEach(() => vi.useRealTimers())

  it('stays quiet when a catalog result comes back promptly', () => {
    const announce = vi.fn()
    const turn = scheduleTurnAcknowledgement('en-IN', announce)
    turn.toolStarted('search_products')
    vi.advanceTimersByTime(200)
    turn.toolFinished()
    vi.advanceTimersByTime(200)
    turn.cancel()
    vi.advanceTimersByTime(3000)
    expect(announce).not.toHaveBeenCalled()
  })

  it('acknowledges a search once even when the turn uses several tools', () => {
    const announce = vi.fn()
    const turn = scheduleTurnAcknowledgement('en-IN', announce)
    turn.toolStarted('search_products')
    vi.advanceTimersByTime(800)
    expect(announce).toHaveBeenCalledWith("I'll look for models that fit.")
    turn.toolFinished()
    turn.toolStarted('check_inventory')
    vi.advanceTimersByTime(3000)
    expect(announce).toHaveBeenCalledOnce()
  })

  it.each([
    ['en-IN', 'check_inventory', "I'll check what's in stock."],
    ['en-US', 'compare_products', "I'll compare those models for you."],
    ['en-IN', 'calculate_quotation', "I'm working out the total."],
    ['en-IN', 'create_quotation', "I'm putting the quote together."],
    ['en-IN', 'get_discount_rules', "I'll see which discounts apply."],
    ['en-IN', 'get_business_policy', "I'll look up our policy on that."],
    ['hi-IN', 'check_inventory', 'मैं देखती हूँ कि स्टॉक में क्या है।'],
  ])('describes %s tool %s while it is running', (language, tool, expected) => {
    const announce = vi.fn()
    const turn = scheduleTurnAcknowledgement(language, announce)
    turn.toolStarted(tool)
    vi.advanceTimersByTime(800)
    expect(announce).toHaveBeenCalledExactlyOnceWith(expected)
  })

  it('uses the actual tool when planning finishes after the initial delay', () => {
    const announce = vi.fn()
    const turn = scheduleTurnAcknowledgement('en-IN', announce)
    vi.advanceTimersByTime(1300)
    expect(announce).not.toHaveBeenCalled()
    turn.toolStarted('find_alternative_products')
    expect(announce).toHaveBeenCalledExactlyOnceWith("I'll see what else could work.")
  })

  it('uses neutral wording when the tool already finished and the reply is still pending', () => {
    const announce = vi.fn()
    const turn = scheduleTurnAcknowledgement('en-IN', announce)
    turn.toolStarted('calculate_quotation')
    turn.toolFinished()
    vi.advanceTimersByTime(2400)
    expect(announce).toHaveBeenCalledExactlyOnceWith("I'm working on your answer.")
  })

  it('uses the call language without implying an unstarted lookup', () => {
    const announce = vi.fn()
    scheduleTurnAcknowledgement('hi-IN', announce)
    vi.advanceTimersByTime(800)
    expect(announce).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1600)
    expect(announce).toHaveBeenCalledExactlyOnceWith('मैं आपका जवाब तैयार कर रही हूँ।')
  })

  it('varies the wording across repeated checks without changing the topic', () => {
    const announce = vi.fn()
    for (const tool of ['check_inventory', 'search_products', 'check_inventory']) {
      scheduleTurnAcknowledgement('en-IN', announce).toolStarted(tool)
      vi.advanceTimersByTime(800)
    }
    expect(announce.mock.calls).toEqual([
      ["I'll check what's in stock."],
      ["I'll look for models that fit."],
      ["I'm checking how many we have available."],
    ])
  })
})
