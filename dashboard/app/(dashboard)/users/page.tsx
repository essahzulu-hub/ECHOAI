'use client';

import { useEffect, useState } from 'react';
import { createClient } from '@supabase/supabase-js';

const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL ?? 'https://placeholder.supabase.co',
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? 'placeholder-anon-key',
);

type User = {
  id: string;
  username: string | null;
  display_name: string | null;
  email: string | null;
  role: string;
  banned: boolean;
  xp: number;
  created_at: string;
};

export default function UsersPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const authedFetch = async (input: RequestInfo, init?: RequestInit) => {
    const { data } = await supabase.auth.getSession();
    return fetch(input, {
      ...init,
      headers: { ...(init?.headers ?? {}), Authorization: `Bearer ${data.session?.access_token ?? ''}` },
    });
  };

  const load = async () => {
    setLoading(true);
    const res = await authedFetch('/api/users');
    if (!res.ok) {
      setError('Could not load users.');
      setLoading(false);
      return;
    }
    const data = await res.json();
    setUsers(data.users ?? []);
    setLoading(false);
  };

  useEffect(() => {
    void load();
  }, []);

  const act = async (id: string, action: string) => {
    const res = await authedFetch('/api/users', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id, action }),
    });
    if (!res.ok) {
      alert('Action failed');
      return;
    }
    await load();
  };

  return (
    <div className="space-y-6">
      <h2 className="text-2xl font-bold text-echo-ink">Users</h2>
      {error ? <p className="text-red-600">{error}</p> : null}
      {loading ? <p className="text-slate-500">Loading…</p> : null}
      <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-500">
            <tr>
              <th className="text-left px-4 py-3">Name</th>
              <th className="text-left px-4 py-3">Email</th>
              <th className="text-left px-4 py-3">Role</th>
              <th className="text-left px-4 py-3">XP</th>
              <th className="text-left px-4 py-3">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {users.map((u) => (
              <tr key={u.id}>
                <td className="px-4 py-3 text-echo-ink font-medium">
                  {u.display_name || u.username || 'User'}
                </td>
                <td className="px-4 py-3 text-slate-500">{u.email ?? '—'}</td>
                <td className="px-4 py-3">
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
                </td>
                <td className="px-4 py-3 text-slate-500">{u.xp}</td>
                <td className="px-4 py-3">
                  <div className="flex gap-2">
                    {u.banned ? (
                      <button
                        onClick={() => void act(u.id, 'unban')}
                        className="text-xs px-2 py-1 rounded bg-green-100 text-green-700"
                      >
                        Unban
                      </button>
                    ) : (
                      <button
                        onClick={() => void act(u.id, 'ban')}
                        className="text-xs px-2 py-1 rounded bg-red-100 text-red-700"
                      >
                        Ban
                      </button>
                    )}
                    {u.role === 'admin' ? (
                      <button
                        onClick={() => void act(u.id, 'remove_admin')}
                        className="text-xs px-2 py-1 rounded bg-slate-100 text-slate-700"
                      >
                        Remove admin
                      </button>
                    ) : (
                      <button
                        onClick={() => void act(u.id, 'make_admin')}
                        className="text-xs px-2 py-1 rounded bg-blue-100 text-blue-700"
                      >
                        Make admin
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
