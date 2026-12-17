export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';
import { NextResponse } from 'next/server';
import { requireAdmin } from '@/lib/admin';

export async function GET(request: Request) {
  const gate = await requireAdmin(request);
  if ('error' in gate) return NextResponse.json({ error: gate.error }, { status: gate.status });
  const { data } = await gate.client
    .from('profiles')
    .select('id, username, display_name, email, role, banned, created_at, xp')
    .eq('id', gate.user.id)
    .single();
  return NextResponse.json({ profile: data });
}
