const MP3_TYPE = 'audio/mpeg'

export type SpeechAudio = { element: HTMLAudioElement; url: string }

export async function playSpeechResponse(response: Response, signal: AbortSignal, attach: (audio: SpeechAudio) => void) {
  const media = createMp3MediaSource(response)
  const audio = media ?? await response.blob()
  signal.throwIfAborted()
  const url = URL.createObjectURL(audio)
  const element = new Audio(url)
  attach({ element, url })
  await Promise.all([element.play(), media && response.body ? fillSpeech(media, response.body, signal) : undefined])
}

export function releaseSpeechAudio({ element, url }: SpeechAudio) {
  element.onended = element.onerror = element.onplaying = null
  element.pause()
  URL.revokeObjectURL(url)
}

export function createMp3MediaSource(response: Response) {
  return response.body && typeof MediaSource !== 'undefined' && MediaSource.isTypeSupported(MP3_TYPE)
    ? new MediaSource()
    : null
}

function waitFor(target: EventTarget, event: string, signal: AbortSignal, start?: () => void) {
  signal.throwIfAborted()
  return new Promise<void>((resolve, reject) => {
    function settle(cause?: unknown) {
      target.removeEventListener(event, ready)
      target.removeEventListener('error', failed)
      signal.removeEventListener('abort', abort)
      if (cause) reject(cause)
      else resolve()
    }
    const ready = () => settle()
    const failed = () => settle(new Error('Could not decode the speech stream'))
    const abort = () => settle(signal.reason)
    target.addEventListener(event, ready, { once: true })
    target.addEventListener('error', failed, { once: true })
    signal.addEventListener('abort', abort, { once: true })
    try { start?.() } catch (cause) { settle(cause) }
  })
}

export async function fillSpeech(source: MediaSource, stream: ReadableStream<Uint8Array>, signal: AbortSignal) {
  const reader = stream.getReader()
  try {
    if (source.readyState !== 'open') await waitFor(source, 'sourceopen', signal)
    const buffer = source.addSourceBuffer(MP3_TYPE)
    while (true) {
      signal.throwIfAborted()
      const chunk = await reader.read()
      if (chunk.done) break
      const bytes = new Uint8Array(chunk.value)
      await waitFor(buffer, 'updateend', signal, () => buffer.appendBuffer(bytes))
    }
    signal.throwIfAborted()
    if (source.readyState === 'open') source.endOfStream()
  } finally {
    void reader.cancel().catch(() => undefined)
  }
}
