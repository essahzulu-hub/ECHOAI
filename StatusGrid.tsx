// ── StatusGrid ─────────────────────────────────────────────────────────────
'use client'

import clsx from 'clsx'
import type { SystemStatus } from '@/lib/types'

export function StatusGrid({ status }: { status: SystemStatus }) {
  const cards = [
    {
      label: 'Battery',
      value: status.battery < 0 ? '—' : `${status.battery}%`,
      icon:  status.charging ? '⚡' : status.battery < 20 ? '🪫' : '🔋',
      color: status.battery < 20 ? 'text-red' : status.charging ? 'text-yellow' : 'text-green',
      sub:   status.charging ? 'Charging' : status.battery < 0 ? 'No data' : 'Discharging',
    },
    {
      label: 'WiFi',
      value: status.wifi ? (status.wifi_ssid || 'On') : 'Off',
      icon:  '📶',
      color: status.wifi ? 'text-cyan' : 'text-dim',
      sub:   status.wifi ? 'Connected' : 'Disabled',
    },
    {
      label: 'CPU',
      value: `${status.cpu?.toFixed(0) ?? 0}%`,
      icon:  '⚡',
      color: (status.cpu ?? 0) > 80 ? 'text-red' : (status.cpu ?? 0) > 50 ? 'text-yellow' : 'text-green',
      sub:   `RAM ${status.ram_pct?.toFixed(0) ?? 0}%`,
    },
    {
      label: 'Bridge',
      value: status.connected ? 'Live' : 'Off',
      icon:  status.connected ? '🟢' : '🔴',
      color: status.connected ? 'text-green' : 'text-red',
      sub:   status.connected ? 'WS ready' : 'Connect Python',
    },
  ]

  return (
    <div className="grid grid-cols-4 gap-2 mb-1">
      {cards.map(c => (
        <div
          key={c.label}
          className="bg-bg2 border border-line rounded-xl p-2.5 text-center"
        >
          <p className="text-base leading-none mb-1">{c.icon}</p>
          <p className={clsx('font-mono text-[11px] font-bold leading-none', c.color)}>
            {c.value}
          </p>
          <p className="font-mono text-[8px] text-dim mt-0.5 leading-none truncate">{c.sub}</p>
        </div>
      ))}
    </div>
  )
}

export default StatusGrid
