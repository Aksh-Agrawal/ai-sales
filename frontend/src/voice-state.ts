export type Phase = 'Idle' | 'Connecting' | 'Listening' | 'Processing' | 'Executing tools' | 'Speaking' | 'Interrupted' | 'Error' | 'Disconnected'

const transitions: Record<Phase, Phase[]> = {
  Idle: ['Connecting'],
  Connecting: ['Listening', 'Speaking', 'Error', 'Disconnected'],
  Listening: ['Processing', 'Speaking', 'Error', 'Disconnected'],
  Processing: ['Executing tools', 'Speaking', 'Listening', 'Error', 'Disconnected'],
  'Executing tools': ['Processing', 'Speaking', 'Listening', 'Error', 'Disconnected'],
  Speaking: ['Listening', 'Interrupted', 'Error', 'Disconnected'],
  Interrupted: ['Listening', 'Disconnected'],
  Error: ['Connecting', 'Listening', 'Processing', 'Speaking', 'Disconnected'],
  Disconnected: ['Connecting'],
}

export function advance(current: Phase, next: Phase): Phase {
  return current === next || transitions[current].includes(next) ? next : current
}

export function microphoneLevel(samples: Float32Array) {
  if (!samples.length) return 0
  let power = 0
  for (const sample of samples) power += sample * sample
  return Math.sqrt(power / samples.length)
}
