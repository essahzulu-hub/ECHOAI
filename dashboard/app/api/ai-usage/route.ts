export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';
import { NextResponse } from 'next/server';
import { requireAdmin } from '@/lib/admin';

export async function GET(request: Request) {
  const gate = await requireAdmin(request);
  if ('error' in gate) return NextResponse.json({ error: gate.error }, { status: gate.status });

  const { data, error } = await gate.client
    .from('ai_usage')
    .select('id, user_id, provider, model, tokens_in, tokens_out, ok, created_at, profiles!ai_usage_user_id_fkey(display_name, username)')
    .order('created_at', { ascending: false })
    .limit(200);

  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  return NextResponse.json({ usage: data ?? [] });
}
