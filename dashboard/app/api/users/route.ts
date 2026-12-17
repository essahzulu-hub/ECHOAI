export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';
import { NextResponse } from 'next/server';
import { requireAdmin } from '@/lib/admin';

export async function GET(request: Request) {
  const gate = await requireAdmin(request);
  if ('error' in gate) return NextResponse.json({ error: gate.error }, { status: gate.status });

  const { data, error } = await gate.client
    .from('profiles')
    .select('id, username, display_name, email, role, banned, xp, created_at')
    .order('created_at', { ascending: false })
    .limit(300);

  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  return NextResponse.json({ users: data ?? [] });
}

export async function PATCH(request: Request) {
  const gate = await requireAdmin(request);
  if ('error' in gate) return NextResponse.json({ error: gate.error }, { status: gate.status });

  let body: { id?: string; action?: string };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'Invalid JSON' }, { status: 400 });
  }

  const { id, action } = body;
  if (!id || !action) return NextResponse.json({ error: 'Missing id or action' }, { status: 400 });

  const update: Record<string, unknown> = {};
  if (action === 'ban') update.banned = true;
  else if (action === 'unban') update.banned = false;
  else if (action === 'make_admin') update.role = 'admin';
  else if (action === 'remove_admin') update.role = 'user';
  else return NextResponse.json({ error: 'Unknown action' }, { status: 400 });

  const { error } = await gate.client.from('profiles').update(update).eq('id', id);
  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  return NextResponse.json({ ok: true });
}
