// =============================================================================
// EchoAI — Supabase Edge Function: ai-chat
//
// The mobile app inserts the user's message, then calls this function with
// { conversation_id }. The function loads recent history, asks the AI provider
// chain (Groq -> Gemini -> OpenAI), saves the assistant reply and returns it.
//
// Required secrets (set with: supabase secrets set KEY=value):
//   GROQ_API_KEY, GEMINI_API_KEY, OPENAI_API_KEY (any one or more)
// Supabase injects SUPABASE_URL, SUPABASE_ANON_KEY and SUPABASE_SERVICE_ROLE_KEY.
// =============================================================================

import { createClient } from 'npm:@supabase/supabase-js@2';

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'authorization, x-client-info, apikey, content-type',
  'Access-Control-Allow-Methods': 'POST, OPTIONS',
};

const SYSTEM_PROMPT =
  'You are Echo AI, a warm, concise and helpful companion inside the EchoAI chat app. ' +
  'Reply in the language the user writes in. Keep answers short unless the user asks for detail.';

type ChatTurn = { role: 'user' | 'assistant'; content: string };
type Provider = { name: string; model: string; call: (history: ChatTurn[]) => Promise<string> };

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...CORS, 'Content-Type': 'application/json' },
  });
}

async function callGroq(history: ChatTurn[]): Promise<string> {
  const key = Deno.env.get('GROQ_API_KEY');
  if (!key) throw new Error('GROQ_API_KEY is not set');
  const res = await fetch('https://api.groq.com/openai/v1/chat/completions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${key}` },
    body: JSON.stringify({
      model: Deno.env.get('GROQ_MODEL') || 'llama-3.3-70b-versatile',
      temperature: 0.7,
      max_tokens: 600,
      messages: [{ role: 'system', content: SYSTEM_PROMPT }, ...history],
    }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(`groq: ${data?.error?.message ?? res.status}`);
  const text = data?.choices?.[0]?.message?.content;
  if (!text) throw new Error('groq: empty reply');
  return String(text).trim();
}

async function callGemini(history: ChatTurn[]): Promise<string> {
  const key = Deno.env.get('GEMINI_API_KEY');
  if (!key) throw new Error('GEMINI_API_KEY is not set');
  const model = Deno.env.get('GEMINI_MODEL') || 'gemini-2.0-flash';
  const res = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${key}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        systemInstruction: { parts: [{ text: SYSTEM_PROMPT }] },
        contents: history.map((m) => ({
          role: m.role === 'assistant' ? 'model' : 'user',
          parts: [{ text: m.content }],
        })),
        generationConfig: { temperature: 0.7, maxOutputTokens: 600 },
      }),
    },
  );
  const data = await res.json();
  if (!res.ok) throw new Error(`gemini: ${data?.error?.message ?? res.status}`);
  const text = data?.candidates?.[0]?.content?.parts?.map((p: { text?: string }) => p.text ?? '').join('');
  if (!text) throw new Error('gemini: empty reply');
  return String(text).trim();
}

