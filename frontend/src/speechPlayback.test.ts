import { describe, expect, it, vi } from 'vitest'
import { fillSpeech } from './speechPlayback'

describe('progressive voice playback', () => {
  it('appends the first chunk while the audio response is still open', async () => {
    let appendedFirst!: () => void
    const firstChunk = new Promise<void>(resolve => { appendedFirst = resolve })
    const buffer = new EventTarget()
    const appendBuffer = vi.fn(() => {
      buffer.dispatchEvent(new Event('updateend'))
      appendedFirst()
    })
    const endOfStream = vi.fn()
    const source = {
      readyState: 'open',
      addSourceBuffer: vi.fn(() => Object.assign(buffer, { appendBuffer })),
      endOfStream,
    } as unknown as MediaSource
    let controller!: ReadableStreamDefaultController<Uint8Array>
    const stream = new ReadableStream<Uint8Array>({
      start(value) { controller = value },
    })

    const done = fillSpeech(source, stream, new AbortController().signal)
    controller.enqueue(new Uint8Array([1, 2]))
    await firstChunk
    expect(appendBuffer).toHaveBeenCalledWith(new Uint8Array([1, 2]))
    expect(endOfStream).not.toHaveBeenCalled()
    controller.enqueue(new Uint8Array([3, 4]))
    controller.close()
    await done
    expect(appendBuffer).toHaveBeenLastCalledWith(new Uint8Array([3, 4]))
    expect(endOfStream).toHaveBeenCalledOnce()
  })

  it('cancels the response when playback is interrupted before the source opens', async () => {
    const cancel = vi.fn()
    const stream = new ReadableStream<Uint8Array>({ cancel })
    const source = Object.assign(new EventTarget(), { readyState: 'closed' }) as unknown as MediaSource
    const controller = new AbortController()
    const done = fillSpeech(source, stream, controller.signal)
    controller.abort()
    await expect(done).rejects.toMatchObject({ name: 'AbortError' })
    expect(cancel).toHaveBeenCalledOnce()
  })
})
