'use client';

import { useEffect, useState } from 'react';
import { createClient } from '@supabase/supabase-js';

const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL ?? 'https://placeholder.supabase.co',
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? 'placeholder-anon-key',
);

type Usage = {
  id: string;
  user_id: string | null;
  provider: string | null;
  model: string | null;
  tokens_in: number;
  tokens_out: number;
  ok: boolean;
  created_at: string;
  profiles: { display_name: string | null; username: string | null } | null;
};

export default function AiPage() {
  const [rows, setRows] = useState<Usage[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      const { data } = await supabase.auth.getSession();
      const token = data.session?.access_token;
      const res = await fetch('/api/ai-usage', {
        headers: { Authorization: `Bearer ${token ?? ''}` },
      });
      if (res.ok) {
        const d = await res.json();
        setRows(d.usage ?? []);
      }
      setLoading(false);
    })();
  }, []);

  return (
    <div className="space-y-6">
      <h2 className="text-2xl font-bold text-echo-ink">AI usage</h2>
      {loading ? <p className="text-slate-500">Loading…</p> : null}
      <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-500">
            <tr>
              <th className="text-left px-4 py-3">User</th>
              <th className="text-left px-4 py-3">Provider</th>
              <th className="text-left px-4 py-3">Model</th>
              <th className="text-left px-4 py-3">Tokens in/out</th>
              <th className="text-left px-4 py-3">OK</th>
              <th className="text-left px-4 py-3">When</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="px-4 py-3 text-echo-ink">
                  {r.profiles?.display_name || r.profiles?.username || 'Unknown'}
                </td>
                <td className="px-4 py-3 text-slate-600">{r.provider}</td>
                <td className="px-4 py-3 text-slate-600">{r.model}</td>
                <td className="px-4 py-3 text-slate-500">
                  {r.tokens_in} / {r.tokens_out}
                </td>
                <td className="px-4 py-3">
                  <span
                    className={`text-xs px-2 py-0.5 rounded-full ${
                      r.ok ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'
                    }`}
                  >
                    {r.ok ? 'ok' : 'fail'}
                  </span>
                </td>
                <td className="px-4 py-3 text-slate-400">
                  {new Date(r.created_at).toLocaleString()}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
