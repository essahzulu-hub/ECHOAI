'use client'

import { useState, useEffect, useCallback, useRef } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import clsx from 'clsx'
import { useSpeechRec } from '@/hooks/useSpeechRec'
import { speak, stopSpeaking } from '@/lib/elevenlabs'
import type { WSState } from '@/hooks/useEchoWS'

interface Props {
  onCommand:       (text: string) => void
  wsState:         WSState
  latestFeedback:  string
}

export default function VoicePanel({ onCommand, wsState, latestFeedback }: Props) {
  const [textInput,    setTextInput]    = useState('')
  const [lastCommand,  setLastCommand]  = useState('')
  const [speaking,     setSpeaking]     = useState(false)
  const [autoSpeak,    setAutoSpeak]    = useState(true)
  const lastFeedbackRef = useRef('')

  // Speak feedback via ElevenLabs when it changes
  useEffect(() => {
    if (!latestFeedback || latestFeedback === lastFeedbackRef.current) return
    lastFeedbackRef.current = latestFeedback
    if (!autoSpeak) return

    setSpeaking(true)
    speak(latestFeedback).finally(() => setSpeaking(false))
  }, [latestFeedback, autoSpeak])

  const handleCommand = useCallback((text: string) => {
    const clean = text.trim()
    if (!clean) return
    setLastCommand(clean)
    setTextInput('')
    onCommand(clean)
  }, [onCommand])

  const { listening, partial, transcript, supported, start, stop, clearTranscript } =
    useSpeechRec(handleCommand)

  const toggleMic = useCallback(() => {
    if (listening) {
      stop()
    } else {
      clearTranscript()
      start()
    }
  }, [listening, start, stop, clearTranscript])

  const submitText = useCallback(() => {
    handleCommand(textInput)
  }, [textInput, handleCommand])

  // Tap-to-play handler for autoplay-blocked browsers
  useEffect(() => {
    const handler = (e: Event) => {
      const { url } = (e as CustomEvent).detail
      // Show a floating button — handled inline below via state
    }
    window.addEventListener('echoctl:playblocked', handler)
    return () => window.removeEventListener('echoctl:playblocked', handler)
  }, [])

  const displayText = partial || transcript || (listening ? '' : '')

  return (
    <div className="flex flex-col items-center gap-6">

      {/* ── Mic button ── */}
      <div className="relative flex items-center justify-center mt-6">
        {/* Wave rings when listening */}
        {listening && (
          <>
            {[1,2,3].map(i => (
              <span
                key={i}
                className="mic-ring absolute inset-0 rounded-full border-2 border-cyan/30"
                style={{ animationDelay: `${(i-1) * 0.4}s` }}
              />
            ))}
          </>
        )}

        <motion.button
          whileTap={{ scale: .92 }}
          onClick={toggleMic}
          disabled={!supported || wsState !== 'connected'}
          className={clsx(
            'relative w-24 h-24 rounded-full flex items-center justify-center',
            'transition-all duration-300 touch',
            listening
              ? 'bg-red/20 border-2 border-red shadow-[0_0_40px_rgba(255,45,85,.4)]'
              : wsState === 'connected'
                ? 'bg-cyan/10 border-2 border-cyan shadow-[0_0_24px_rgba(0,240,200,.25)] hover:bg-cyan/20'
                : 'bg-bg3 border-2 border-line opacity-50 cursor-not-allowed',
          )}
          aria-label={listening ? 'Stop listening' : 'Start listening'}
        >
          {/* Waveform animation while listening */}
          {listening ? (
            <div className="flex items-end gap-[3px] h-8">
              {[...Array(7)].map((_, i) => (
                <div
                  key={i}
                  className="wave-bar w-[3px] rounded-full bg-red"
                  style={{ height: '100%' }}
                />
              ))}
            </div>
          ) : speaking ? (
            <div className="flex items-end gap-[3px] h-8">
              {[...Array(7)].map((_, i) => (
                <div
                  key={i}
                  className="wave-bar w-[3px] rounded-full bg-cyan"
                  style={{ height: '100%', animationDuration: '0.8s' }}
                />
              ))}
            </div>
          ) : (
            <span className="text-4xl leading-none" aria-hidden>🎙️</span>
          )}
        </motion.button>
      </div>

      {/* ── Status label ── */}
      <p className={clsx(
        'font-mono text-xs tracking-widest uppercase transition-colors',
        listening  ? 'text-red animate-blink' :
        speaking   ? 'text-cyan animate-blink':
        wsState !== 'connected' ? 'text-dim' : 'text-dim',
      )}>
        {listening  ? '● LISTENING…'          :
         speaking   ? '◀ SPEAKING…'            :
         wsState === 'connecting' ? '○ CONNECTING…' :
         wsState !== 'connected'  ? '○ DISCONNECTED' :
         !supported               ? '○ MIC UNSUPPORTED' :
                                    '○ TAP TO SPEAK'}
      </p>

      {/* ── Live transcript display ── */}
      <AnimatePresence>
        {(displayText || lastCommand) && (
          <motion.div
            initial={{ opacity: 0, scale: .97 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0 }}
            className="w-full glass rounded-2xl p-4 min-h-[60px] flex items-center"
          >
            {displayText ? (
              <p className="font-mono text-sm text-yellow leading-relaxed">
                ⟳ {displayText}
              </p>
            ) : (
              <p className="font-mono text-sm text-text leading-relaxed">
                <span className="text-dim">▸ </span>{lastCommand}
              </p>
            )}
          </motion.div>
        )}
      </AnimatePresence>

      {/* ── ElevenLabs feedback display ── */}
      <AnimatePresence>
        {latestFeedback && (
          <motion.div
            key={latestFeedback}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="w-full rounded-2xl p-4 border border-cyan/20 bg-cyan/5"
          >
            <div className="flex items-start gap-2">
              <span className="text-cyan text-lg flex-shrink-0 mt-0.5">
                {speaking ? '🔊' : '💬'}
              </span>
              <div className="flex-1 min-w-0">
                <p className="font-mono text-[10px] text-dim uppercase tracking-wider mb-1">
                  ElevenLabs Response
                </p>
                <p className="font-mono text-sm text-cyan leading-relaxed">
                  {latestFeedback}
                </p>
              </div>
              {speaking && (
                <button
                  onClick={() => { stopSpeaking(); setSpeaking(false) }}
                  className="flex-shrink-0 text-dim hover:text-red transition-colors touch p-1"
                  title="Stop speaking"
                >
                  ⏹
                </button>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* ── Auto-speak toggle ── */}
      <div className="flex items-center gap-3 w-full">
        <span className="font-mono text-xs text-dim">Auto-speak responses</span>
        <button
          onClick={() => setAutoSpeak(p => !p)}
          className={clsx(
            'ml-auto relative w-12 h-6 rounded-full transition-colors touch',
            autoSpeak ? 'bg-cyan/30 border border-cyan/50' : 'bg-bg3 border border-line',
          )}
        >
          <span
            className={clsx(
              'absolute top-0.5 w-5 h-5 rounded-full transition-all duration-200',
              autoSpeak ? 'left-6 bg-cyan' : 'left-0.5 bg-dim',
            )}
          />
        </button>
      </div>

      {/* ── Text input fallback ── */}
      <div className="w-full flex gap-2">
        <input
          type="text"
          value={textInput}
          onChange={e => setTextInput(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter') submitText() }}
          placeholder="Type a command…"
          className="flex-1 bg-bg3 border border-line rounded-xl px-4 py-3 font-mono text-sm text-text placeholder-dim focus:outline-none focus:border-cyan focus:bg-cyan/5 transition-colors touch"
          disabled={wsState !== 'connected'}
        />
        <button
          onClick={submitText}
          disabled={!textInput.trim() || wsState !== 'connected'}
          className="px-4 py-3 bg-cyan/10 border border-cyan/30 text-cyan rounded-xl font-mono text-sm hover:bg-cyan/20 disabled:opacity-40 disabled:cursor-not-allowed transition-colors touch"
        >
          ▶
        </button>
      </div>

      {/* ── Quick commands ── */}
      <div className="w-full">
        <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-2">Quick Commands</p>
        <div className="grid grid-cols-2 gap-2">
          {[
            { label: '🔋 Battery',     cmd: 'battery status'     },
            { label: '📶 WiFi On',     cmd: 'wifi on'             },
            { label: '📴 WiFi Off',    cmd: 'wifi off'            },
            { label: '🔵 BT On',       cmd: 'bluetooth on'        },
            { label: '📱 WhatsApp',    cmd: 'open whatsapp'       },
            { label: '🕐 Time',        cmd: 'what time is it'     },
            { label: '📸 Screenshot',  cmd: 'screenshot'          },
            { label: '🤖 Robot Fwd',   cmd: 'move forward'        },
          ].map(({ label, cmd }) => (
            <button
              key={cmd}
              onClick={() => handleCommand(cmd)}
              disabled={wsState !== 'connected'}
              className="glass rounded-xl py-2.5 px-3 font-mono text-xs text-text hover:border-cyan/40 hover:text-cyan transition-colors disabled:opacity-40 disabled:cursor-not-allowed touch text-left"
            >
              {label}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
