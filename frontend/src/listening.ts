export type RecognitionResult = { isFinal: boolean; 0: { transcript: string } }

export type SpeechDraft = {
  earlier: string
  finalized: string
  interim: string
  lastActivity: number
}

export const emptyDraft = (): SpeechDraft => ({ earlier: '', finalized: '', interim: '', lastActivity: 0 })

const join = (...parts: string[]) => parts.filter(Boolean).join(' ')

export function draftText(draft: SpeechDraft) {
  return join(draft.earlier, draft.finalized, draft.interim)
}

export function updateDraft(draft: SpeechDraft, results: ArrayLike<RecognitionResult>, now: number): SpeechDraft {
  const segments = Array.from(results)
  const finalized = join(...segments.filter(result => result.isFinal).map(result => result[0].transcript.trim()))
  const interim = join(...segments.filter(result => !result.isFinal).map(result => result[0].transcript.trim()))
  if (draft.finalized === finalized && draft.interim === interim) return draft
  const changedWords = join(draft.finalized, draft.interim) !== join(finalized, interim)
  return { ...draft, finalized, interim, lastActivity: changedWords ? now : draft.lastActivity }
}

export function recognitionEnded(draft: SpeechDraft): SpeechDraft {
  return { ...draft, earlier: draftText(draft), finalized: '', interim: '' }
}

export function millisecondsUntilSend(draft: SpeechDraft, now: number) {
  const transcript = draftText(draft)
  if (!transcript) return null
  const incomplete = /\b(and|or|but|because|with|for|like|uh|um|vo|aur|ya|matlab)[,.!…?]*$/i.test(transcript)
  const quietTime = draft.interim || incomplete ? 2350 : 1100
  return Math.max(0, draft.lastActivity + quietTime - now)
}
