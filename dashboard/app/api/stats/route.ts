export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';
import { NextResponse } from 'next/server';
import { requireAdmin } from '@/lib/admin';

export async function GET(request: Request) {
  const gate = await requireAdmin(request);
  if ('error' in gate) return NextResponse.json({ error: gate.error }, { status: gate.status });
  const sb = gate.client;

  const [users, conversations, messages, ai] = await Promise.all([
    sb.from('profiles').select('id', { count: 'exact', head: true }),
    sb.from('conversations').select('id', { count: 'exact', head: true }),
    sb.from('messages').select('id', { count: 'exact', head: true }),
    sb.from('ai_usage').select('id', { count: 'exact', head: true }),
  ]);

  const { data: recentMessages } = await sb
    .from('messages')
    .select('id, body, kind, created_at, conversation_id')
    .is('deleted_at', null)
    .order('created_at', { ascending: false })
    .limit(15);

  const { data: recentUsers } = await sb
    .from('profiles')
    .select('id, username, display_name, email, role, banned, created_at')
    .order('created_at', { ascending: false })
    .limit(12);

  return NextResponse.json({
    counts: {
      users: users.count ?? 0,
      conversations: conversations.count ?? 0,
      messages: messages.count ?? 0,
      ai: ai.count ?? 0,
    },
    recentMessages: recentMessages ?? [],
    recentUsers: recentUsers ?? [],
  });
}
