export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';
import { NextResponse } from 'next/server';
import { requireAdmin } from '@/lib/admin';

export async function GET(request: Request) {
  const gate = await requireAdmin(request);
  if ('error' in gate) return NextResponse.json({ error: gate.error }, { status: gate.status });

  const url = new URL(request.url);
  const q = url.searchParams.get('q')?.trim();

  let query = gate.client
    .from('messages')
    .select('id, body, kind, created_at, deleted_at, conversation_id, sender_id, profiles!messages_sender_id_fkey(display_name, username)')
    .order('created_at', { ascending: false })
    .limit(150);

  if (q) {
    query = query.ilike('body', `%${q}%`);
  }

  const { data, error } = await query;
  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  return NextResponse.json({ messages: data ?? [] });
}

export async function DELETE(request: Request) {
  const gate = await requireAdmin(request);
  if ('error' in gate) return NextResponse.json({ error: gate.error }, { status: gate.status });

  let body: { id?: string };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'Invalid JSON' }, { status: 400 });
  }
  if (!body.id) return NextResponse.json({ error: 'Missing id' }, { status: 400 });

  const { error } = await gate.client
    .from('messages')
    .update({ deleted_at: new Date().toISOString() })
    .eq('id', body.id);
  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  return NextResponse.json({ ok: true });
}
