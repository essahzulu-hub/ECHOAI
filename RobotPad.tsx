'use client'

import { useState, useCallback, useEffect } from 'react'
import { motion } from 'framer-motion'
import clsx from 'clsx'

interface Props {
  onMove:    (dir: string) => void
  connected: boolean
}

const DIRS = [
  { id: 'F', label: '▲', row: 1, col: 2, title: 'Forward'  },
  { id: 'L', label: '◀', row: 2, col: 1, title: 'Left'     },
  { id: 'S', label: '⏹', row: 2, col: 2, title: 'Stop'     },
  { id: 'R', label: '▶', row: 2, col: 3, title: 'Right'    },
  { id: 'B', label: '▼', row: 3, col: 2, title: 'Backward' },
]

export default function RobotPad({ onMove, connected }: Props) {
  const [active,    setActive]    = useState<string | null>(null)
  const [lastCmd,   setLastCmd]   = useState<string>('')
  const [holdTimer, setHoldTimer] = useState<ReturnType<typeof setInterval> | null>(null)

  const fire = useCallback((dir: string) => {
    if (!connected) return
    setActive(dir)
    setLastCmd(dir)
    onMove(dir)
  }, [connected, onMove])

  const startHold = useCallback((dir: string) => {
    fire(dir)
    const t = setInterval(() => onMove(dir), 300)
    setHoldTimer(t)
  }, [fire, onMove])

  const endHold = useCallback(() => {
    if (holdTimer) { clearInterval(holdTimer); setHoldTimer(null) }
    setActive(null)
    // Auto-stop after releasing a direction key
    if (connected) onMove('S')
  }, [holdTimer, connected, onMove])

  // Keyboard support
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      const map: Record<string, string> = {
        ArrowUp: 'F', ArrowDown: 'B', ArrowLeft: 'L', ArrowRight: 'R',
        ' ': 'S', 'w': 'F', 's': 'B', 'a': 'L', 'd': 'R',
      }
      const dir = map[e.key]
      if (dir) { e.preventDefault(); fire(dir) }
    }
    const up = (e: KeyboardEvent) => {
      const dirs = new Set(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','w','s','a','d'])
      if (dirs.has(e.key)) endHold()
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup',   up)
    return () => { window.removeEventListener('keydown', down); window.removeEventListener('keyup', up) }
  }, [fire, endHold])

  const dirColor: Record<string, string> = {
    F: 'border-green/50  bg-green/10  text-green',
    B: 'border-orange/50 bg-orange/10 text-orange',
    L: 'border-blue/50   bg-blue/10   text-blue',
    R: 'border-blue/50   bg-blue/10   text-blue',
    S: 'border-red/50    bg-red/10    text-red',
  }

  return (
    <div className="flex flex-col items-center gap-6 pt-4">

      {/* Connection warning */}
      {!connected && (
        <div className="w-full glass rounded-xl p-3 border-yellow/30 bg-yellow/5">
          <p className="font-mono text-xs text-yellow text-center">
            ⚠️ Not connected to Python server — robot commands won't work
          </p>
        </div>
      )}

      {/* D-Pad */}
      <div
        className="grid gap-3"
        style={{ gridTemplateColumns: 'repeat(3, 80px)', gridTemplateRows: 'repeat(3, 80px)' }}
      >
        {DIRS.map(({ id, label, row, col, title }) => (
          <motion.button
            key={id}
            style={{ gridRow: row, gridColumn: col }}
            whileTap={{ scale: .88 }}
            onPointerDown={() => id !== 'S' ? startHold(id) : fire(id)}
            onPointerUp={id !== 'S' ? endHold : undefined}
            onPointerLeave={id !== 'S' ? endHold : undefined}
            disabled={!connected}
            title={title}
            className={clsx(
              'w-full h-full rounded-2xl border-2 flex items-center justify-center',
              'font-mono text-2xl font-bold transition-all duration-150 touch select-none',
              active === id
                ? 'scale-95 brightness-125'
                : 'hover:brightness-110',
              connected ? dirColor[id] : 'border-line bg-bg3 text-dim opacity-50',
            )}
          >
            {label}
          </motion.button>
        ))}
      </div>

      {/* Last command */}
      <div className="glass rounded-xl px-6 py-3 w-full max-w-xs text-center">
        <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-1">Last Command</p>
        <p className="font-mono text-sm text-cyan">
          {lastCmd ? `${lastCmd} — ${
            lastCmd === 'F' ? 'Forward'  :
            lastCmd === 'B' ? 'Backward' :
            lastCmd === 'L' ? 'Left'     :
            lastCmd === 'R' ? 'Right'    : 'Stop'
          }` : '—'}
        </p>
      </div>

      {/* Keyboard shortcut hint */}
      <p className="font-mono text-[9px] text-dim text-center">
        Hold D-pad buttons for continuous movement<br/>
        Keyboard: WASD / Arrow keys · Space = Stop
      </p>

      {/* Preset manoeuvres */}
      <div className="w-full">
        <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-2">Manoeuvres</p>
        <div className="grid grid-cols-2 gap-2">
          {[
            { label: '↻ Spin Left',    cmds: ['L','L','L','S']    },
            { label: '↺ Spin Right',   cmds: ['R','R','R','S']    },
            { label: '⬛ Square Path', cmds: ['F','R','F','R','F','R','F','S'] },
            { label: '⏹ Emergency Stop', cmds: ['S']              },
          ].map(({ label, cmds }) => (
            <button
              key={label}
              onClick={() => {
                if (!connected) return
                cmds.forEach((c, i) => setTimeout(() => onMove(c), i * 400))
              }}
              disabled={!connected}
              className="glass rounded-xl py-3 px-3 font-mono text-xs text-text hover:border-cyan/40 hover:text-cyan transition-colors disabled:opacity-40 disabled:cursor-not-allowed touch"
            >
              {label}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
