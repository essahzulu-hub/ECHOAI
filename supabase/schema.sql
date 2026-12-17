-- =============================================================================
-- EchoAI — Supabase schema
-- Run this once in the Supabase SQL editor (or: supabase db push).
-- It is safe to run again: tables, policies and functions are recreated.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- Tables
-- ---------------------------------------------------------------------------
create table if not exists public.profiles (
  id           uuid primary key references auth.users(id) on delete cascade,
  email        text,
  username     text unique,
  display_name text,
  avatar_url   text,
  role         text not null default 'user' check (role in ('user', 'admin')),
  banned       boolean not null default false,
  xp           integer not null default 0,
  created_at   timestamptz not null default now()
);

create table if not exists public.conversations (
  id         uuid primary key default gen_random_uuid(),
  title      text not null default '',
  kind       text not null default 'dm' check (kind in ('dm', 'group', 'ai')),
  category   text not null default 'general',
  created_by uuid references public.profiles(id) on delete set null,
  created_at timestamptz not null default now()
);

create table if not exists public.conversation_members (
  conversation_id uuid not null references public.conversations(id) on delete cascade,
  user_id         uuid not null references public.profiles(id) on delete cascade,
  joined_at       timestamptz not null default now(),
  last_read_at    timestamptz not null default now(),
  is_favorite     boolean not null default false,
  primary key (conversation_id, user_id)
);

create table if not exists public.messages (
  id              uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.conversations(id) on delete cascade,
  sender_id       uuid references public.profiles(id) on delete set null,
  body            text not null default '',
  kind            text not null default 'text' check (kind in ('text', 'image', 'audio', 'file')),
  attachment_url  text,
  reply_to        uuid references public.messages(id) on delete set null,
  created_at      timestamptz not null default now(),
  deleted_at      timestamptz
);

create index if not exists messages_conversation_created_idx
  on public.messages (conversation_id, created_at desc);

create index if not exists conversation_members_user_idx
  on public.conversation_members (user_id);

create table if not exists public.ai_usage (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid references public.profiles(id) on delete set null,
  provider   text,
  model      text,
  tokens_in  integer not null default 0,
  tokens_out integer not null default 0,
  ok         boolean not null default true,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- New user -> profile row
-- ---------------------------------------------------------------------------
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  base  text;
  uname text;
begin
  base  := coalesce(nullif(new.raw_user_meta_data ->> 'username', ''), split_part(new.email, '@', 1));
  uname := base;
  if exists (select 1 from public.profiles where username = uname) then
    uname := base || '_' || substr(md5(random()::text), 1, 4);
  end if;

  insert into public.profiles (id, email, username, display_name)
  values (
    new.id,
    new.email,
    uname,
    coalesce(nullif(new.raw_user_meta_data ->> 'display_name', ''), base)
  )
  on conflict (id) do nothing;

  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- ---------------------------------------------------------------------------
-- Helper functions (security definer so RLS policies can use them)
-- ---------------------------------------------------------------------------
create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from public.profiles where id = auth.uid() and role = 'admin'
  );
$$;

create or replace function public.is_conversation_member(p_conversation_id uuid)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from public.conversation_members
    where conversation_id = p_conversation_id and user_id = auth.uid()
  );
$$;

-- Create a DM, group, or find an existing DM. Returns the conversation id.
create or replace function public.create_conversation(
  p_title      text   default '',
  p_kind       text   default 'dm',
  p_member_ids uuid[] default '{}',
  p_category   text   default 'general'
)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  v_uid     uuid := auth.uid();
  v_id      uuid;
  v_kind    text;
  v_members uuid[];
  v_title   text := coalesce(nullif(trim(p_title), ''), 'New chat');
begin
  if v_uid is null then
    raise exception 'not authenticated';
  end if;

  v_kind := case when p_kind in ('dm', 'group') then p_kind else 'dm' end;
  select array_agg(distinct m)
    into v_members
    from unnest(coalesce(p_member_ids, '{}') || array[v_uid]) as m
   where m is not null;

  -- One DM per pair of users.
  if v_kind = 'dm' and array_length(v_members, 1) = 2 then
    select c.id
      into v_id
      from public.conversations c
      join public.conversation_members m1
        on m1.conversation_id = c.id and m1.user_id = v_members[1]
      join public.conversation_members m2
        on m2.conversation_id = c.id and m2.user_id = v_members[2]
     where c.kind = 'dm'
     limit 1;
    if v_id is not null then
      return v_id;
    end if;
  end if;

  if array_length(v_members, 1) >= 2 then
    insert into public.conversations (title, kind, category, created_by)
    values (v_title, v_kind, coalesce(nullif(p_category, ''), 'general'), v_uid)
    returning id into v_id;

    insert into public.conversation_members (conversation_id, user_id)
    select v_id, m from unnest(v_members) as m;

    return v_id;
  end if;

  raise exception 'a conversation needs at least one other member';
