'use client'

import { useState, useRef, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import clsx from 'clsx'
import type { CommandEntry, LogEntry } from '@/lib/types'

interface Props {
  commands: CommandEntry[]
  logs:     LogEntry[]
}

export default function CommandLog({ commands, logs }: Props) {
  const [view, setView] = useState<'commands' | 'raw'>('commands')
  const bottomRef = useRef<HTMLDivElement>(null)

  // Auto-scroll to newest
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [commands.length, logs.length])

  const levelColor: Record<string, string> = {
    info:  'text-cyan',
    warn:  'text-yellow',
    error: 'text-red',
    debug: 'text-dim',
  }

  return (
    <div className="flex flex-col gap-3 h-full">

      {/* Toggle */}
      <div className="flex gap-1 bg-bg3 rounded-xl p-1">
        {(['commands', 'raw'] as const).map(v => (
          <button
            key={v}
            onClick={() => setView(v)}
            className={clsx(
              'flex-1 py-2 rounded-lg font-mono text-xs uppercase tracking-wider transition-colors touch',
              view === v ? 'bg-cyan/15 text-cyan border border-cyan/30' : 'text-dim',
            )}
          >
            {v === 'commands' ? `Commands (${commands.length})` : `Raw Logs (${logs.length})`}
          </button>
        ))}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto space-y-2 max-h-[60vh]">
        <AnimatePresence initial={false}>
          {view === 'commands' ? (
            commands.length === 0 ? (
              <p className="font-mono text-xs text-dim text-center py-8">
                No commands yet — start speaking!
              </p>
            ) : (
              commands.map(cmd => (
                <motion.div
                  key={cmd.id}
                  initial={{ opacity: 0, x: -10 }}
                  animate={{ opacity: 1, x: 0 }}
                  className={clsx(
                    'glass rounded-xl p-3 border-l-2',
                    cmd.success ? 'border-l-green' : 'border-l-red',
                  )}
                >
                  <div className="flex items-start justify-between gap-2 mb-1">
                    <span className={clsx('font-mono text-[9px] uppercase tracking-wider',
                      cmd.success ? 'text-green' : 'text-red')}>
                      {cmd.success ? '✓' : '✗'} {cmd.action}
                    </span>
                    <span className="font-mono text-[8px] text-dim flex-shrink-0">
                      {new Date(cmd.ts).toLocaleTimeString()}
                    </span>
                  </div>
                  <p className="font-mono text-xs text-text leading-relaxed">
                    {cmd.feedback}
                  </p>
                </motion.div>
              ))
            )
          ) : (
            logs.length === 0 ? (
              <p className="font-mono text-xs text-dim text-center py-8">
                No logs yet — connect to Python server
              </p>
            ) : (
              logs.map(entry => (
                <motion.div
                  key={entry.id}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  className="flex gap-2 items-baseline"
                >
                  <span className="font-mono text-[8px] text-dim flex-shrink-0">
                    {new Date(entry.ts).toLocaleTimeString()}
                  </span>
                  <span className={clsx(
                    'font-mono text-[8px] uppercase font-bold flex-shrink-0 w-9',
                    levelColor[entry.level] ?? 'text-dim',
                  )}>
                    {entry.level}
                  </span>
                  <span className="font-mono text-[10px] text-text leading-relaxed break-all">
                    {entry.message}
                  </span>
                </motion.div>
              ))
            )
          )}
        </AnimatePresence>
        <div ref={bottomRef} />
      </div>
    </div>
  )
}
