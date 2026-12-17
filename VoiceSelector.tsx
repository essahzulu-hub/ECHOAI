'use client'

import { useState, useEffect, useCallback, useRef } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import clsx from 'clsx'
import { speak, fetchVoices, stopSpeaking } from '@/lib/elevenlabs'
import type { ELVoice } from '@/lib/types'

const MODELS = [
  { id: 'eleven_multilingual_v2', label: 'Multilingual v2',  desc: 'Best quality, 29 languages'     },
  { id: 'eleven_flash_v2_5',      label: 'Flash v2.5',       desc: 'Ultra-low latency, fast'         },
  { id: 'eleven_turbo_v2_5',      label: 'Turbo v2.5',       desc: 'Fast + high quality balance'     },
  { id: 'eleven_monolingual_v1',  label: 'Monolingual v1',   desc: 'English only, classic'           },
]

const PREVIEW_TEXTS = [
  'Hello! I am ECHOCTL, your voice-controlled assistant.',
  'WiFi has been turned on successfully.',
  'Warning: battery level is at 15 percent.',
  'Robot is moving forward.',
]

export default function VoiceSelector() {
  const [voices,        setVoices]       = useState<ELVoice[]>([])
  const [loading,       setLoading]      = useState(false)
  const [error,         setError]        = useState('')
  const [selectedId,    setSelectedId]   = useState(() =>
    typeof localStorage !== 'undefined'
      ? localStorage.getItem('echoctl_voice_id') ?? ''
      : '',
  )
  const [selectedModel, setSelectedModel]= useState(() =>
    typeof localStorage !== 'undefined'
      ? localStorage.getItem('echoctl_model') ?? 'eleven_multilingual_v2'
      : 'eleven_multilingual_v2',
  )
  const [stability,     setStability]    = useState(() =>
    parseFloat(typeof localStorage !== 'undefined'
      ? localStorage.getItem('echoctl_stability') ?? '0.5'
      : '0.5'),
  )
  const [similarity,    setSimilarity]   = useState(() =>
    parseFloat(typeof localStorage !== 'undefined'
      ? localStorage.getItem('echoctl_similarity') ?? '0.75'
      : '0.75'),
  )
  const [previewing,    setPreviewing]   = useState(false)
  const [previewText,   setPreviewText]  = useState(PREVIEW_TEXTS[0])
  const [search,        setSearch]       = useState('')
  const [filter,        setFilter]       = useState<'all' | 'premade' | 'cloned'>('all')
  const [saved,         setSaved]        = useState(false)
  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    loadVoices()
    return () => { mountedRef.current = false }
  }, [])

  const loadVoices = async () => {
    setLoading(true)
    setError('')
    try {
      const list = await fetchVoices()
      if (!mountedRef.current) return
      if (list.length === 0) {
        setError('No voices returned. Check ELEVENLABS_API_KEY in .env.local')
      }
      setVoices(list)
      // Auto-select first voice if none saved
      if (!selectedId && list.length > 0) {
        setSelectedId(list[0].id)
      }
    } catch (e) {
      if (mountedRef.current) setError(String(e))
    } finally {
      if (mountedRef.current) setLoading(false)
    }
  }

  const save = useCallback(() => {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem('echoctl_voice_id',    selectedId)
      localStorage.setItem('echoctl_model',        selectedModel)
      localStorage.setItem('echoctl_stability',    String(stability))
      localStorage.setItem('echoctl_similarity',   String(similarity))
    }
    setSaved(true)
    setTimeout(() => setSaved(false), 2500)
  }, [selectedId, selectedModel, stability, similarity])

  const preview = useCallback(async (voiceId: string) => {
    if (previewing) { stopSpeaking(); setPreviewing(false); return }
    setPreviewing(true)
    try {
      await speak(previewText, voiceId, selectedModel)
    } finally {
      if (mountedRef.current) setPreviewing(false)
    }
  }, [previewing, previewText, selectedModel])

  const filtered = voices.filter(v => {
    const matchSearch = v.name.toLowerCase().includes(search.toLowerCase())
    const matchFilter = filter === 'all' || v.category === filter
    return matchSearch && matchFilter
  })

  return (
    <div className="flex flex-col gap-4">

      {/* Header */}
      <div className="flex items-center gap-3">
        <div>
          <h2 className="font-sans font-bold text-white text-base">ElevenLabs Settings</h2>
          <p className="font-mono text-[10px] text-dim">Voice, model & synthesis config</p>
        </div>
        <button
          onClick={loadVoices}
          disabled={loading}
          className="ml-auto font-mono text-xs text-dim hover:text-cyan transition-colors touch px-2"
        >
          {loading ? '⟳ Loading…' : '↺ Refresh'}
        </button>
      </div>

      {/* Error */}
      {error && (
        <div className="glass rounded-xl p-3 border-red/30 bg-red/5">
          <p className="font-mono text-xs text-red">{error}</p>
        </div>
      )}

      {/* Model picker */}
      <div>
        <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-2">Model</p>
        <div className="grid grid-cols-1 gap-2">
          {MODELS.map(m => (
            <button
              key={m.id}
              onClick={() => setSelectedModel(m.id)}
              className={clsx(
                'glass rounded-xl p-3 text-left transition-all touch',
                selectedModel === m.id
                  ? 'border-cyan/50 bg-cyan/8 glow-border'
                  : 'hover:border-cyan/20',
              )}
            >
              <div className="flex items-center gap-2">
                <span className={clsx(
                  'w-3 h-3 rounded-full flex-shrink-0 border-2 transition-colors',
                  selectedModel === m.id ? 'border-cyan bg-cyan' : 'border-line',
                )} />
                <div>
                  <p className="font-mono text-xs text-text font-bold">{m.label}</p>
                  <p className="font-mono text-[9px] text-dim">{m.desc}</p>
                </div>
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Voice search + filter */}
      <div>
        <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-2">
          Voice ({voices.length} available)
        </p>
        <input
          type="text"
          value={search}
          onChange={e => setSearch(e.target.value)}
          placeholder="Search voices…"
          className="w-full bg-bg3 border border-line rounded-xl px-3 py-2.5 font-mono text-xs text-text placeholder-dim focus:outline-none focus:border-cyan transition-colors mb-2 touch"
        />
        <div className="flex gap-1 mb-3">
          {(['all', 'premade', 'cloned'] as const).map(f => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={clsx(
                'flex-1 py-1.5 rounded-lg font-mono text-[9px] uppercase tracking-wider transition-colors touch',
                filter === f ? 'bg-cyan/15 text-cyan border border-cyan/30' : 'bg-bg3 text-dim',
              )}
            >
              {f}
            </button>
          ))}
        </div>

        {/* Voice cards */}
        <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
          {loading && (
            <p className="font-mono text-xs text-dim text-center py-4">Loading voices…</p>
          )}
          {!loading && filtered.length === 0 && voices.length > 0 && (
            <p className="font-mono text-xs text-dim text-center py-4">No voices match search</p>
          )}
          <AnimatePresence initial={false}>
            {filtered.map(v => (
              <motion.div
                key={v.id}
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                className={clsx(
                  'glass rounded-xl p-3 flex items-center gap-3 transition-all',
                  selectedId === v.id ? 'border-cyan/50 bg-cyan/8' : 'hover:border-cyan/20',
                )}
              >
                <button
                  onClick={() => setSelectedId(v.id)}
                  className="flex-1 text-left touch"
                >
                  <div className="flex items-center gap-2">
                    <span className={clsx(
                      'w-3 h-3 rounded-full flex-shrink-0 border-2 transition-colors',
                      selectedId === v.id ? 'border-cyan bg-cyan' : 'border-line',
                    )} />
                    <div>
                      <p className="font-mono text-xs text-text font-bold">{v.name}</p>
                      <p className="font-mono text-[8px] text-dim capitalize">{v.category}</p>
                    </div>
                  </div>
                </button>
                <button
                  onClick={() => preview(v.id)}
                  disabled={previewing && selectedId !== v.id}
                  className={clsx(
                    'w-8 h-8 rounded-lg flex items-center justify-center transition-colors flex-shrink-0',
                    previewing && selectedId === v.id
                      ? 'bg-red/20 text-red border border-red/30'
                      : 'bg-bg3 text-dim hover:text-cyan hover:bg-cyan/10 border border-line',
                  )}
                  title={previewing ? 'Stop preview' : 'Preview voice'}
                >
                  {previewing && selectedId === v.id ? '⏹' : '▶'}
                </button>
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      </div>

      {/* Preview text selector */}
      <div>
        <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-2">Preview Text</p>
        <div className="grid grid-cols-1 gap-1.5">
          {PREVIEW_TEXTS.map(t => (
            <button
              key={t}
              onClick={() => setPreviewText(t)}
              className={clsx(
                'glass rounded-lg px-3 py-2 text-left font-mono text-[10px] transition-colors touch',
                previewText === t ? 'border-cyan/40 text-cyan' : 'text-dim hover:text-text',
              )}
            >
              {previewText === t && <span className="mr-1">▸</span>}{t}
            </button>
          ))}
        </div>
      </div>

      {/* Sliders */}
      <div className="space-y-4">
        <div>
          <div className="flex justify-between mb-1.5">
            <p className="font-mono text-[9px] text-dim uppercase tracking-wider">Stability</p>
            <p className="font-mono text-[9px] text-cyan">{stability.toFixed(2)}</p>
          </div>
          <input
            type="range" min="0" max="1" step="0.05"
            value={stability}
            onChange={e => setStability(parseFloat(e.target.value))}
            className="w-full accent-cyan touch"
          />
          <div className="flex justify-between mt-0.5">
            <p className="font-mono text-[8px] text-dim">Variable</p>
            <p className="font-mono text-[8px] text-dim">Stable</p>
          </div>
        </div>
        <div>
          <div className="flex justify-between mb-1.5">
            <p className="font-mono text-[9px] text-dim uppercase tracking-wider">Similarity Boost</p>
            <p className="font-mono text-[9px] text-cyan">{similarity.toFixed(2)}</p>
          </div>
          <input
            type="range" min="0" max="1" step="0.05"
            value={similarity}
            onChange={e => setSimilarity(parseFloat(e.target.value))}
            className="w-full accent-cyan touch"
          />
          <div className="flex justify-between mt-0.5">
            <p className="font-mono text-[8px] text-dim">Low</p>
            <p className="font-mono text-[8px] text-dim">High</p>
          </div>
        </div>
      </div>

      {/* Save button */}
      <button
        onClick={save}
        disabled={!selectedId}
        className={clsx(
          'w-full py-3.5 rounded-2xl font-mono text-sm font-bold transition-all touch',
          saved
            ? 'bg-green/20 border border-green/40 text-green'
            : 'bg-cyan/10 border border-cyan/30 text-cyan hover:bg-cyan/20 disabled:opacity-40 disabled:cursor-not-allowed',
        )}
      >
        {saved ? '✓ Saved!' : 'Save Voice Settings'}
      </button>

      {/* API key hint */}
      <div className="glass rounded-xl p-3 border-dim/20">
        <p className="font-mono text-[9px] text-dim leading-relaxed">
          API key is read from <span className="text-cyan">.env.local</span> on the server.<br/>
          Set <span className="text-cyan">ELEVENLABS_API_KEY</span> and restart Next.js.
        </p>
      </div>
    </div>
  )
}
