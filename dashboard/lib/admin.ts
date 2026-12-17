import { NextResponse } from 'next/server';
import { supabaseAdmin, supabaseAnon } from './supabase-server';

export async function requireAdmin(request: Request) {
  const auth = request.headers.get('authorization') ?? '';
  const token = auth.replace(/^Bearer\s+/i, '').trim();
  if (!token) {
    return { error: 'Missing token', status: 401 } as const;
  }

  const { data, error } = await supabaseAnon().auth.getUser(token);
  if (error || !data.user) {
    return { error: 'Invalid token', status: 401 } as const;
  }

  const { data: profile, error: profileError } = await supabaseAdmin()
    .from('profiles')
    .select('role, banned')
    .eq('id', data.user.id)
    .maybeSingle();

  if (profileError || !profile || profile.role !== 'admin') {
    return { error: 'Admin only', status: 403 } as const;
  }
  if (profile.banned) {
    return { error: 'Account is banned', status: 403 } as const;
  }

  return { user: data.user, client: supabaseAdmin() } as const;
}

export function jsonError(error: string, status: number) {
  return NextResponse.json({ error }, { status });
}
