import { useState, useCallback, useEffect, useRef, lazy, Suspense } from 'react'
import { theme } from './core/ThemeEngine'
import { state, useStore } from './core/StateManager'
import { LeftSidebar } from './components/sidebar/LeftSidebar'
import { StatusRibbon } from './components/topbar/TopBar'
import { AiCore } from './components/center/AiCore'
import { MessageBubble } from './components/chat/MessageBubble'
import { InputBar } from './components/chat/InputBar'
import { CameraIndicator } from './components/common/CameraIndicator'
import { useCamera } from './hooks/useCamera'
import { useHandGesture } from './hooks/useHandGesture'
import { useVoiceInput } from './hooks/useVoiceInput'
import { useVoiceOutput } from './hooks/useVoiceOutput'
import { useWakeWord } from './hooks/useWakeWord'
import { captureFrame } from './hooks/useCameraCapture'
import type { SystemInfo, NewsItem, WeatherData, Earthquake, CryptoData, SpaceData, CveItem, WorldClock, MemoryData, ScreenData, CalendarEvent, EmailMessage, ProactiveAlert, Automation, ApprovalRequest } from './types'
import { AlertToast } from './components/chat/AlertToast'
import { ApprovalDialog } from './components/chat/ApprovalDialog'
import { ToastContainer } from './components/common/Toast'
import { toast } from './core/ToastStore'
import { ConsoleDrawer } from './components/common/ConsoleDrawer'
import { ORB_NEEDS_APP_MSG, publishOrb, runOrbAction, toggleFloatingOrb } from './core/orbChannel'
import { connectGoogle } from './core/googleAuth'
import { moveIntelligencePanel, readIntelligenceLayout, writeIntelligenceLayout } from './core/intelligenceLayout'
import type { IntelligencePanelId } from './core/intelligenceLayout'
import { getWeatherForCurrentLocation } from './core/currentWeather'
import { nextMessageId } from './core/messageId'
import { alertSpeech } from './core/spokenAlerts'
const IntelligencePanel = lazy(() => import('./components/sidebar/IntelligencePanel').then(m => ({ default: m.IntelligencePanel })))
const CommandPalette = lazy(() => import('./components/command/CommandPalette').then(m => ({ default: m.CommandPalette })))
const SettingsPanel = lazy(() => import('./components/settings/SettingsPanel').then(m => ({ default: m.SettingsPanel })))
import { streamChat, checkHealth, getSessions, createSession, deleteSession, getOutputDir, setOutputDir, getGoogleAuth, getNews, getStocks, getGithubTrending, getEarthquakes, getCrypto, getSpace, getCve, getScreen, getMemory, deleteMemory, getCalendarEvents, getEmailInbox, getEmailUnread, connectEventSource, getAutomations, toggleAutomation, deleteAutomation, triggerAutomation, analyzeVisionImage, getVisionScreen, resolveApproval, streamAutopilot, getKnowledgeContinuity, getComputerStatus, getPrivacyStatus, getProvider, setProvider } from './core/api'
import type { ServerEvent, ProviderStatus } from './core/api'
import { parseProviderCommand } from './core/voiceCommands'
import { BrainView } from './components/autopilot/BrainView'
import { ZenStage } from './components/zen/ZenStage'
import { Onboarding } from './components/zen/Onboarding'
import type { AutopilotRun, AutopilotStepStatus } from './types'

import { setTemperatureUnit } from './core/api'

const LANG_CYCLE = ['en-US', 'hi-IN', 'ur-PK']
const MAX_ALERT_HOLD_MS = 20_000 // longer than any utterance, so a stuck transcript can't silence alerts
const WAKE_ACK = 'Yes? I\'m listening.'

const PERSONA_TTS: Record<string, { rate: number; pitch: number }> = {
  jarvis: { rate: 0.9, pitch: 1.0 },
  friday: { rate: 1.0, pitch: 1.1 },
  ultron: { rate: 0.9, pitch: 0.8 },
}

function showNativeNotification(title: string, body: string) {
  if ('Notification' in window) {
    if (Notification.permission === 'granted') {
      new Notification(title, { body })
    } else if (Notification.permission !== 'denied') {
      Notification.requestPermission().then(p => {
        if (p === 'granted') new Notification(title, { body })
      })
    }
  }
}

