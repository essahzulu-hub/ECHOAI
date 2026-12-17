'use client'

import { useState, useEffect, useCallback, useRef } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import clsx from 'clsx'
import { useEchoWS } from '@/hooks/useEchoWS'
import type {
  SystemStatus, LogEntry, CommandEntry, Tab, WSMessage,
  WSStatus, WSResult, WSLog
} from '@/lib/types'

import VoicePanel    from './VoicePanel'
import RobotPad      from './RobotPad'
import CommandLog    from './CommandLog'
import StatusGrid    from './StatusGrid'
import VoiceSelector from './VoiceSelector'

const TABS: { id: Tab; icon: string; label: string }[] = [
  { id: 'voice',    icon: '🎙️', label: 'Voice'    },
  { id: 'robot',    icon: '🤖', label: 'Robot'    },
  { id: 'logs',     icon: '📋', label: 'Logs'     },
  { id: 'settings', icon: '⚙️', label: 'Settings' },
]

const INITIAL_STATUS: SystemStatus = {
  battery: -1, charging: false,
  wifi: false, wifi_ssid: '',
  bluetooth: false,
  cpu: 0, ram_pct: 0,
  connected: false,
}

export default function Dashboard() {
  const [tab,      setTab]     = useState<Tab>('voice')
  const [status,   setStatus]  = useState<SystemStatus>(INITIAL_STATUS)
  const [logs,     setLogs]    = useState<LogEntry[]>([])
  const [cmds,     setCmds]    = useState<CommandEntry[]>([])
  const [feedback, setFeedback]= useState<string>('')

  const { state, send, subscribe } = useEchoWS()
  const idRef = useRef(0)
  const nextId = () => String(++idRef.current)

  // Handle incoming WebSocket messages
  useEffect(() => {
    return subscribe((msg: WSMessage) => {
      switch (msg.type) {
        case 'status': {
          const s = msg as WSStatus
          setStatus(prev => ({
            ...prev,
            battery:  s.battery  ?? prev.battery,
            charging: s.charging ?? prev.charging,
            wifi:     s.wifi     ?? prev.wifi,
            wifi_ssid:s.wifi_ssid?? prev.wifi_ssid,
            cpu:      s.cpu      ?? prev.cpu,
            ram_pct:  s.ram_pct  ?? prev.ram_pct,
          }))
          break
        }
        case 'result': {
          const r = msg as WSResult
          setFeedback(r.feedback)
          setCmds(prev => {
            const entry: CommandEntry = {
              id:       nextId(),
              text:     r.action,
              action:   r.action,
              feedback: r.feedback,
              success:  r.success,
              ts:       new Date().toISOString(),
            }
            return [entry, ...prev].slice(0, 100)
          })
          break
        }
        case 'log': {
          const l = msg as WSLog
          setLogs(prev => {
            const entry: LogEntry = {
              id:      nextId(),
              level:   l.level,
              message: l.message,
              ts:      l.ts,
            }
            return [entry, ...prev].slice(0, 200)
          })
          break
        }
      }
    })
  }, [subscribe])

  // Update connected state
  useEffect(() => {
    setStatus(prev => ({ ...prev, connected: state === 'connected' }))
  }, [state])

  const onCommand = useCallback((text: string) => {
    setCmds(prev => {
      const entry: CommandEntry = {
        id: nextId(), text, action: '…',
        feedback: '…', success: true,
        ts: new Date().toISOString(),
      }
      return [entry, ...prev].slice(0, 100)
    })
    send({ type: 'command', text })
  }, [send])

  const onRobot = useCallback((dir: string) => {
    send({ type: 'robot', direction: dir })
  }, [send])

  return (
    <div className="relative min-h-screen bg-bg flex flex-col overflow-hidden">
      {/* ── Background radial glow ── */}
      <div
        className="pointer-events-none fixed inset-0 z-0"
        style={{
          background: 'radial-gradient(ellipse 60% 40% at 50% 0%, rgba(0,240,200,.07) 0%, transparent 70%)',
        }}
      />

      {/* ── Header ── */}
      <header className="relative z-10 flex items-center gap-3 px-4 py-3 border-b border-line">
        {/* Logo */}
        <div
          className="w-9 h-9 rounded-lg flex items-center justify-center font-mono font-bold text-sm text-bg flex-shrink-0"
          style={{ background: 'linear-gradient(135deg, #00f0c8 0%, #0074ff 100%)', boxShadow: '0 0 16px rgba(0,240,200,.4)' }}
        >
          EC
        </div>
        <div>
          <h1 className="font-sans font-extrabold text-white text-lg leading-none tracking-tight">ECHOCTL</h1>
          <p className="font-mono text-[9px] text-dim uppercase tracking-widest">Voice Device Control</p>
        </div>

        {/* Status indicators */}
        <div className="ml-auto flex items-center gap-3">
          {/* Battery */}
          {status.battery >= 0 && (
            <div className="hidden sm:flex items-center gap-1.5">
              <span className="font-mono text-[10px] text-dim">
                {status.charging ? '⚡' : '🔋'}
              </span>
              <span className="font-mono text-[10px] text-text">{status.battery}%</span>
            </div>
          )}
          {/* WiFi */}
          <span className={clsx(
            'font-mono text-[10px]',
            status.wifi ? 'text-green' : 'text-dim',
          )}>
            {status.wifi ? '▲ WiFi' : '– WiFi'}
          </span>
          {/* WS connection dot */}
          <div className={clsx(
            'flex items-center gap-1.5 font-mono text-[10px]',
            state === 'connected'   ? 'text-green'  :
            state === 'connecting'  ? 'text-yellow' : 'text-red',
          )}>
            <span
              className={clsx(
                'w-2 h-2 rounded-full',
                state === 'connected'  ? 'bg-green  animate-pulse-glow' :
                state === 'connecting' ? 'bg-yellow animate-blink'       : 'bg-red',
              )}
            />
            <span className="hidden sm:inline">
              {state === 'connected' ? 'LIVE' : state === 'connecting' ? 'CONN…' : 'OFF'}
            </span>
          </div>
        </div>
      </header>

      {/* ── Feedback banner ── */}
      <AnimatePresence>
        {feedback && (
          <motion.div
            key={feedback}
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: .3 }}
            className="relative z-10 mx-4 mt-2 px-4 py-2 rounded-lg font-mono text-xs text-cyan border border-cyan/20 bg-cyan/5"
          >
            ▸ {feedback}
          </motion.div>
        )}
      </AnimatePresence>

      {/* ── Status grid (always visible above tabs) ── */}
      <div className="relative z-10 px-4 pt-3">
        <StatusGrid status={status} />
      </div>

      {/* ── Tab content ── */}
      <main className="relative z-10 flex-1 overflow-y-auto px-4 py-4">
        <AnimatePresence mode="wait">
          <motion.div
            key={tab}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -10 }}
            transition={{ duration: .2 }}
          >
            {tab === 'voice'    && <VoicePanel    onCommand={onCommand} wsState={state} latestFeedback={feedback} />}
            {tab === 'robot'    && <RobotPad      onMove={onRobot} connected={state === 'connected'} />}
            {tab === 'logs'     && <CommandLog    commands={cmds} logs={logs} />}
            {tab === 'settings' && <VoiceSelector />}
          </motion.div>
        </AnimatePresence>
      </main>

      {/* ── Bottom tab bar ── */}
      <nav className="relative z-10 flex border-t border-line bg-bg2">
        {TABS.map(t => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={clsx(
              'flex-1 flex flex-col items-center justify-center gap-1 py-2.5 touch transition-colors',
              tab === t.id
                ? 'text-cyan border-t-2 border-cyan -mt-px bg-cyan/5'
                : 'text-dim border-t-2 border-transparent',
            )}
          >
            <span className="text-lg leading-none">{t.icon}</span>
            <span className="font-mono text-[9px] tracking-wider uppercase">{t.label}</span>
          </button>
        ))}
      </nav>
    </div>
  )
}
