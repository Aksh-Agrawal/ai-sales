import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Activity, Clock3, FileText, Mic, MicOff, Phone, PhoneOff, RefreshCw, Send, Square, Volume2, VolumeX } from 'lucide-react'
import { api, ApiError, fetchSpeech, messageFrom, money, streamTurn, type AgentContext, type Calculation, type Health, type Message, type Pending, type Session, type Source, type Trace } from './api'
import { Badge, Card, Empty, ErrorNote, PageTitle, QuoteBreakdown, TraceRow } from './ui'
import { draftText, emptyDraft, millisecondsUntilSend, recognitionEnded, updateDraft, type RecognitionResult } from './listening'
import { playSpeechResponse, releaseSpeechAudio, type SpeechAudio } from './speechPlayback'
import { createTurnAcknowledgementScheduler } from './turnAcknowledgement'
import { advance, microphoneLevel, type Phase } from './voice-state'

type RecognitionEvent = { results: ArrayLike<RecognitionResult> }
type Recognition = {
  lang: string; continuous: boolean; interimResults: boolean
  onresult: ((event: RecognitionEvent) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void; abort: () => void
}
type VoiceWindow = Window & { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition }
type Reply = { message: string; speech_text?: string; sources?: Source[]; pending: Pending | null; context: AgentContext; latency_ms?: number; model_calls?: number; model_ms?: number; model_issue?: string; event?: Trace }
const VOICE_LABELS = { fish: 'Fish Audio', sarvam: 'Sarvam', browser: 'Browser voice' }
type VoiceProvider = keyof typeof VOICE_LABELS
type LookupSpeech = { started: boolean; request?: AbortController; audio?: SpeechAudio; startupTimer?: number }
const CLOUD_PLAYBACK_START_MS = 3200
const ACTIVE_CALL = 'bizvoice-active-call'
const recognizer = () => (window as VoiceWindow).SpeechRecognition ?? (window as VoiceWindow).webkitSpeechRecognition
const duration = (seconds: number) => `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`

export function Voice({ health, healthError, refreshHealth, currency, onEnded }: {
  health?: Health; healthError: string; refreshHealth: () => void; currency: string; onEnded: () => void
}) {
  const [state, setState] = useState<Phase>('Idle')
  const phase = useRef<Phase>('Idle')
  const [session, setSession] = useState('')
  const sessionRef = useRef('')
  const [started, setStarted] = useState(0)
  const [seconds, setSeconds] = useState(0)
  const [messages, setMessages] = useState<Message[]>([])
  const [events, setEvents] = useState<Trace[]>([])
  const [eventTool, setEventTool] = useState('')
  const [lookupStatus, setLookupStatus] = useState('')
  const [scheduleAcknowledgement] = useState(createTurnAcknowledgementScheduler)
  const [text, setText] = useState('')
  const [interim, setInterim] = useState('')
  const [autoSend, setAutoSend] = useState(true)
  const [speakerSource, setSpeakerSource] = useState(VOICE_LABELS.browser)
  const [error, setError] = useState('')
  const [audioError, setAudioError] = useState('')
  const [playbackError, setPlaybackError] = useState('')
  const [muted, setMuted] = useState(false)
  const [speakerMuted, setSpeakerMuted] = useState(false)
  const [volume, setVolume] = useState(.85)
  const [latency, setLatency] = useState<number>()
  const [audioStartMs, setAudioStartMs] = useState<number>()
  const [modelTiming, setModelTiming] = useState<{ calls: number; ms: number; issue?: string }>()
  const [speechTurnMs, setSpeechTurnMs] = useState<number>()
  const [listeningDelayMs, setListeningDelayMs] = useState<number>()
  const [context, setContext] = useState<AgentContext>({})
  const [quotation, setQuotation] = useState<Calculation>()
  const [pending, setPending] = useState<Pending | null>(null)
  const [ending, setEnding] = useState(false)
  const [resumable, setResumable] = useState(() => sessionStorage.getItem(ACTIVE_CALL) ?? '')
  const language = useRef('en-IN')
  const recognition = useRef<Recognition | null>(null)
  const srBlocked = useRef(false)
  const muteRef = useRef(false)
  const output = useRef({ muted: false, volume: .85 })
  const stream = useRef<MediaStream | null>(null)
  const audio = useRef<AudioContext | null>(null)
  const generation = useRef(0)
  const speech = useRef(0)
  const acknowledgement = useRef<LookupSpeech | null>(null)
  const animation = useRef(0)
  const restart = useRef(0)
  const sendTimer = useRef(0)
  const draft = useRef(emptyDraft())
  const autoSendRef = useRef(true)
  const voiceStartedAt = useRef(0)
  const voiceProvider = useRef<VoiceProvider>('browser')
  const voiceFetch = useRef<AbortController | null>(null)
  const playback = useRef<SpeechAudio | null>(null)
  const turn = useRef<AbortController | null>(null)
  const meter = useRef<HTMLMeterElement>(null)
  const lastMessage = useRef<HTMLDivElement>(null)

  function move(next: Phase) {
    phase.current = advance(phase.current, next)
    setState(phase.current)
  }

  function stopListening() {
    window.clearTimeout(restart.current)
    window.clearTimeout(sendTimer.current)
    const instance = recognition.current
    recognition.current = null
    if (instance) {
      instance.onend = instance.onerror = instance.onresult = null
      try { instance.abort() } catch { /* Recognition already stopped. */ }
    }
    draft.current = emptyDraft()
    voiceStartedAt.current = 0
    setInterim('')
  }

  function submitDraft() {
    const value = draftText(draft.current)
    if (value && phase.current === 'Listening') void send(value, draft.current.lastActivity)
  }

  function scheduleDraft() {
    window.clearTimeout(sendTimer.current)
    if (!autoSendRef.current || phase.current !== 'Listening') return
    const remaining = millisecondsUntilSend(draft.current, performance.now())
    if (remaining === null) return
    if (remaining > 0) sendTimer.current = window.setTimeout(scheduleDraft, remaining)
    else submitDraft()
  }

  function listen() {
    if (recognition.current || !sessionRef.current || muteRef.current || srBlocked.current || phase.current !== 'Listening') return
    const BrowserRecognition = recognizer()
    if (!BrowserRecognition) {
      setAudioError('Speech recognition is unavailable in this browser. Use the text input to continue.')
      return
    }
    const instance = new BrowserRecognition()
    instance.lang = language.current
    instance.interimResults = true
    instance.continuous = true
    instance.onresult = event => {
      if (recognition.current !== instance) return
      draft.current = updateDraft(draft.current, event.results, performance.now())
      setInterim(draftText(draft.current))
      scheduleDraft()
    }
    instance.onerror = event => {
      const recoverable = event.error === 'no-speech' || event.error === 'aborted'
      if (!recoverable) {
        srBlocked.current = true
        setAudioError(event.error === 'not-allowed'
          ? 'Microphone recognition permission was denied. Use the text input or change browser permissions.'
          : `Speech recognition reported “${event.error}”. Use the text input to continue.`)
      }
    }
    instance.onend = () => {
      if (recognition.current !== instance) return
      recognition.current = null
      draft.current = recognitionEnded(draft.current)
      scheduleDraft()
      if (!srBlocked.current && !muteRef.current && phase.current === 'Listening') restart.current = window.setTimeout(listen, 150)
    }
    recognition.current = instance
    try { instance.start() } catch {
      recognition.current = null
      setAudioError('Speech recognition failed to start. Use text to continue.')
    }
  }

  function resume() {
    if (!sessionRef.current) return
    move('Listening')
    listen()
  }

  function stopAcknowledgement() {
    const current = acknowledgement.current
    if (!current) return
    acknowledgement.current = null
    window.clearTimeout(current.startupTimer)
    current.request?.abort()
    if (current.audio) releaseSpeechAudio(current.audio)
    if (!current.request) window.speechSynthesis?.cancel()
  }

  function browserUtterance(text: string) {
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = language.current
    utterance.volume = output.current.volume
    utterance.rate = .98
    return utterance
  }

  async function announceLookup(message: string) {
    setLookupStatus(message)
    if (output.current.muted || !output.current.volume) return
    const lookup: LookupSpeech = { started: false }
    const finished = () => {
      if (acknowledgement.current === lookup) stopAcknowledgement()
    }
    if (voiceProvider.current !== 'browser') {
      const request = new AbortController()
      lookup.request = request
      acknowledgement.current = lookup
      lookup.startupTimer = window.setTimeout(finished, CLOUD_PLAYBACK_START_MS)
      try {
        const response = await fetchSpeech(sessionRef.current, message, request.signal)
        await playSpeechResponse(response, request.signal, audio => {
          lookup.audio = audio
          audio.element.volume = output.current.volume
          audio.element.onplaying = () => {
            lookup.started = true
            window.clearTimeout(lookup.startupTimer)
          }
          audio.element.onended = audio.element.onerror = finished
        })
      } catch {
        finished()
      }
      return
    }
    if (!window.speechSynthesis || typeof SpeechSynthesisUtterance === 'undefined') return
    const utterance = browserUtterance(message)
    acknowledgement.current = lookup
    utterance.onstart = () => { lookup.started = true }
    utterance.onend = utterance.onerror = () => {
      if (acknowledgement.current === lookup) acknowledgement.current = null
    }
    window.speechSynthesis.speak(utterance)
  }

  function stopPlayback(keepAcknowledgement = false) {
    speech.current++
    voiceFetch.current?.abort()
    voiceFetch.current = null
    if (playback.current) {
      releaseSpeechAudio(playback.current)
      playback.current = null
    }
    if (!keepAcknowledgement && acknowledgement.current) stopAcknowledgement()
    else if (!acknowledgement.current) window.speechSynthesis?.cancel()
  }

  function interrupt() {
    const wasSpeaking = phase.current === 'Speaking'
    stopPlayback()
    if (wasSpeaking) {
      move('Interrupted')
      window.setTimeout(() => { if (phase.current === 'Interrupted') resume() }, 0)
    }
  }

  async function speak(value: string, turnStartedAt?: number) {
    stopListening()
    stopPlayback(acknowledgement.current?.started)
    setPlaybackError('')
    setAudioStartMs(undefined)
    setSpeechTurnMs(undefined)
    const requestedAt = performance.now()
    const text = value.replace(/[*#_`]/g, '').trim()
    if (!text || output.current.muted || output.current.volume === 0) {
      stopAcknowledgement()
      resume()
      return
    }
    move('Speaking')
    const id = speech.current
    const recordPlaybackStart = () => {
      if (id !== speech.current) return
      const now = performance.now()
      setAudioStartMs(Math.round(now - requestedAt))
      if (turnStartedAt !== undefined) setSpeechTurnMs(Math.round(now - turnStartedAt))
    }
    const finished = () => {
      if (id !== speech.current) return
      stopPlayback()
      resume()
    }
    if (voiceProvider.current !== 'browser' && sessionRef.current) {
      const sourceLabel = VOICE_LABELS[voiceProvider.current]
      setSpeakerSource(sourceLabel)
      const request = new AbortController()
      voiceFetch.current = request
      let startedPlaying = false
      let startupTimer: number | undefined
      try {
        const startupDeadline = new Promise<never>((_, reject) => {
          startupTimer = window.setTimeout(() => reject(new Error(`${sourceLabel} took too long to start`)), CLOUD_PLAYBACK_START_MS)
        })
        const playCloudSpeech = async () => {
          const response = await fetchSpeech(sessionRef.current, text.slice(0, 480), request.signal)
          await playSpeechResponse(response, request.signal, audio => {
            const { element } = audio
            playback.current = audio
            element.volume = output.current.volume
            element.muted = Boolean(acknowledgement.current)
            element.onended = finished
            element.onplaying = () => {
              if (id !== speech.current || startedPlaying) return
              startedPlaying = true
              window.clearTimeout(startupTimer)
              stopAcknowledgement()
              element.muted = false
              recordPlaybackStart()
            }
            element.onerror = () => {
              if (id === speech.current && startedPlaying) {
                setPlaybackError(`${sourceLabel} playback stopped. The full reply is in the transcript.`)
                finished()
              }
            }
          })
        }
        await Promise.race([playCloudSpeech(), startupDeadline])
        return
      } catch (cause) {
        if (id !== speech.current || request.signal.aborted) return
        if (startedPlaying) {
          setPlaybackError(`${sourceLabel} playback stopped. The full reply is in the transcript.`)
          finished()
          return
        }
        request.abort()
        if (playback.current) {
          releaseSpeechAudio(playback.current)
          playback.current = null
        }
        const detail = messageFrom(cause)
        setPlaybackError(`${detail}. Using the browser voice for this reply.`)
      } finally {
        window.clearTimeout(startupTimer)
        if (voiceFetch.current === request) voiceFetch.current = null
      }
    }
    if (id !== speech.current) return
    stopAcknowledgement()
    const synthesis = window.speechSynthesis
    if (!synthesis || typeof SpeechSynthesisUtterance === 'undefined') { finished(); return }
    setSpeakerSource(VOICE_LABELS.browser)
    const utterance = browserUtterance(text)
    utterance.onstart = recordPlaybackStart
    utterance.onend = finished
    utterance.onerror = () => {
      if (id === speech.current) setPlaybackError('Speech playback failed. The agent response is available in the transcript.')
      finished()
    }
    synthesis.speak(utterance)
  }

  function releaseAudio() {
    cancelAnimationFrame(animation.current)
    stream.current?.getTracks().forEach(track => track.stop())
    stream.current = null
    const current = audio.current
    audio.current = null
    if (current && current.state !== 'closed') void current.close().catch(() => undefined)
    if (meter.current) meter.current.value = 0
  }

  async function openMicrophone(callGeneration: number) {
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Microphone input requires localhost or HTTPS.')
      const source = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
      if (generation.current !== callGeneration) {
        source.getTracks().forEach(track => track.stop())
        return
      }
      stream.current = source
      source.getAudioTracks().forEach(track => { track.enabled = !muteRef.current })
      const context = new AudioContext()
      audio.current = context
      const analyser = context.createAnalyser()
      analyser.fftSize = 1024
      context.createMediaStreamSource(source).connect(analyser)
      const frame = new Float32Array(analyser.fftSize)
      void context.resume().catch(() => undefined)
      const render = () => {
        analyser.getFloatTimeDomainData(frame)
        const active = !muteRef.current && phase.current === 'Listening'
        const rms = active ? microphoneLevel(frame) : 0
        const time = performance.now()
        if (rms >= .018) {
          voiceStartedAt.current ||= time
          if (time - voiceStartedAt.current >= 60) draft.current.lastActivity = time
        } else {
          voiceStartedAt.current = 0
        }
        if (meter.current) meter.current.value = Math.min(1, rms * 5)
        animation.current = requestAnimationFrame(render)
      }
      render()
    } catch (cause) {
      if (generation.current === callGeneration) {
        releaseAudio()
        setAudioError(cause instanceof DOMException && cause.name === 'NotAllowedError'
          ? 'Microphone permission was denied. You can still use text input.'
          : `Microphone input is unavailable. ${messageFrom(cause)}`)
      }
    }
  }

  async function start(previous = '') {
    if (sessionRef.current || phase.current === 'Connecting') return
    const id = ++generation.current
    move('Connecting')
    setError(''); setAudioError(''); setPlaybackError(''); setMessages([]); setEvents([]); setContext({}); setQuotation(undefined)
    setPending(null); setLatency(undefined); setAudioStartMs(undefined); setModelTiming(undefined); setSpeechTurnMs(undefined)
    setListeningDelayMs(undefined); setSeconds(0); srBlocked.current = false
    void openMicrophone(id)
    // Starting over finishes the unfinished call, so it still gets its summary.
    if (!previous && resumable) void api(`/sessions/${resumable}/end`, 'POST').catch(() => undefined)
    try {
      const call = await api<Session & { greeting?: string; language: string; voice_provider?: VoiceProvider; pending: Pending | null }>(
        previous ? `/sessions/${previous}/resume` : '/sessions', 'POST')
      if (generation.current !== id) {
        if (!previous) void api(`/sessions/${call.id}/end`, 'POST')
        return
      }
      sessionStorage.setItem(ACTIVE_CALL, call.id); setResumable(call.id)
      sessionRef.current = call.id; setSession(call.id); setStarted(Date.parse(call.started_at)); language.current = call.language
      voiceProvider.current = call.voice_provider ?? 'browser'
      if (previous) {
        setMessages(call.messages ?? []); call.events?.forEach(addTrace)
        setContext(call.context ?? {}); setPending(call.pending)
        if (call.context?.quotation_id) setQuotation(undefined)
        resume()
        return
      }
      setMessages([{ role: 'assistant', content: call.greeting ?? '' }])
      void speak(call.greeting ?? '')
    } catch (cause) {
      const over = previous && cause instanceof ApiError && [404, 409].includes(cause.status)
      if (over) { sessionStorage.removeItem(ACTIVE_CALL); setResumable('') }
      ++generation.current; releaseAudio(); setError(over ? 'That call has already ended. Start a new call.' : messageFrom(cause)); move('Error')
    }
  }

  function addTrace(event: Trace) {
    setEvents(list => list.some(previous => previous.id === event.id) ? list : [...list, event])
    if (event.tool === 'calculate_quotation' && event.success) setQuotation(event.result as unknown as Calculation)
    if ((event.tool === 'check_inventory' && event.result.is_available === false) || (event.tool === 'calculate_quotation' && !event.success)) {
      setQuotation(undefined)
    }
  }

  function handleReply(reply: Reply, turnStartedAt: number, sentAt: number) {
    setMessages(list => [...list, { role: 'assistant', content: reply.message, sources: reply.sources }])
    setPending(reply.pending); setContext(reply.context); setEventTool('')
    setLatency(reply.latency_ms ?? Math.round(performance.now() - sentAt))
    setModelTiming(reply.model_calls === undefined ? undefined : { calls: reply.model_calls, ms: reply.model_ms ?? 0, issue: reply.model_issue })
    if (reply.event) addTrace(reply.event)
    if (reply.context.quotation_id) setQuotation(undefined)
    void speak(reply.speech_text ?? reply.message, turnStartedAt)
  }

  async function send(value: string, lastSpeechAt?: number) {
    const input = value.trim()
    if (!input || !sessionRef.current || turn.current || !['Listening', 'Error', 'Speaking'].includes(phase.current)) return
    if (phase.current === 'Speaking') {
      stopPlayback()
      move('Listening')
    }
    stopListening(); move('Processing'); setError(''); setText(''); setEventTool('')
    const sentAt = performance.now()
    setListeningDelayMs(lastSpeechAt === undefined ? undefined : Math.round(sentAt - lastSpeechAt))
    setMessages(list => [...list, { role: 'user', content: input }])
    const request = new AbortController()
    turn.current = request
    const lookup = scheduleAcknowledgement(language.current, message => {
      if (!request.signal.aborted && turn.current === request) void announceLookup(message)
    })
    try {
      await streamTurn(sessionRef.current, input, crypto.randomUUID(), (event, value) => {
        if (request.signal.aborted) return
        if (event === 'state') move('Processing')
        else if (event === 'tool_start') {
          const { tool } = value as { tool: string }
          lookup.toolStarted(tool)
          move('Executing tools'); setEventTool(tool)
        } else if (event === 'tool') {
          lookup.toolFinished()
          addTrace(value as Trace)
        } else if (event === 'final') {
          lookup.cancel(); setLookupStatus('')
          handleReply(value as Reply, lastSpeechAt ?? sentAt, sentAt)
        }
      }, request.signal)
    } catch (cause) {
      if (!request.signal.aborted) {
        stopAcknowledgement(); setLookupStatus('')
        if (cause instanceof ApiError && cause.data && typeof cause.data === 'object' && 'token' in cause.data) setPending(cause.data as Pending)
        setError(messageFrom(cause)); setEventTool(''); move('Error')
      }
    } finally {
      lookup.cancel()
      if (turn.current === request) turn.current = null
    }
  }

  async function confirm(accepted: boolean) {
    if (!pending || !sessionRef.current || turn.current) return
    if (phase.current === 'Speaking') { stopPlayback(); move('Listening') }
    stopListening(); setError(''); move('Processing')
    const sentAt = performance.now()
    setListeningDelayMs(undefined)
    const request = new AbortController()
    turn.current = request
    try {
      const result = await api<Reply>(`/sessions/${sessionRef.current}/confirm`, 'POST', { token: pending.token, accepted }, request.signal)
      if (!request.signal.aborted) handleReply(result, sentAt, sentAt)
    } catch (cause) {
      if (!request.signal.aborted) {
        if (cause instanceof ApiError && cause.data && typeof cause.data === 'object' && 'token' in cause.data) setPending(cause.data as Pending)
        setError(messageFrom(cause)); move('Error')
      }
    } finally { if (turn.current === request) turn.current = null }
  }

  async function end() {
    const id = sessionRef.current
    if (!id || ending) return
    setEnding(true)
    setLookupStatus('')
    ++generation.current
    turn.current?.abort(); turn.current = null
    stopListening(); stopPlayback(); releaseAudio()
    try {
      await api(`/sessions/${id}/end`, 'POST')
      sessionStorage.removeItem(ACTIVE_CALL); setResumable('')
      sessionRef.current = ''; setStarted(0); move('Disconnected'); setPending(null); onEnded()
    } catch (cause) { setError(messageFrom(cause)); move('Error') }
    finally { setEnding(false) }
  }

  useEffect(() => {
    if (!started) return
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 500)
    return () => window.clearInterval(timer)
  }, [started])
  useEffect(() => { if (lastMessage.current?.offsetParent) lastMessage.current.scrollIntoView({ block: 'nearest' }) }, [messages])
  useEffect(() => () => {
    ++generation.current
    turn.current?.abort(); stopListening(); releaseAudio()
    stopPlayback()
  }, [])

  const active = Boolean(started)
  const thinking = state === 'Processing' || state === 'Executing tools'
  const modelStatus = healthError ? 'Status unavailable' : health?.connected ? 'Model ready' : health ? 'Model offline' : 'Checking model…'
  const callState = state === 'Executing tools' ? 'Looking up information' : state === 'Processing' ? 'Preparing reply' : state
  return <>
    <PageTitle title="Voice desk">
      <button className="btn model-status" type="button" onClick={refreshHealth} aria-label={`Refresh model status. ${modelStatus}`}>
        <span className={`status-dot ${healthError ? 'offline' : health?.connected ? 'online' : health ? 'offline' : ''}`} />
        {modelStatus}<RefreshCw size={14} />
      </button>
    </PageTitle>
    <ErrorNote message={healthError || (health && !health.connected ? health.message ?? 'The model is offline' : '')} />
    <div className="voice-layout">
      <div className="save-stack">
        <Card title="Call controls" action={active && <span className="call-clock"><Clock3 size={15} aria-hidden="true" /> {duration(seconds)}</span>}>
          <div className="call-buttons">
            {!active ? <>
                {resumable && <button className="btn primary" disabled={state === 'Connecting'} onClick={() => void start(resumable)}><Phone size={17} /> Resume call</button>}
                <button className={`btn ${resumable ? '' : 'primary'}`} disabled={state === 'Connecting'} onClick={() => void start()}><Phone size={17} /> {state === 'Connecting' ? 'Connecting…' : 'Start new call'}</button>
              </>
              : <>
                <button className="icon-btn" title={muted ? 'Unmute microphone' : 'Mute microphone'} aria-label={muted ? 'Unmute microphone' : 'Mute microphone'} aria-pressed={muted} onClick={() => {
                  const value = !muteRef.current; muteRef.current = value; setMuted(value)
                  stream.current?.getAudioTracks().forEach(track => { track.enabled = !value })
                  if (value) stopListening(); else { srBlocked.current = false; if (phase.current === 'Error') move('Listening'); listen() }
                }}>{muted ? <MicOff size={18} /> : <Mic size={18} />}</button>
                <button className="icon-btn" aria-label={speakerMuted ? 'Unmute speaker' : 'Mute speaker'} aria-pressed={speakerMuted} onClick={() => {
                  const value = !output.current.muted; setSpeakerMuted(value); output.current.muted = value; if (value) interrupt()
                }}>{speakerMuted ? <VolumeX size={18} /> : <Volume2 size={18} />}</button>
                <button className="btn" onClick={interrupt} disabled={state !== 'Speaking'}><Square size={15} /> Interrupt speech</button>
                <button className="btn primary" onClick={submitDraft} disabled={state !== 'Listening' || !interim}><Send size={15} /> Done speaking</button>
                <button className="btn danger" onClick={() => void end()} disabled={ending}><PhoneOff size={16} /> {ending ? 'Ending…' : 'End call'}</button>
              </>}
          </div>
          {active && <>
            <div className="call-status">
              <span role="status">{callState}{state === 'Speaking' && ` · ${speakerSource}`}</span>
              <label className="mic-label">Mic level <meter min={0} max={1} value={0} ref={meter} /></label>
            </div>
            <div className="call-settings">
              <label className="checkbox-field"><input type="checkbox" checked={autoSend} onChange={event => {
                autoSendRef.current = event.target.checked; setAutoSend(event.target.checked); scheduleDraft()
              }} /> Auto-send after a pause</label>
              <label className="volume-label">Speaker volume <input type="range" min={0} max={1} step={.05} value={volume} onChange={event => {
                const value = Number(event.target.value); setVolume(value); output.current.volume = value
                if (playback.current) playback.current.element.volume = value
                const lookupAudio = acknowledgement.current?.audio
                if (lookupAudio) lookupAudio.element.volume = value
                if (!value) interrupt()
              }} /></label>
            </div>
          </>}
          <ErrorNote message={error} />
          <ErrorNote message={audioError} />
          <ErrorNote message={playbackError} />
          {lookupStatus && <p className="running-tool" role="status"><Activity size={16} />{lookupStatus}</p>}
        </Card>
        <Card title="Conversation" description={interim || undefined}>
          <div className="conversation" aria-live="polite" role="log">
            {!messages.length && <Empty title="No conversation yet" detail="Start a call to speak or type a message." />}
            {messages.map((message, index) => <div className={`message ${message.role}`} key={index}>
              <strong>{message.role === 'assistant' ? 'Sales agent' : 'Customer'}</strong><p>{message.content}</p>
                {message.sources?.length ? <div className="source-tags">{message.sources.map(source =>
                  <Badge tone="accent" key={source.chunk_id}>{source.source}{source.page ? ` · p. ${source.page}` : ''} · #{source.chunk_id}</Badge>)}</div> : null}
              </div>)}
            <div ref={lastMessage} />
          </div>
          {pending && <div className="consent"><strong>{pending.kind === 'create_customer' ? 'Confirm contact details' : 'Confirm quotation'}</strong>
            {pending.kind === 'create_customer' ? <p>{['name', 'company', 'email', 'phone'].map(key => pending.preview[key]).filter(Boolean).join(' · ')}</p>
              : <QuoteBreakdown quote={pending.preview as unknown as Calculation} />}
            <div className="actions"><button className="btn" disabled={thinking || ending} onClick={() => void confirm(false)}>Decline</button>
              <button className="btn primary" disabled={thinking || ending} onClick={() => void confirm(true)}>Confirm</button></div></div>}
          <form className="chat-entry" onSubmit={(event: FormEvent) => { event.preventDefault(); void send(text) }}>
            <input value={text} maxLength={4000} aria-label="Type a message" placeholder="Type a message" disabled={!active || ending}
              onChange={event => setText(event.target.value)} />
            <button className="btn primary" aria-label="Send message" disabled={!active || thinking || ending || !text.trim()}><Send size={17} /></button>
          </form>
        </Card>
      </div>
      <div className="save-stack">
        <Card title="Live lookups">
          {thinking && <div className="running-tool"><Activity size={16} />{eventTool || 'Looking up information…'}</div>}
          {events.length ? <div className="inspector-events">{[...events].reverse().map(event => <TraceRow key={event.id} event={event} />)}</div>
            : !thinking && <Empty title="No lookups yet" detail="Stock, price, and policy lookups appear here during a call." />}
          <details className="call-diagnostics">
            <summary>Connection and timings</summary>
            <dl className="inspector-info">
              <div><dt>Session</dt><dd title={session}>{session ? session.slice(0, 8) : '—'}</dd></div>
              <div><dt>Provider</dt><dd>{health ? `${health.provider} / ${health.model}` : '—'}</dd></div>
              <div><dt>Voice send delay</dt><dd>{listeningDelayMs === undefined ? '-' : `${listeningDelayMs.toLocaleString()} ms`}</dd></div>
              <div><dt>Backend reply</dt><dd>{latency === undefined ? '-' : `${latency.toLocaleString()} ms`}</dd></div>
              <div><dt>Model time</dt><dd>{modelTiming ? `${modelTiming.ms.toLocaleString()} ms (${modelTiming.calls} calls)` : '-'}</dd></div>
              {modelTiming?.issue && <div><dt>Model issue</dt><dd>{modelTiming.issue}</dd></div>}
              <div><dt>Speech startup</dt><dd>{audioStartMs === undefined ? '-' : `${audioStartMs.toLocaleString()} ms`}</dd></div>
              <div><dt>Total to audio</dt><dd>{speechTurnMs === undefined ? '-' : `${speechTurnMs.toLocaleString()} ms`}</dd></div>
            </dl>
          </details>
        </Card>
        {(context.intent || context.inventory || context.customer_id || context.quotation_id || quotation) && <Card title="Enquiry details">
          {context.intent && <p className="context-intent">Intent <Badge tone="accent">{context.intent}</Badge></p>}
          {context.inventory && <div className="quote-line"><div><strong>{context.inventory.product_name}</strong><span>
            {context.inventory.available_quantity} available · {context.inventory.requested_quantity} requested
          </span></div><strong>{money(context.inventory.unit_price_paise, currency)}</strong></div>}
          {context.customer_id && <p className="muted">Confirmed customer #{context.customer_id}</p>}
          {context.quotation_id && <a className="btn primary" href={`#quotations/${context.quotation_id}`}><FileText size={15} /> Open quotation {context.quotation_id}</a>}
          {quotation && <QuoteBreakdown quote={quotation} />}
        </Card>}
      </div>
    </div>
  </>
}
