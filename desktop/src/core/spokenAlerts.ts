import type { ProactiveAlert } from '../types'

const SYSTEM_REPEAT_MS = 30 * 60_000

/** What Friday should say for an alert, or null to stay silent. `spoken` remembers what was already said. */
export function alertSpeech(alert: ProactiveAlert, spoken: Map<string, number>, now: number): string | null {
  const system = alert.type.startsWith('system_')
  let text: string
  if (system) {
    text = alert.description.split(/ — | \(/)[0]
  } else if (alert.type === 'meeting_reminder') {
    text = alert.description
  } else if (alert.type === 'email_urgent') {
    const [, from = '', subject = ''] = alert.description.match(/From: (.*)\nSubject: (.*)/) ?? []
    const name = from.replace(/<.*>/, '').replace(/"/g, '').trim() || 'an unknown sender'
    text = `Urgent email from ${name}: ${subject}`
  } else {
    return null
  }
  // System warnings recur while the problem lasts, so they are keyed by kind; others by occurrence.
  const key = system ? alert.type : `${alert.type}:${alert.timestamp}`
  const last = spoken.get(key)
  if (last !== undefined && (!system || now - last < SYSTEM_REPEAT_MS)) return null
  spoken.set(key, now)
  return text.slice(0, 300) // sender and subject are outside text; the TTS endpoint rejects very long input
}
