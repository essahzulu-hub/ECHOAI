'use client';

import { useEffect, useState } from 'react';
import { createClient } from '@supabase/supabase-js';

const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL ?? 'https://placeholder.supabase.co',
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? 'placeholder-anon-key',
);

type Stats = {
  counts: { users: number; conversations: number; messages: number; ai: number };
  recentMessages: {
    id: string;
    body: string;
    kind: string;
    created_at: string;
    conversation_id: string;
  }[];
  recentUsers: {
    id: string;
    display_name: string | null;
    username: string | null;
    email?: string;
    role: string;
    banned: boolean;
    created_at: string;
  }[];
};

export default function OverviewPage() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      const { data } = await supabase.auth.getSession();
      const token = data.session?.access_token;
      if (!token) return;
      const res = await fetch('/api/stats', { headers: { Authorization: `Bearer ${token}` } });
      if (!res.ok) {
        setError('Could not load stats.');
        return;
      }
      setStats((await res.json()) as Stats);
    })();
  }, []);

  if (error) return <p className="text-red-600">{error}</p>;
  if (!stats) return <p className="text-slate-500">Loading…</p>;

  const cards = [
    { label: 'Users', value: stats.counts.users },
    { label: 'Conversations', value: stats.counts.conversations },
    { label: 'Messages', value: stats.counts.messages },
    { label: 'AI calls', value: stats.counts.ai },
  ];

  return (
    <div className="space-y-8">
      <h2 className="text-2xl font-bold text-echo-ink">Overview</h2>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {cards.map((c) => (
          <div key={c.label} className="bg-white rounded-2xl border border-slate-200 p-5">
            <p className="text-sm text-slate-500">{c.label}</p>
            <p className="text-3xl font-bold text-echo-ink mt-1">{c.value}</p>
          </div>
        ))}
      </div>

      <div className="grid md:grid-cols-2 gap-6">
        <div className="bg-white rounded-2xl border border-slate-200 p-5">
          <h3 className="font-semibold text-echo-ink mb-3">Recent users</h3>
          <ul className="divide-y divide-slate-100">
            {stats.recentUsers.map((u) => (
              <li key={u.id} className="py-2 flex items-center justify-between">
                <span className="text-sm font-medium text-echo-ink">
                  {u.display_name || u.username || u.email || 'User'}
                </span>
                <span
                  className={`text-xs px-2 py-0.5 rounded-full ${
                    u.banned
                      ? 'bg-red-100 text-red-700'
                      : u.role === 'admin'
                        ? 'bg-blue-100 text-blue-700'
                        : 'bg-slate-100 text-slate-600'
                  }`}
                >
                  {u.banned ? 'banned' : u.role}
                </span>
              </li>
            ))}
          </ul>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-5">
          <h3 className="font-semibold text-echo-ink mb-3">Recent messages</h3>
          <ul className="divide-y divide-slate-100">
            {stats.recentMessages.map((m) => (
              <li key={m.id} className="py-2">
                <p className="text-sm text-echo-ink truncate">{m.body || m.kind}</p>
                <p className="text-xs text-slate-400 mt-0.5">
                  {new Date(m.created_at).toLocaleString()}
                </p>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