async function callOpenAI(history: ChatTurn[]): Promise<string> {
  const key = Deno.env.get('OPENAI_API_KEY');
  if (!key) throw new Error('OPENAI_API_KEY is not set');
  const res = await fetch('https://api.openai.com/v1/chat/completions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${key}` },
    body: JSON.stringify({
      model: Deno.env.get('OPENAI_MODEL') || 'gpt-4o-mini',
      temperature: 0.7,
      max_tokens: 600,
      messages: [{ role: 'system', content: SYSTEM_PROMPT }, ...history],
    }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(`openai: ${data?.error?.message ?? res.status}`);
  const text = data?.choices?.[0]?.message?.content;
  if (!text) throw new Error('openai: empty reply');
  return String(text).trim();
}

const PROVIDERS: Provider[] = [
  { name: 'groq', model: Deno.env.get('GROQ_MODEL') || 'llama-3.3-70b-versatile', call: callGroq },
  { name: 'gemini', model: Deno.env.get('GEMINI_MODEL') || 'gemini-2.0-flash', call: callGemini },
  { name: 'openai', model: Deno.env.get('OPENAI_MODEL') || 'gpt-4o-mini', call: callOpenAI },
];

Deno.serve(async (req) => {
  if (req.method === 'OPTIONS') return new Response('ok', { headers: CORS });
  if (req.method !== 'POST') return json({ error: 'Method not allowed' }, 405);

  const supabaseUrl = Deno.env.get('SUPABASE_URL')!;
  const serviceKey = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!;
  const authHeader = req.headers.get('Authorization') ?? '';
  const token = authHeader.replace(/^Bearer\s+/i, '');
  if (!token) return json({ error: 'Missing token' }, 401);

  const admin = createClient(supabaseUrl, serviceKey);

  const { data: userData, error: userError } = await admin.auth.getUser(token);
  if (userError || !userData?.user) return json({ error: 'Invalid token' }, 401);
  const user = userData.user;

  const { data: profile } = await admin
    .from('profiles')
    .select('banned, role')
    .eq('id', user.id)
    .single();
  if (profile?.banned) return json({ error: 'This account is banned' }, 403);

  let conversationId = '';
  try {
    const payload = await req.json();
    conversationId = String(payload?.conversation_id ?? '');
  } catch {
    return json({ error: 'Invalid JSON body' }, 400);
  }
  if (!conversationId) return json({ error: 'conversation_id is required' }, 400);

  const { data: membership } = await admin
    .from('conversation_members')
    .select('conversation_id')
    .eq('conversation_id', conversationId)
    .eq('user_id', user.id)
    .maybeSingle();
  if (!membership) return json({ error: 'Not a member of this conversation' }, 403);

  const { data: conversation } = await admin
    .from('conversations')
    .select('id, kind')
    .eq('id', conversationId)
    .single();
  if (!conversation || conversation.kind !== 'ai') {
    return json({ error: 'Not an AI conversation' }, 400);
  }

  // Load recent history (oldest first).
  const { data: rows } = await admin
    .from('messages')
    .select('sender_id, body, created_at')
    .eq('conversation_id', conversationId)
    .is('deleted_at', null)
    .order('created_at', { ascending: false })
    .limit(20);

  const history: ChatTurn[] = (rows ?? [])
    .reverse()
    .filter((m) => typeof m.body === 'string' && m.body.trim().length > 0)
    .map((m) => ({
      role: m.sender_id === user.id ? 'user' : m.sender_id === null ? 'assistant' : 'user',
      content: m.body as string,
    }));

  // The last message must be the user's.
  if (history.length === 0 || history[history.length - 1].role !== 'user') {
    return json({ error: 'Send a user message first' }, 400);
  }

  let reply = '';
  let usedProvider = '';
  let usedModel = '';
  let lastError = '';

  for (const provider of PROVIDERS) {
    try {
      reply = await provider.call(history);
      usedProvider = provider.name;
      usedModel = provider.model;
      break;
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error);
      console.error(`Provider ${provider.name} failed: ${lastError}`);
    }
  }

  if (!reply) {
    await admin.from('ai_usage').insert({ user_id: user.id, provider: 'none', model: '', ok: false });
    return json({ error: 'All AI providers failed', detail: lastError }, 502);
  }

  const { data: saved, error: saveError } = await admin
    .from('messages')
    .insert({ conversation_id: conversationId, sender_id: null, body: reply, kind: 'text' })
    .select('*')
    .single();

  await admin.from('ai_usage').insert({
    user_id: user.id,
    provider: usedProvider,
    model: usedModel,
    tokens_in: history.reduce((n, m) => n + Math.ceil(m.content.length / 4), 0),
    tokens_out: Math.ceil(reply.length / 4),
    ok: true,
  });

  if (saveError) return json({ error: 'Could not save reply' }, 500);

  return json({ message: saved, provider: usedProvider, model: usedModel });
});