end;
$$;

-- Get (or create) the caller's Echo AI conversation.
create or replace function public.start_ai_chat()
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  v_uid uuid := auth.uid();
  v_id  uuid;
begin
  if v_uid is null then
    raise exception 'not authenticated';
  end if;

  select c.id
    into v_id
    from public.conversations c
    join public.conversation_members m
      on m.conversation_id = c.id and m.user_id = v_uid
   where c.kind = 'ai'
   order by c.created_at asc
   limit 1;

  if v_id is not null then
    return v_id;
  end if;

  insert into public.conversations (title, kind, category, created_by)
  values ('Echo AI', 'ai', 'ai', v_uid)
  returning id into v_id;

  insert into public.conversation_members (conversation_id, user_id)
  values (v_id, v_uid);

  insert into public.messages (conversation_id, sender_id, body)
  values (v_id, null, 'Hi! I am Echo AI. Ask me anything.');

  return v_id;
end;
$$;

grant execute on function public.create_conversation(text, text, uuid[], text) to authenticated;
grant execute on function public.start_ai_chat() to authenticated;
grant execute on function public.is_admin() to authenticated;
grant execute on function public.is_conversation_member(uuid) to authenticated;

-- ---------------------------------------------------------------------------
-- Row level security
-- ---------------------------------------------------------------------------
alter table public.profiles            enable row level security;
alter table public.conversations       enable row level security;
alter table public.conversation_members enable row level security;
alter table public.messages            enable row level security;
alter table public.ai_usage            enable row level security;

-- profiles
drop policy if exists "profiles are readable by authenticated users" on public.profiles;
create policy "profiles are readable by authenticated users"
  on public.profiles for select to authenticated using (true);

drop policy if exists "users update own profile" on public.profiles;
create policy "users update own profile"
  on public.profiles for update to authenticated
  using (auth.uid() = id) with check (auth.uid() = id);

-- Clients may not change role, banned or xp (service role still can).
revoke update on public.profiles from authenticated;
grant update (display_name, username, avatar_url) on public.profiles to authenticated;

-- clients may not read other users' email addresses
revoke select on public.profiles from authenticated;
grant select (id, username, display_name, avatar_url, xp, created_at) on public.profiles to authenticated;
grant select (id, email) on public.profiles to service_role;

-- conversations
drop policy if exists "members read conversations" on public.conversations;
create policy "members read conversations"
  on public.conversations for select to authenticated
  using (public.is_conversation_member(id));

-- conversation_members
drop policy if exists "members read memberships" on public.conversation_members;
create policy "members read memberships"
  on public.conversation_members for select to authenticated
  using (public.is_conversation_member(conversation_id));

drop policy if exists "members update own membership" on public.conversation_members;
create policy "members update own membership"
  on public.conversation_members for update to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());

-- messages
drop policy if exists "members read messages" on public.messages;
create policy "members read messages"
  on public.messages for select to authenticated
  using (public.is_conversation_member(conversation_id));

drop policy if exists "members send messages" on public.messages;
create policy "members send messages"
  on public.messages for insert to authenticated
  with check (sender_id = auth.uid() and public.is_conversation_member(conversation_id));

drop policy if exists "senders edit own messages" on public.messages;
create policy "senders edit own messages"
  on public.messages for update to authenticated
  using (sender_id = auth.uid()) with check (sender_id = auth.uid());

-- ai_usage
drop policy if exists "read own ai usage" on public.ai_usage;
create policy "read own ai usage"
  on public.ai_usage for select to authenticated
  using (user_id = auth.uid() or public.is_admin());

-- ---------------------------------------------------------------------------
-- Realtime: broadcast new messages to subscribed clients
-- ---------------------------------------------------------------------------
do $$
begin
  if not exists (
    select 1 from pg_publication_tables
     where pubname = 'supabase_realtime'
       and schemaname = 'public'
       and tablename = 'messages'
  ) then
    alter publication supabase_realtime add table public.messages;
  end if;
end;
$$;

-- ---------------------------------------------------------------------------
-- Storage bucket for chat attachments (images, audio, files)
-- ---------------------------------------------------------------------------
insert into storage.buckets (id, name, public)
values ('chat-media', 'chat-media', true)
on conflict (id) do nothing;

drop policy if exists "chat media is publicly readable" on storage.objects;
create policy "chat media is publicly readable"
  on storage.objects for select to public
  using (bucket_id = 'chat-media');

drop policy if exists "authenticated users upload chat media" on storage.objects;
create policy "authenticated users upload chat media"
  on storage.objects for insert to authenticated
  with check (bucket_id = 'chat-media');
