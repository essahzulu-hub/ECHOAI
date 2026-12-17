'use client';

import { useEffect, useState } from 'react';
import { createClient } from '@supabase/supabase-js';

const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL ?? 'https://placeholder.supabase.co',
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? 'placeholder-anon-key',
);

type Msg = {
  id: string;
  body: string;
  kind: string;
  created_at: string;
  deleted_at: string | null;
  conversation_id: string;
  sender_id: string | null;
  profiles: { display_name: string | null; username: string | null } | null;
};

export default function MessagesPage() {
  const [messages, setMessages] = useState<Msg[]>([]);
  const [q, setQ] = useState('');
  const [loading, setLoading] = useState(true);

  const authedFetch = async (input: RequestInfo, init?: RequestInit) => {
    const { data } = await supabase.auth.getSession();
    return fetch(input, {
      ...init,
      headers: { ...(init?.headers ?? {}), Authorization: `Bearer ${data.session?.access_token ?? ''}` },
    });
  };

  const load = async () => {
    setLoading(true);
    const url = q ? `/api/messages?q=${encodeURIComponent(q)}` : '/api/messages';
    const res = await authedFetch(url);
    if (res.ok) {
      const data = await res.json();
      setMessages(data.messages ?? []);
    }
    setLoading(false);
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const remove = async (id: string) => {
    if (!confirm('Soft-delete this message?')) return;
    const res = await authedFetch('/api/messages', {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id }),
    });
    if (res.ok) setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, deleted_at: new Date().toISOString() } : m)));
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold text-echo-ink">Messages</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void load();
          }}
          className="flex gap-2"
        >
          <input
            className="px-3 py-2 rounded-lg border border-slate-200"
            placeholder="Search text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <button className="px-4 py-2 rounded-lg bg-echo-blue text-white text-sm font-medium">
            Search
          </button>
        </form>
      </div>
      {loading ? <p className="text-slate-500">Loading…</p> : null}
      <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-500">
            <tr>
              <th className="text-left px-4 py-3">Sender</th>
              <th className="text-left px-4 py-3">Message</th>
              <th className="text-left px-4 py-3">When</th>
              <th className="text-left px-4 py-3">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {messages.map((m) => (
              <tr key={m.id} className={m.deleted_at ? 'opacity-40' : ''}>
                <td className="px-4 py-3 text-echo-ink">
                  {m.profiles?.display_name || m.profiles?.username || (m.sender_id ? 'User' : 'Echo AI')}
                </td>
                <td className="px-4 py-3 text-slate-600 max-w-md truncate">
                  {m.deleted_at ? <em>deleted</em> : m.body || m.kind}
                </td>
                <td className="px-4 py-3 text-slate-400">
                  {new Date(m.created_at).toLocaleString()}
                </td>
                <td className="px-4 py-3">
                  {!m.deleted_at ? (
                    <button
                      onClick={() => void remove(m.id)}
                      className="text-xs px-2 py-1 rounded bg-red-100 text-red-700"
                    >
                      Delete
                    </button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