function App() {
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [commandOpen, setCommandOpen] = useState(false)
  const [camActive, setCamActive] = useState(false)
  const [backendOnline, setBackendOnline] = useState(true)
  const [outputDir, setOutputDirState] = useState(() => localStorage.getItem('friday_output_dir') || '')
  const [dataLoaded, setDataLoaded] = useState(false)
  const [sseConnected, setSseConnected] = useState(false)
  const [alerts, setAlerts] = useState<ProactiveAlert[]>([])
  const [alertsToSay, setAlertsToSay] = useState<string[]>([])
  const spokenAlertsRef = useRef(new Map<string, number>())
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [intelligenceLayout, setIntelligenceLayout] = useState(readIntelligenceLayout)
const [briefing, setBriefing] = useState<{ summary: string; sections: string[]; greeting: string; yesterday?: string } | null>(null)
const [automations, setAutomations] = useState<Automation[]>([])
const [visionScreenResult, setVisionScreenResult] = useState<{ description: string; text: string | null; timestamp: number } | null>(null)
const [visionCameraResult, setVisionCameraResult] = useState<{ description: string; text: string | null; timestamp: number } | null>(null)
const [visionAnalyzing, setVisionAnalyzing] = useState(false)
const [pendingApproval, setPendingApproval] = useState<ApprovalRequest | null>(null)
  const [autopilotRun, setAutopilotRun] = useState<AutopilotRun | null>(null)
  const [now, setNow] = useState(() => new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }))
  const [continuity, setContinuity] = useState('')
  const [computerReady, setComputerReady] = useState(false)
  const [computerStatus, setComputerStatus] = useState<{ platform: string; mouse_keyboard: boolean; window_management: boolean } | null>(null)
  const [blackout, setBlackout] = useState(false)
  const [showOnboarding, setShowOnboarding] = useState(() => {
    try { return localStorage.getItem('friday_onboarded') !== '1' } catch { return true }
  })

  // ─── Fine-grained Zustand selectors (before any hooks that use them) ───
  const sessions = useStore(s => s.sessions)
  const activeSessionId = useStore(s => s.activeSessionId)
  const loading = useStore(s => s.loading)
  const orb = useStore(s => s.orb)
  const voiceLanguage = useStore(s => s.voiceLanguage)
  const persona = useStore(s => s.persona)
  const metricsState = useStore(s => s.metrics)
  const zen = useStore(s => s.zen)
  const handsFree = useStore(s => s.handsFree)
  const active = useStore(s => {
    const found = s.sessions.find(ses => ses.id === s.activeSessionId)
    return found || s.sessions[0]
  })
  const isChatThinking = loading && active.messages.some(m => m.role === 'assistant' && m.streaming && !m.content)

  const [systemInfo, setSystemInfo] = useState<SystemInfo>({
    hostname: '-', os: '-', cpu_cores: 0, python_version: '-',
    uptime_seconds: 0, llm_calls: 0, tokens_used: 0, failures: 0, retries: 0,
    model: '-', provider: '-',
  })
  const [news, setNews] = useState<NewsItem[]>([])
  const [weather, setWeather] = useState<WeatherData | null>(null)
  const [stocks, setStocks] = useState<any[]>([])
  const [repos, setRepos] = useState<any[]>([])
  const [earthquakes, setEarthquakes] = useState<Earthquake[]>([])
  const [crypto, setCrypto] = useState<CryptoData[]>([])
  const [space, setSpace] = useState<SpaceData | null>(null)
  const [cve, setCve] = useState<CveItem[]>([])
  const [clocks, setClocks] = useState<WorldClock[]>([])

  const messagesEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    writeIntelligenceLayout(intelligenceLayout)
  }, [intelligenceLayout])

  const toggleIntelligencePanel = useCallback((id: IntelligencePanelId) => {
    setIntelligenceLayout(layout => ({
      ...layout,
      visibility: { ...layout.visibility, [id]: !layout.visibility[id] },
    }))
  }, [])

  const toggleIntelligencePanelFullWidth = useCallback((id: IntelligencePanelId) => {
    setIntelligenceLayout(layout => ({
      ...layout,
      fullWidth: { ...layout.fullWidth, [id]: !layout.fullWidth[id] },
    }))
  }, [])

  const reorderIntelligencePanels = useCallback((
    group: 'cards' | 'details',
    source: IntelligencePanelId,
    target: IntelligencePanelId,
  ) => {
    setIntelligenceLayout(layout => group === 'cards'
      ? { ...layout, cardOrder: moveIntelligencePanel(layout.cardOrder, source, target) }
      : { ...layout, detailOrder: moveIntelligencePanel(layout.detailOrder, source, target) })
  }, [])

  const handleGoogleConnect = useCallback(() => {
    connectGoogle(() => {
      setCalendarAuth('authenticated')
      setEmailAuth('authenticated')
      toast('success', 'Google account connected.')
      getCalendarEvents().then(d => setCalendarEvents(d.events || [])).catch(() => {})
      getEmailInbox().then(d => setEmailMessages(d.messages || [])).catch(() => {})
      getEmailUnread().then(d => setEmailUnread(d.unread || 0)).catch(() => {})
    }, message => toast('error', message))
  }, [])

  const { stream, status: camStatus, requestAccess, stop: stopCam } = useCamera()
  const { openness, position: handPosition } = useHandGesture(stream, camActive)

  const {
    isSupported: voiceInputSupported,
    status: voiceInputStatus,
    interimTranscript,
    finalTranscript,
    startListening: startVoiceInput,
    stopListening: stopVoiceInput,
    cancelAutoRestart,
    resetTranscript,
    setInputMuted,
    error: voiceInputError,
  } = useVoiceInput()

  const {
    enabled: voiceOutputEnabled,
    setEnabled: setVoiceOutputEnabled,
    status: voiceOutputStatus,
    speak: speakResponse,
    stop: stopVoiceOutput,
  } = useVoiceOutput()

  const orbDisplayState = isChatThinking
    ? 'thinking'
    : orb === 'idle' && voiceInputStatus === 'listening'
      ? 'listening'
      : orb

  // Don't let the mic hear Friday's own voice (would be transcribed and sent as a new message)
  useEffect(() => {
    setInputMuted(voiceOutputStatus === 'speaking')
  }, [voiceOutputStatus, setInputMuted])

  const {
    active: wakeWordActive,
    start: startWakeWord,
    stop: stopWakeWord,
    setPaused: setWakePaused,
    error: wakeWordError,
  } = useWakeWord((command) => {
    cancelAutoRestart()
    resetTranscript()
    ambientActiveRef.current = true
    setAmbientActive(true)
    // "Hey Friday, what's the weather?" — act on what followed the phrase straight away
    if (command && command.split(' ').length >= 2) {
      startVoiceInput(voiceLanguage, true)
      handleSendRef.current(command)
    } else if (voiceOutputEnabled) {
      // Bare "Hey Friday": answer out loud first, then listen once the mic is unmuted (effect below)
      listenAfterAckRef.current = true
      speakResponse(WAKE_ACK, { ...PERSONA_TTS[persona], persona })
    } else {
      startVoiceInput(voiceLanguage, true)
    }
  })

  // Start listening once the spoken acknowledgement has finished, so the mic never hears it
  const listenAfterAckRef = useRef(false)
  useEffect(() => {
    if (voiceOutputStatus === 'idle' && listenAfterAckRef.current && ambientActiveRef.current) {
      listenAfterAckRef.current = false
      startVoiceInput(voiceLanguage, true)
    }
  }, [voiceOutputStatus, startVoiceInput, voiceLanguage])

  // ─── Ambient Voice Mode ────────────────────────────────────────
  const [ambientActive, setAmbientActive] = useState(false)
  const ambientTranscriptRef = useRef('')
  const ambientSilenceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const ambientActiveRef = useRef(false)

  const clearAmbientSilence = useCallback(() => {
    if (ambientSilenceRef.current) {
      clearTimeout(ambientSilenceRef.current)
      ambientSilenceRef.current = null
    }
  }, [])

  const exitAmbient = useCallback(() => {
    clearAmbientSilence()
    cancelAutoRestart()
    stopVoiceInput()
    ambientActiveRef.current = false
    setAmbientActive(false)
  }, [clearAmbientSilence, cancelAutoRestart, stopVoiceInput])

  const enterAmbient = useCallback(() => {
    cancelAutoRestart()
    resetTranscript()
    ambientTranscriptRef.current = ''
    ambientActiveRef.current = true
    setAmbientActive(true)
    startVoiceInput(voiceLanguage, true)
  }, [cancelAutoRestart, resetTranscript, startVoiceInput, voiceLanguage])

  // StrictMode's remount stops the mic but keeps refs; clear the flag so hands-free starts it again.
  useEffect(() => () => { ambientActiveRef.current = false }, [])

  // Auto-enter ambient listening when hands-free mode is enabled. Deliberately not keyed on
  // ambientActive: otherwise any exit (✕, push-to-talk, silence) re-enters immediately and flips.
  useEffect(() => {
    if (handsFree && voiceInputSupported && !ambientActiveRef.current) {
      enterAmbient()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [handsFree, voiceInputSupported])

  const handleToggleHandsFree = useCallback(() => {
    const next = !handsFree
    state.setHandsFree(next)
    if (next) {
      enterAmbient()
    } else {
      exitAmbient()
    }
  }, [handsFree, enterAmbient, exitAmbient])

  // Don't listen for the wake phrase while a conversation is running or Friday is talking
  useEffect(() => {
    setWakePaused(ambientActive || voiceOutputStatus === 'speaking')
  }, [ambientActive, voiceOutputStatus, setWakePaused])

  // Surface voice problems instead of failing silently (details also appear in the console drawer)
  useEffect(() => {
    if (voiceInputError) toast('warning', `Voice input: ${voiceInputError}`)
  }, [voiceInputError])
  useEffect(() => {
    if (wakeWordError) toast('warning', `Wake word: ${wakeWordError}`)
  }, [wakeWordError])

  // Auto-send transcript in ambient mode when recognition goes idle
  useEffect(() => {
    if (!ambientActiveRef.current) return
    if (voiceInputStatus === 'idle' && finalTranscript && finalTranscript !== ambientTranscriptRef.current) {
      ambientTranscriptRef.current = finalTranscript
      clearAmbientSilence()
      const text = finalTranscript.trim()
      if (text) {
        resetTranscript()
        ambientTranscriptRef.current = '' // allow the same phrase to be sent again
        handleSendRef.current(text)
      }
    }
  }, [ambientActive, voiceInputStatus, finalTranscript, clearAmbientSilence, resetTranscript])

  // Silence timeout — exit ambient after 5s of voice inactivity
  useEffect(() => {
    if (!ambientActiveRef.current) return
    clearAmbientSilence()
    if (!handsFree && voiceInputStatus === 'idle' && voiceOutputStatus === 'idle') {
      ambientSilenceRef.current = setTimeout(() => {
        if (ambientActiveRef.current) {
          exitAmbient()
        }
      }, 5000)
    }
    return clearAmbientSilence
  }, [ambientActive, handsFree, voiceInputStatus, voiceOutputStatus, clearAmbientSilence, exitAmbient])

  useEffect(() => {
    theme.init()
  }, [])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  })

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault()
        setCommandOpen(o => !o)
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [])

  // ─── Mirror orb state to the floating orb window ───
  const orbVoiceActive = voiceInputStatus === 'listening' || voiceOutputStatus === 'speaking'
  useEffect(() => {
    publishOrb({ orbState: orbDisplayState, voiceActivity: orbVoiceActive })
  }, [orbDisplayState, orbVoiceActive])

  // ─── Single SSE connection replaces all polling ───
  useEffect(() => {
    let cancelled = false

    const handleEvent = (ev: ServerEvent) => {
      if (cancelled) return
      switch (ev.type) {
        case 'metrics':
          state.setMetrics({
            latency: ev.data.latency || 0,
            tokenUsage: ev.data.tokenUsage || 0,
          })
          break
        case 'system_info':
          setSystemInfo(prev => ({ ...prev, ...ev.data }))
          if (ev.data.model) state.setMetrics({ model: ev.data.model, provider: ev.data.provider || '' })
          break
        case 'memory':
          setMemoryData(prev => prev ? { ...prev, ...ev.data } : null)
          if (ev.data.vector_count != null) {
            state.setMetrics({ memory: ev.data.vector_count })
          }
          break
        case 'alert': {
          const speech = alertSpeech(ev.data, spokenAlertsRef.current, Date.now())
          if (speech) setAlertsToSay(queue => [...queue, speech])
          setAlerts(prev => {
            const exists = prev.some(a => a.timestamp === ev.data.timestamp && a.title === ev.data.title)
            if (exists) return prev
            const next = [ev.data, ...prev].slice(0, 5)
            if (ev.data.severity === 'warning') {
              showNativeNotification(ev.data.title, ev.data.description)
            }
            return next
          })
          break
        }
        case 'screen':
          setScreenData(ev.data)
          break
        case 'clocks':
          setClocks(ev.data.clocks || [])
          break
        case 'briefing':
          setBriefing(ev.data)
          break
        case 'diary':
          setDiaryRefreshToken(t => t + 1)
          break
        case 'automation_run':
          setAutomations(prev => prev.map(a =>
            a.id === ev.data.id ? { ...a, last_run: ev.data.timestamp, last_status: ev.data.status, run_count: a.run_count + 1 } : a
          ))
          break
        case 'ui_command':
          if (ev.data?.target === 'orb' && !runOrbAction(ev.data.action)) {
            toast('info', ORB_NEEDS_APP_MSG)
          }
          break
      }
    }

    const unsub = connectEventSource(handleEvent, () => {
      if (!cancelled) {
        setBackendOnline(false)
        toast('warning', 'Lost connection to Friday backend\u2026')
      }
    }, (connected) => {
      if (!cancelled) {
        setSseConnected(connected)
        if (connected) {
          setBackendOnline(true)
        }
      }
    })

    return () => { cancelled = true; unsub() }
  }, [])

  // ─── Initial data fetch (one-shot, no polling) ───
  useEffect(() => {
    let cancelled = false
    const init = async () => {
      try {
        const [health, sessions] = await Promise.all([
          checkHealth(),
          getSessions(),
        ])
        if (cancelled) return
        setBackendOnline(health.status === 'ok')

        if (sessions.sessions.length > 0) {
          const synced = sessions.sessions.map((s: any) => ({
            id: s.id,
            title: s.language === 'hinglish' ? 'Hinglish session' : 'Session',
            messages: [],
            createdAt: Date.now(),
          }))
          state.set({ sessions: synced, activeSessionId: sessions.sessions[0].id })
        } else {
          const created = await createSession()
          if (!cancelled) {
            state.set({
              sessions: [{ id: created.session_id, title: 'Session', messages: [], createdAt: Date.now() }],
              activeSessionId: created.session_id,
            })
          }
        }

        // Batch-fetch remaining data once (fills panels until SSE updates arrive)
        const fetchRemaining = async () => {
          const [authResp] = await Promise.all([
            getGoogleAuth(),
            getNews().then(d => setNews(d.articles || [])).catch(() => {}),
            getWeatherForCurrentLocation().then(d => setWeather(d)).catch(() => {}),
            getStocks().then(d => setStocks(d.stocks || [])).catch(() => {}),
            getGithubTrending().then(d => setRepos(d.repos || [])).catch(() => {}),
            getEarthquakes().then(d => setEarthquakes(d.earthquakes || [])).catch(() => {}),
            getCrypto().then(d => setCrypto(d.crypto || [])).catch(() => {}),
            getSpace().then(d => setSpace(d)).catch(() => {}),
            getCve().then(d => setCve(d.cve || [])).catch(() => {}),
            getMemory().then(d => setMemoryData(d)).catch(() => {}),
            getScreen().then(d => setScreenData(d)).catch(() => {}),
            getAutomations().then(d => setAutomations(d.automations || [])).catch(() => {}),
          ])
          const authStatus = authResp?.status || ''
          setCalendarAuth(authStatus)
          setEmailAuth(authStatus)
          if (authStatus === 'authenticated') {
            Promise.all([
              getCalendarEvents().then(d => setCalendarEvents(d.events || [])).catch(() => {}),
              getEmailInbox().then(d => setEmailMessages(d.messages || [])).catch(() => {}),
              getEmailUnread().then(d => setEmailUnread(d.unread || 0)).catch(() => {}),
            ])
          }
        }
        await fetchRemaining()
        getKnowledgeContinuity().then(d => { if (!cancelled) setContinuity(d.continuity || '') }).catch(() => {})
        getComputerStatus().then(d => {
          if (cancelled) return
          setComputerReady(Boolean(d.mouse_keyboard && d.window_management))
          setComputerStatus(d)
        }).catch(() => {})
        getPrivacyStatus().then(d => { if (!cancelled) setBlackout(d.enabled) }).catch(() => {})
        if (!cancelled) setDataLoaded(true)      } catch {
        if (!cancelled) {
          setBackendOnline(false)
          toast('error', 'Could not reach Friday backend. Is the API server running?')
        }
      }
    }
    init()
    return () => { cancelled = true }
  }, [])

  const dismissAlert = useCallback((idx: number) => {
    setAlerts(prev => prev.filter((_, i) => i !== idx))
  }, [])

  const [memoryData, setMemoryData] = useState<MemoryData | null>(null)
  const [screenData, setScreenData] = useState<ScreenData | null>(null)
  const [diaryRefreshToken, setDiaryRefreshToken] = useState(0)
  const [calendarAuth, setCalendarAuth] = useState('')
  const [calendarEvents, setCalendarEvents] = useState<CalendarEvent[]>([])
  const [emailAuth, setEmailAuth] = useState('')
  const [emailMessages, setEmailMessages] = useState<EmailMessage[]>([])
  const [emailUnread, setEmailUnread] = useState(0)

  // Fetch output dir on session change
  useEffect(() => {
    getOutputDir(activeSessionId).then((d: any) => { if (d) setOutputDirState(d.output_dir) }).catch(() => {})
  }, [activeSessionId])

  // Auto-speak assistant responses when voice output is enabled
  const lastMsgRef = useRef('')
  useEffect(() => {
    if (!voiceOutputEnabled) return
    const msgs = active.messages
    if (msgs.length === 0) return
    const lastMsg = msgs[msgs.length - 1]
    if (lastMsg.role === 'assistant' && !lastMsg.streaming && lastMsg.content) {
      const content = lastMsg.content
      if (content !== lastMsgRef.current && content.length > 10) {
        lastMsgRef.current = content
        const tts = PERSONA_TTS[persona]
        speakResponse(content, { ...tts, persona })
      }
    }
  }, [active.messages, voiceOutputEnabled, speakResponse, persona])

  // Say alerts aloud, but never over the user: wait while they are mid-sentence.
  // With voice output off, speak() ignores them, so muting replies mutes alerts too.
  useEffect(() => {
    if (alertsToSay.length === 0) return
    const timer = setTimeout(() => {
      alertsToSay.forEach(text => speakResponse(text, { ...PERSONA_TTS[persona], persona }))
      setAlertsToSay([])
    }, interimTranscript ? MAX_ALERT_HOLD_MS : 0)
    return () => clearTimeout(timer)
  }, [alertsToSay, interimTranscript, speakResponse, persona])

  const toggleCamera = useCallback(() => {
    setCamActive(prev => {
      if (prev) { stopCam(); return false }
      return true
    })
  }, [stopCam])

  const handleNewSession = useCallback(async () => {
    const curSessions = state.get().sessions
    try {
      const data = await createSession()
      state.set({
        sessions: [...curSessions, { id: data.session_id, title: 'Session', messages: [], createdAt: Date.now() }],
        activeSessionId: data.session_id,
      })
    } catch {
      const id = `local_${Date.now()}`
      state.set({
        sessions: [...curSessions, { id, title: 'Session (offline)', messages: [], createdAt: Date.now() }],
        activeSessionId: id,
      })
    }
  }, [])

  const handleSetOutputDir = useCallback(async (path: string) => {
    setOutputDirState(path)
    localStorage.setItem('friday_output_dir', path)
    try {
      await setOutputDir(path, state.get().activeSessionId)
    } catch {}
  }, [])

  const handleDeleteSession = useCallback((id: string) => {
    deleteSession(id).catch(() => {})
    const cur = state.get()
    const next = cur.sessions.filter(x => x.id !== id)
    state.set({ sessions: next, activeSessionId: cur.activeSessionId === id ? (next[0]?.id || 'default') : cur.activeSessionId })
  }, [])

  const handleDeleteMemory = useCallback((id: string) => {
    deleteMemory(id).catch(() => {})
    setMemoryData(prev => {
      if (!prev) return prev
      const filter = (list?: any[]) => (list || []).filter(m => m.id !== id)
      return {
        ...prev,
        vector_memories: filter(prev.vector_memories),
        embedding_memories: filter(prev.embedding_memories),
        vector_count: Math.max(0, (prev.vector_count ?? 0) - 1),
        embedding_count: Math.max(0, (prev.embedding_count ?? 0) - 1),
      }
    })
  }, [])

  const handleApproval = useCallback((requestId: string, allowed: boolean) => {
    setPendingApproval(null)
    resolveApproval(requestId, allowed).catch(() => {})
  }, [])

  useEffect(() => {
    const id = setInterval(() => setNow(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })), 1000)
    return () => clearInterval(id)
  }, [])

  // ─── Power-user keyboard shortcuts ───
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      const mod = e.metaKey || e.ctrlKey
      if (!mod) return
      if (e.key === 'n' && !e.shiftKey) {
        e.preventDefault()
        handleNewSession()
      } else if (e.key === ',') {
        e.preventDefault()
        setSettingsOpen(true)
      } else if (e.key === 'b' && !e.shiftKey) {
        e.preventDefault()
        state.toggleZen()
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [handleNewSession])

  const abortRef = useRef<AbortController | null>(null)

  const handleStop = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setAutopilotRun(null)
    state.setLoading(false)
    state.updateMessages(msgs => msgs.map(m => m.streaming ? { ...m, streaming: false } : m))
    state.setOrb('idle')
  }, [])

  const [searchQuery, setSearchQuery] = useState('')

  const filteredMessages = searchQuery
    ? active.messages.filter(m => m.content.toLowerCase().includes(searchQuery.toLowerCase()))
    : active.messages

  // ─── LLM provider switching (Claude / Ollama / OpenRouter) ─────
  const [providerStatus, setProviderStatus] = useState<ProviderStatus | null>(null)
  useEffect(() => {
    if (backendOnline) getProvider().then(setProviderStatus).catch(() => {})
  }, [backendOnline])

  // Keep the model/provider labels in step with the active provider (initial load and every switch).
  useEffect(() => {
    const info = providerStatus?.providers.find(p => p.name === providerStatus.active)
    if (info) state.setMetrics({ model: info.model || '-', provider: info.label })
  }, [providerStatus])

  // Works from the command palette, settings, typed text and voice. `userText` is the spoken/typed command, if any.
  const handleSwitchProvider = useCallback(async (name: string, userText?: string) => {
    let reply: string
    try {
      const status = await setProvider(name)
      setProviderStatus(status)
      const info = status.providers.find(p => p.name === name)
      reply = `Switched to ${info?.label ?? name}${info?.model ? ` (${info.model})` : ''}.`
    } catch (e: any) {
      reply = e?.message || 'Could not switch provider.'
    }
    state.updateMessages(msgs => [
      ...msgs,
      ...(userText ? [{ id: nextMessageId(), role: 'user' as const, content: userText }] : []),
      { id: nextMessageId(), role: 'assistant' as const, content: reply },
    ])
  }, [])

  const [lastUserMsg, setLastUserMsg] = useState('')
  const lastUserMsgRef = useRef('')
  useEffect(() => { lastUserMsgRef.current = lastUserMsg })
  const handleSend = useCallback(async (text: string) => {
    if (loading) return
    const providerCommand = parseProviderCommand(text)
    if (providerCommand) {
      handleSwitchProvider(providerCommand, text)
      return
    }
    setLastUserMsg(text)
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    state.setLoading(true)
    state.setOrb('thinking')

    const trimmed = text.trim()
    const isAuto =
      /^\/autopilot\b/i.test(trimmed) ||
      (/^autopilot\s*[-:،]?\s/i.test(trimmed) && trimmed.replace(/^autopilot\s*[-:،]?\s?/i, '').trim().length > 0)
    const goal = isAuto ? trimmed.replace(/^\/autopilot\b/i, '').replace(/^autopilot\s*[-:،]?\s?/i, '').trim() : ''

    if (isAuto && goal.length === 0) {
      state.setLoading(false)
      abortRef.current = null
      setAutopilotRun(null)
      state.setOrb('idle')
      return
    }

    state.updateMessages(msgs => [...msgs, { id: nextMessageId(), role: 'user', content: text }])

    const aid = nextMessageId()
    state.updateMessages(msgs => [...msgs, { id: aid, role: 'assistant', content: '', streaming: true, toolCalls: [] }])

    if (isAuto) {
      setAutopilotRun({ goal, phase: 'planning', steps: [] })
    }

    const applyAutoEvent = (ev: any) => {
      setAutopilotRun(prev => {
        const base = prev ?? { goal: ev.goal ?? '', phase: 'planning' as const, steps: [] as AutopilotRun['steps'] }
        switch (ev.event) {
          case 'plan':
            return {
              ...base,
              goal: ev.goal ?? base.goal,
              phase: 'running' as const,
              steps: (ev.tasks || []).map((t: any) => ({
                id: t.id,
                description: t.description,
                tool: t.tool,
                status: 'pending' as AutopilotStepStatus,
                error: null,
              })),
            }
          case 'step_start':
            return {
              ...base,
              phase: 'running' as const,
              steps: base.steps.map(s => (s.id === ev.task.id ? { ...s, status: 'running' as AutopilotStepStatus } : s)),
            }
          case 'step_done':
            return {
              ...base,
              steps: base.steps.map(s =>
                s.id === ev.task.id
                  ? {
                    ...s,
                    status: (ev.task.status === 'failed' ? 'failed' : 'completed') as AutopilotStepStatus,
                    result: ev.task.result,
                    error: ev.task.error,
                  }
                  : s,
              ),
            }
          case 'step_skipped':
            return {
              ...base,
              steps: base.steps.map(s =>
                s.id === ev.task.id ? { ...s, status: 'skipped' as AutopilotStepStatus } : s,
              ),
            }
          case 'aborted':
            return { ...base, phase: 'aborted' as const, abortedReason: ev.reason }
          case 'done':
            return { ...base, phase: 'done' as const, stats: ev.stats }
          default:
            return base
        }
      })
    }

    let acc = ''
    let lastFlush = 0
    const TOKEN_THROTTLE = 40
    const flushTokens = () => {
      lastFlush = performance.now()
      state.updateMessages(msgs => msgs.map(m => m.id === aid ? { ...m, content: acc } : m))
    }

    const stream = isAuto
      ? streamAutopilot(
        { goal, session_id: activeSessionId },
        (ev) => {
          if (ev.type === 'autopilot') {
            applyAutoEvent(ev)
            return
          }
          switch (ev.type) {
            case 'tokens':
              acc += ev.content
              if (performance.now() - lastFlush >= TOKEN_THROTTLE) flushTokens()
              break
            case 'tool_result':
              flushTokens()
              state.updateMessages(msgs => msgs.map(m =>
                m.id === aid ? { ...m, toolCalls: [...(m.toolCalls || []), ...(ev.tools || [])] } : m
              ))
              state.setOrb('executing')
              break
            case 'requires_confirmation':
              setPendingApproval({ id: ev.request_id, tool: ev.tool, args: ev.args })
              state.setOrb('idle')
              break
            case 'done':
              flushTokens()
              if (ev.final) {
                state.updateMessages(msgs => msgs.map(m =>
                  m.id === aid ? { ...m, content: ev.content || acc, streaming: false } : m
                ))
                state.setOrb('idle')
              }
              break
          }
        },
        (err) => {
          const isNetwork = err?.message?.includes('network') || err?.status === 0
          if (isNetwork) setBackendOnline(false)
          setAutopilotRun(prev => prev ? { ...prev, phase: 'aborted', abortedReason: err?.message || 'error' } : prev)
          state.updateMessages(msgs => msgs.map(m =>
            m.id === aid ? { ...m, content: isNetwork
              ? 'Backend offline — start `python api_server.py` on port 8080'
              : `Error: ${err.message || JSON.stringify(err)}`, streaming: false } : m
          ))
          state.setOrb('error')
          setTimeout(() => state.setOrb('idle'), 2000)
        },
        () => {
          state.setLoading(false)
          abortRef.current = null
        },
      )
      : streamChat(
      { message: text, session_id: activeSessionId, persona },
      (ev) => {
        switch (ev.type) {
          case 'plan':
            state.updateMessages(msgs => msgs.map(m =>
              m.id === aid ? { ...m, plan: ev.tasks.map((t: any, i: number) => `${i + 1}. ${t.description}`).join('\n') } : m
            ))
            state.setOrb('thinking')
            break
          case 'task_start': {
            const desc = (ev.task?.description || '').toLowerCase()
            if (desc.includes('search') || desc.includes('browse')) state.setOrb('searching')
            else if (desc.includes('code') || desc.includes('parse') || desc.includes('lint') || desc.includes('format')) state.setOrb('coding')
            else state.setOrb('reasoning')
            break
          }
          case 'tokens':
            acc += ev.content
            if (performance.now() - lastFlush >= TOKEN_THROTTLE) flushTokens()
            break
          case 'tool_result':
            flushTokens()
            state.updateMessages(msgs => msgs.map(m =>
              m.id === aid ? { ...m, toolCalls: [...(m.toolCalls || []), ...(ev.tools || [])] } : m
            ))
            state.setOrb('executing')
            break
          case 'requires_confirmation':
            setPendingApproval({ id: ev.request_id, tool: ev.tool, args: ev.args })
            state.setOrb('idle')
            break
          case 'task_done':
            flushTokens()
            state.setOrb('reasoning')
            break
          case 'fast':
            state.updateMessages(msgs => msgs.map(m =>
              m.id === aid ? { ...m, content: ev.content, streaming: false, reflex: ev.reflex } : m
            ))
            state.setOrb('idle')
            break
          case 'done':
            flushTokens()
            if (ev.final) {
              state.updateMessages(msgs => msgs.map(m =>
                m.id === aid ? { ...m, content: ev.content || acc, streaming: false } : m
              ))
              state.setOrb('idle')
            }
            break
        }
      },
      (err) => {
        const isNetwork = err?.message?.includes('network') || err?.status === 0
        if (isNetwork) setBackendOnline(false)
        state.updateMessages(msgs => msgs.map(m =>
          m.id === aid ? { ...m, content: isNetwork
            ? 'Backend offline — start `python api_server.py` on port 8080'
            : `Error: ${err.message || JSON.stringify(err)}`, streaming: false } : m
        ))
        state.setOrb('error')
        setTimeout(() => state.setOrb('idle'), 2000)
      },
      () => {
        state.setLoading(false)
        abortRef.current = null
      },
    )
    abortRef.current = stream
  }, [loading, activeSessionId, persona, handleSwitchProvider])

  // Stable ref for handleSend so effects always have the latest version
  const handleSendRef = useRef<(text: string) => void>(null as any)
  useEffect(() => { handleSendRef.current = handleSend })

  // Gesture-to-voice: open palm = start listening, fist = send
  const prevOpennessRef = useRef<number | null>(null)
  const gestureVoiceActive = useRef(false)

  useEffect(() => {
    if (!camActive || openness == null) return

    const prev = prevOpennessRef.current
    prevOpennessRef.current = openness

    if (openness > 0.7 && (prev == null || prev <= 0.5) && !gestureVoiceActive.current) {
      gestureVoiceActive.current = true
      resetTranscript()
      startVoiceInput()
      return
    }

    if (openness < 0.3 && (prev != null && prev >= 0.5) && gestureVoiceActive.current) {
      gestureVoiceActive.current = false
      const transcript = stopVoiceInput()
      if (transcript.trim()) {
        handleSendRef.current(transcript.trim())
      }
    }
  }, [camActive, openness, startVoiceInput, stopVoiceInput, resetTranscript])

  const sendMessage = useCallback((text: string) => {
    if (!text.trim() || loading) return
    handleSend(text)
  }, [loading, handleSend])

  const handleRegenerate = useCallback(() => {
    const msg = lastUserMsgRef.current
    if (!msg || state.get().loading) return
    state.updateMessages(msgs => {
      const idx = msgs.findLastIndex(m => m.role === 'assistant')
      if (idx === -1) return msgs
      return msgs.slice(0, idx)
    })
    handleSendRef.current(msg)
  }, [])

  /* Collect recent tool calls for Agent Activity panel */
  const recentTools = active.messages.flatMap(m => (m.toolCalls || [])).slice(-8)

  const handleToggleVoiceOutput = useCallback(() => {
    const next = !voiceOutputEnabled
    setVoiceOutputEnabled(next)
    state.set({ voiceOutputEnabled: next })
    if (!next) stopVoiceOutput()
  }, [voiceOutputEnabled, setVoiceOutputEnabled, stopVoiceOutput])

  const handleCycleLanguage = useCallback(() => {
    const current = state.get().voiceLanguage
    const idx = LANG_CYCLE.indexOf(current)
    const next = LANG_CYCLE[(idx + 1) % LANG_CYCLE.length]
    state.setVoiceLanguage(next)
  }, [])

  const handleSetPersona = useCallback((key: string) => {
    state.setPersona(key)
  }, [])

  const temperatureUnit: 'C' | 'F' = weather?.unit ?? 'C'
  const handleSetTemperatureUnit = useCallback(async (unit: 'C' | 'F') => {
    try {
      await setTemperatureUnit(unit === 'F' ? 'f' : 'c')
      setWeather(await getWeatherForCurrentLocation())
    } catch {}
  }, [])

  const handleAutomationToggle = useCallback(async (id: string) => {
    try {
      const updated = await toggleAutomation(id)
      setAutomations(prev => prev.map(a => a.id === id ? { ...a, enabled: updated.enabled } : a))
    } catch {}
  }, [])

  const handleAutomationDelete = useCallback(async (id: string) => {
    try {
      await deleteAutomation(id)
      setAutomations(prev => prev.filter(a => a.id !== id))
    } catch {}
  }, [])

  const handleAutomationTrigger = useCallback(async (id: string) => {
    try {
      await triggerAutomation(id)
    } catch {}
  }, [])

  const handleVisionCaptureCamera = useCallback(async () => {
    if (visionAnalyzing || !stream) return
    setVisionAnalyzing(true)
    try {
      const frame = captureFrame(stream)
      if (frame) {
        const result = await analyzeVisionImage(frame)
        setVisionCameraResult(result)
      }
    } catch {}
    setVisionAnalyzing(false)
  }, [visionAnalyzing, stream])

  const handleVisionCaptureScreen = useCallback(async () => {
    if (visionAnalyzing) return
    setVisionAnalyzing(true)
    try {
      const result = await getVisionScreen()
      setVisionScreenResult(result)
    } catch {}
    setVisionAnalyzing(false)
  }, [visionAnalyzing])

  const playBriefing = useCallback(() => {
    if (briefing && voiceOutputEnabled) {
      const tts = PERSONA_TTS[persona]
      speakResponse(briefing.summary, { ...tts, persona })
    }
  }, [briefing, voiceOutputEnabled, speakResponse, persona])

  // ─── Persist voice settings ───
  useEffect(() => {
    localStorage.setItem('friday_voice_output_enabled', String(voiceOutputEnabled))
  }, [voiceOutputEnabled])

  useEffect(() => {
    localStorage.setItem('friday_voice_language', voiceLanguage)
  }, [voiceLanguage])

  // Remember the wake-word choice across launches. The saved value is read before the persist effect below can overwrite it.
  const wakeWordWanted = useRef(((): boolean => {
    try { return localStorage.getItem('friday_wake_word_enabled') === 'true' } catch { return false }
  })())
  useEffect(() => {
    if (wakeWordWanted.current && voiceInputSupported) startWakeWord()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  useEffect(() => {
    try { localStorage.setItem('friday_wake_word_enabled', String(wakeWordActive)) } catch {}
  }, [wakeWordActive])

  const commandActions = [
    { id: 'new-session', label: 'New session', action: handleNewSession },
    { id: 'toggle-zen', label: zen ? 'Exit zen mode (dashboard)' : 'Enter zen mode', action: () => state.toggleZen() },
    { id: 'toggle-handsfree', label: handsFree ? 'Disable hands-free listening' : 'Enable hands-free listening', action: handleToggleHandsFree },
    { id: 'toggle-sidebar', label: 'Toggle sessions sidebar', action: () => setSidebarOpen(o => !o) },

    { id: 'toggle-camera', label: 'Gesture control', action: toggleCamera },
    { id: 'toggle-voice-output', label: 'Toggle voice output', action: handleToggleVoiceOutput },
    { id: 'cycle-language', label: `Voice language: ${voiceLanguage}`, action: handleCycleLanguage },
    { id: 'toggle-temp-unit', label: `Temperature: switch to °${temperatureUnit === 'C' ? 'F' : 'C'}`, action: () => handleSetTemperatureUnit(temperatureUnit === 'C' ? 'F' : 'C') },

    { id: 'persona-friday', label: 'Persona: FRIDAY', action: () => handleSetPersona('friday') },
    { id: 'persona-jarvis', label: 'Persona: J.A.R.V.I.S.', action: () => handleSetPersona('jarvis') },
    { id: 'persona-ultron', label: 'Persona: Ultron', action: () => handleSetPersona('ultron') },

    { id: 'provider-claude', label: `Model: Claude${providerStatus?.active === 'claude' ? ' (active)' : ''}`, action: () => handleSwitchProvider('claude') },
    { id: 'provider-ollama', label: `Model: Ollama (local)${providerStatus?.active === 'ollama' ? ' (active)' : ''}`, action: () => handleSwitchProvider('ollama') },
    { id: 'provider-openrouter', label: `Model: OpenRouter${providerStatus?.active === 'openrouter' ? ' (active)' : ''}`, action: () => handleSwitchProvider('openrouter') },

    { id: 'vision-screen', label: 'Analyze screen', action: handleVisionCaptureScreen },
    { id: 'vision-camera', label: 'Capture camera', action: handleVisionCaptureCamera },
  ]

  if (ambientActive) {
    commandActions.push(
      { id: 'exit-ambient', label: 'Exit ambient conversation', action: exitAmbient },
    )
  }

  if (voiceInputSupported && !ambientActive) {
    commandActions.push(
      { id: 'ambient-voice', label: 'Start ambient conversation', action: enterAmbient },
    )
  }

  if (voiceInputSupported) {
    commandActions.push(
      { id: 'voice-input', label: 'Voice input (hold mic)', action: () => startVoiceInput() },
    )
  }

  if (wakeWordActive) {
    commandActions.push(
      { id: 'stop-wake-word', label: 'Disable wake word', action: stopWakeWord },
    )
  } else if (voiceInputSupported) {
    commandActions.push(
      { id: 'start-wake-word', label: 'Enable wake word ("Hey Friday")', action: startWakeWord },
    )
  }

  return (
    <div className="h-full flex flex-col" style={{ background: 'var(--bg)' }}>
      <ConsoleDrawer />
      {!backendOnline && (
        <div className="fixed top-4 left-1/2 -translate-x-1/2 z-50 px-4 py-2 rounded-xl text-xs"
          style={{ background: 'rgba(239,68,68,0.15)', border: '1px solid rgba(239,68,68,0.3)', color: '#fca5a5' }}
        >
          Backend offline — start <code style={{ color: '#fbbf24' }}>python api_server.py</code> on port 8080
        </div>
      )}
      {backendOnline && !sseConnected && (
        <div className="fixed top-4 left-1/2 -translate-x-1/2 z-50 px-4 py-2 rounded-xl text-xs"
          style={{ background: 'rgba(251,191,36,0.15)', border: '1px solid rgba(251,191,36,0.3)', color: '#fde68a' }}
        >
          Reconnecting…
        </div>
      )}

      {/* Proactive alerts */}
      {alerts.length > 0 && (
        <div className="fixed top-4 right-4 z-50 flex flex-col gap-2 pointer-events-none">
          {alerts.map((a, i) => (
            <AlertToast key={a.timestamp + '-' + i} alert={a} onDismiss={() => dismissAlert(i)} />
          ))}
        </div>
      )}

      {/* Tool call approval */}
      {pendingApproval && (
        <ApprovalDialog request={pendingApproval} onResolve={handleApproval} />
      )}

      <ToastContainer />

      <CameraIndicator
        stream={camActive ? stream : null}
        active={camActive}
        openness={openness}
        onToggle={toggleCamera}
        voiceInputStatus={voiceInputStatus}
        voiceOutputStatus={voiceOutputStatus}
      />

      {camActive && camStatus === 'idle' && (
        <div className="fixed inset-0 z-50 flex items-center justify-center" style={{ background: 'rgba(0,0,0,0.6)' }}>
          <div className="rounded-2xl p-8 text-center max-w-sm w-full glass blue-glow">
            <p className="text-sm mb-2" style={{ color: '#e5e5e5' }}>Gesture Control</p>
            <p className="text-xs mb-3" style={{ color: '#a0a0a8' }}>Friday needs camera access to detect hand gestures.</p>
            <button
              onClick={requestAccess}
              className="px-6 py-2 rounded-xl text-sm transition-all hover:scale-105 active:scale-95"
              style={{
                background: 'linear-gradient(135deg, var(--gold), var(--gold-bright))',
                color: '#000',
                fontWeight: 500,
              }}
            >
              Grant Access
            </button>
          </div>
        </div>
      )}

      {camActive && camStatus === 'denied' && (
        <div className="fixed inset-0 z-50 flex items-center justify-center" style={{ background: 'rgba(0,0,0,0.6)' }}>
          <div className="rounded-2xl p-8 text-center max-w-sm w-full glass">
            <p className="text-sm mb-2" style={{ color: '#e5e5e5' }}>Camera Access Denied</p>
            <p className="text-xs mb-6" style={{ color: '#a0a0a8' }}>Allow camera access in browser settings and try again.</p>
            <button
              onClick={toggleCamera}
              className="px-6 py-2 rounded-xl text-sm transition-all hover:scale-105 active:scale-95 glass glass-hover"
              style={{ color: '#a0a0a8' }}
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      <div className="relative flex flex-col h-full" style={{ zIndex: 10 }}>
        {zen ? (
          <div className="relative h-full">
            <ZenStage
              orbState={orbDisplayState}
              metrics={{
                latency: metricsState.latency,
                model: metricsState.model,
                provider: metricsState.provider,
                memory: metricsState.memory,
                tokenUsage: metricsState.tokenUsage,
              }}
              messages={active.messages}
              autopilotRun={autopilotRun}
              onSend={sendMessage}
              onStop={handleStop}
              onRegenerate={handleRegenerate}
              loading={loading}
              voiceInputSupported={voiceInputSupported}
              voiceStatus={voiceInputStatus}
              voiceInterim={interimTranscript}
              voiceLanguage={voiceLanguage}
              onVoiceStart={() => { exitAmbient(); cancelAutoRestart(); resetTranscript(); startVoiceInput(voiceLanguage) }}
              onVoiceStop={() => { cancelAutoRestart(); return stopVoiceInput() }}
              onCycleLanguage={handleCycleLanguage}
              onToggleDashboard={() => state.toggleZen()}
              handsFree={handsFree}
              ambientActive={ambientActive}
              onToggleHandsFree={handleToggleHandsFree}
              persona={persona}
              onToggleFloatingOrb={toggleFloatingOrb}
              continuity={continuity}
            computerReady={computerReady}
            blackout={blackout}
            temperature={weather?.temperature ?? null}
            temperatureUnit={weather?.unit}
            location={weather?.location ?? ''}
            time={now}
            handPosition={handPosition}
            voiceActivity={voiceInputStatus === 'listening' || voiceOutputStatus === 'speaking'}
            />
            {showOnboarding && (
              <Onboarding
                onDismiss={() => setShowOnboarding(false)}
                onSuggest={text => sendMessage(text)}
              />
            )}
          </div>
        ) : (
        <>
        <StatusRibbon
          systemInfo={systemInfo}
          latency={metricsState.latency}
          orbState={orbDisplayState}
          memory={metricsState.memory}
          backendOnline={backendOnline}
          onCommandPalette={() => setCommandOpen(o => !o)}
          voiceOutputEnabled={voiceOutputEnabled}
          onToggleVoiceOutput={handleToggleVoiceOutput}
          voiceInputStatus={voiceInputStatus}
          voiceOutputStatus={voiceOutputStatus}
          ambientActive={ambientActive}
          onExitAmbient={exitAmbient}
          persona={persona}
          onToggleFloatingOrb={toggleFloatingOrb}
        />

        <div className="flex-1 flex min-h-0">
          {sidebarOpen && (
            <LeftSidebar
              sessions={sessions}
              activeId={activeSessionId}
              onSelect={id => state.set({ activeSessionId: id })}
              onNew={handleNewSession}
              onDelete={handleDeleteSession}
              onSettings={() => setSettingsOpen(true)}
              outputDir={outputDir}
              onSetOutputDir={handleSetOutputDir}
            />
          )}

          <main className="flex-1 flex flex-col min-w-0">
            <div className="flex-1 flex flex-col items-center relative min-h-0">
              <div className="w-full max-w-[720px] flex-1 flex flex-col">
                <div className={`relative flex flex-col min-h-0 ${autopilotRun ? 'flex-1' : ''}`}>
                  <AiCore
                    orbState={orbDisplayState}
                    metrics={{
                      latency: metricsState.latency,
                      model: metricsState.model,
                      provider: metricsState.provider,
                      memory: metricsState.memory,
                      tokenUsage: metricsState.tokenUsage,
                    }}
                    onCommand={sendMessage}
                    hasMessages={!autopilotRun && active.messages.length > 0}
                    handPosition={handPosition}
                    voiceActivity={voiceInputStatus === 'listening' || voiceOutputStatus === 'speaking'}
                  />
                  {autopilotRun && <BrainView run={autopilotRun} size={320} />}
                </div>

                {active.messages.length > 0 && (
                  <div className="w-full flex-1 overflow-y-auto space-y-6 px-8 pb-4">
                    {active.messages.length > 1 && (
                      <div className="sticky top-0 z-10 pb-2" style={{ background: 'var(--bg)' }}>
                        <input
                          value={searchQuery}
                          onChange={e => setSearchQuery(e.target.value)}
                          placeholder="Search messages..."
                          className="w-full rounded-xl px-3 py-2 text-xs outline-none transition-all"
                          style={{
                            background: 'rgba(255,255,255,0.04)',
                            border: searchQuery ? '1px solid rgba(212,160,64,0.2)' : '1px solid rgba(255,255,255,0.06)',
                            color: '#999',
                          }}
                        />
                      </div>
                    )}
                    {filteredMessages.length === 0 && searchQuery && (
                      <div className="text-center py-8 text-xs" style={{ color: '#666' }}>No messages match "{searchQuery}"</div>
                    )}
                    {filteredMessages.map((m, idx) => (
                      <MessageBubble
                        key={m.id}
                        message={m}
                        index={idx}
                        onRegenerate={m.role === 'assistant' && !m.streaming ? handleRegenerate : undefined}
                        onStop={m.role === 'assistant' && m.streaming ? handleStop : undefined}
                      />
                    ))}
                    <div ref={messagesEndRef} />
                  </div>
                )}
              </div>
            </div>

            <InputBar
              onSend={sendMessage}
              loading={loading}
              onVoiceStart={() => { exitAmbient(); cancelAutoRestart(); resetTranscript(); startVoiceInput(voiceLanguage) }}
              onVoiceStop={() => { cancelAutoRestart(); return stopVoiceInput() }}
              voiceStatus={voiceInputStatus}
              voiceInterim={interimTranscript}
              isVoiceSupported={voiceInputSupported}
              voiceLanguage={voiceLanguage}
              onCycleLanguage={handleCycleLanguage}
            />
          </main>

          <Suspense fallback={<div className="w-80 shrink-0" />}>
            <IntelligencePanel
              news={news}
              weather={weather}
              stocks={stocks}
              repos={repos}
              systemInfo={systemInfo}
              recentTools={recentTools}
              loading={!dataLoaded}
              earthquakes={earthquakes}
              crypto={crypto}
              space={space}
              cve={cve}
              clocks={clocks}
              memoryData={memoryData}
              onMemoryDelete={handleDeleteMemory}
              screenData={screenData}
              computerStatus={computerStatus}
              onRefreshComputer={() => {
                getComputerStatus().then(d => { setComputerReady(Boolean(d.mouse_keyboard && d.window_management)); setComputerStatus(d) }).catch(() => {})
              }}
              calendarEvents={calendarEvents}
              calendarAuth={calendarAuth}
              emailMessages={emailMessages}
              emailUnread={emailUnread}
              emailAuth={emailAuth}
              onCalendarConnect={handleGoogleConnect}
              onEmailConnect={handleGoogleConnect}
              briefing={briefing}
              onPlayBriefing={playBriefing}
              voiceOutputEnabled={voiceOutputEnabled}
              automations={automations}
              onAutomationToggle={handleAutomationToggle}
              onAutomationDelete={handleAutomationDelete}
              onAutomationTrigger={handleAutomationTrigger}
              visionScreenResult={visionScreenResult}
              visionCameraResult={visionCameraResult}
              onVisionCaptureCamera={handleVisionCaptureCamera}
              onVisionCaptureScreen={handleVisionCaptureScreen}
              visionAnalyzing={visionAnalyzing}
              diaryRefreshToken={diaryRefreshToken}
              panelVisibility={intelligenceLayout.visibility}
              cardOrder={intelligenceLayout.cardOrder}
              detailOrder={intelligenceLayout.detailOrder}
              fullWidthPanels={intelligenceLayout.fullWidth}
              onPanelReorder={reorderIntelligencePanels}
            />
          </Suspense>
        </div>
        </>
        )}
      </div>

      <Suspense fallback={null}>
        <CommandPalette
          open={commandOpen}
          onClose={() => setCommandOpen(false)}
          commands={commandActions}
        />
      </Suspense>

      {settingsOpen && (
        <Suspense fallback={null}>
        <SettingsPanel
          onClose={() => setSettingsOpen(false)}
          voiceOutputEnabled={voiceOutputEnabled}
          onToggleVoiceOutput={handleToggleVoiceOutput}
          voiceLanguage={voiceLanguage}
          onCycleLanguage={handleCycleLanguage}
          wakeWordActive={wakeWordActive}
          onToggleWakeWord={wakeWordActive ? stopWakeWord : startWakeWord}
          camActive={camActive}
          onToggleCamera={toggleCamera}
          backendOnline={backendOnline}
          calendarAuth={calendarAuth}
          emailAuth={emailAuth}
          onGoogleConnect={handleGoogleConnect}
          persona={persona}
          temperatureUnit={temperatureUnit}
          onSetTemperatureUnit={handleSetTemperatureUnit}
          onSetPersona={handleSetPersona}
          providerStatus={providerStatus}
          onSetProvider={(name) => handleSwitchProvider(name)}
          intelligenceVisibility={intelligenceLayout.visibility}
          onToggleIntelligencePanel={toggleIntelligencePanel}
          intelligenceFullWidth={intelligenceLayout.fullWidth}
          onToggleIntelligenceFullWidth={toggleIntelligencePanelFullWidth}
        />
        </Suspense>
      )}
    </div>
  )
}

export default App
