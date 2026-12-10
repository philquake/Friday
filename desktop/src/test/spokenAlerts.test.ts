import { describe, expect, it } from 'vitest'
import { alertSpeech } from '../core/spokenAlerts'

const alert = (type: string, description: string, timestamp = 1) =>
  ({ type, title: type, description, severity: 'info', timestamp })

describe('alertSpeech', () => {
  it('says meetings, urgent email and system warnings in short form', () => {
    const spoken = new Map<string, number>()
    expect(alertSpeech(alert('meeting_reminder', '"Review" starts in 10 minutes'), spoken, 0))
      .toBe('"Review" starts in 10 minutes')
    expect(alertSpeech(alert('email_urgent', 'From: "Sam Lee" <sam@example.com>\nSubject: Server down'), spoken, 0))
      .toBe('Urgent email from Sam Lee: Server down')
    expect(alertSpeech(alert('system_high_memory', 'RAM at 90% (14GB / 16GB)'), spoken, 0)).toBe('RAM at 90%')
    expect(alertSpeech(alert('system_high_cpu', 'CPU at 95% — consider closing apps'), spoken, 0)).toBe('CPU at 95%')
  })

  it('stays silent for other alerts', () => {
    expect(alertSpeech(alert('email_influx', 'Inbox now has 9 unread messages'), new Map(), 0)).toBeNull()
  })

  it('repeats a system warning only after 30 minutes, and never the same alert twice', () => {
    const spoken = new Map<string, number>()
    const memory = (t: number) => alert('system_high_memory', 'RAM at 90%', t)
    expect(alertSpeech(memory(1), spoken, 0)).not.toBeNull()
    expect(alertSpeech(memory(2), spoken, 29 * 60_000)).toBeNull()
    expect(alertSpeech(memory(3), spoken, 30 * 60_000)).not.toBeNull()
    const meeting = alert('meeting_reminder', 'Soon', 4)
    expect(alertSpeech(meeting, spoken, 0)).not.toBeNull()
    expect(alertSpeech(meeting, spoken, 99 * 60_000)).toBeNull()
  })
})
