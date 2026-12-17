import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  FlatList,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { supabase } from '../supabase';
import { useAuth } from '../context/AuthContext';
import { Avatar } from '../components/Avatar';
import { BottomNav, type Tab } from '../components/BottomNav';
import { firstName, isOnline, nameOf, previewText, shortTime } from '../lib/format';
import { colors } from '../theme';
import type { ChatItem, ConversationKind, Message, Profile } from '../types';

type MembershipRow = {
  conversation_id: string;
  is_favorite: boolean;
  last_read_at: string;
  conversations: {
    id: string;
    title: string;
    kind: ConversationKind;
    category: string;
    conversation_members: { user_id: string; profiles: Profile | null }[];
  } | null;
};

type FilterKey = 'all' | 'favorites' | 'work' | 'groups';

const FILTERS: { key: FilterKey; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'favorites', label: 'Favorites' },
  { key: 'work', label: 'Work' },
  { key: 'groups', label: 'Groups' },
];

type Props = {
  onOpenChat: (id: string) => void;
  onOpenNew: () => void;
  onTab: (tab: Tab) => void;
};

export function ChatsScreen({ onOpenChat, onOpenNew, onTab }: Props) {
  const { session, profile, signOut } = useAuth();
  const userId = session?.user.id ?? '';
  const [chats, setChats] = useState<ChatItem[]>([]);
  const [stories, setStories] = useState<Profile[]>([]);
  const [filter, setFilter] = useState<FilterKey>('all');
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    if (!userId) return;

    const { data: rows, error } = await supabase
      .from('conversation_members')
      .select(
        'conversation_id, is_favorite, last_read_at, conversations(id, title, kind, category, conversation_members(user_id, profiles(id, username, display_name, avatar_url)))',
      )
      .eq('user_id', userId);

    if (error) {
      setLoading(false);
      return;
    }

    const memberships = ((rows ?? []) as unknown as MembershipRow[]).filter(
      (row) => row.conversations !== null,
    );
    const ids = memberships.map((row) => row.conversation_id);

    const lastByConv = new Map<string, Message>();
    const unreadByConv = new Map<string, number>();

    if (ids.length > 0) {
      const { data: messages } = await supabase
        .from('messages')
        .select('*')
        .in('conversation_id', ids)
        .is('deleted_at', null)
        .order('created_at', { ascending: false })
        .limit(500);

      for (const msg of (messages ?? []) as Message[]) {
        if (!lastByConv.has(msg.conversation_id)) lastByConv.set(msg.conversation_id, msg);

        const row = memberships.find((m) => m.conversation_id === msg.conversation_id);
        if (
          row &&
          msg.sender_id !== userId &&
          new Date(msg.created_at).getTime() > new Date(row.last_read_at).getTime()
        ) {
          unreadByConv.set(msg.conversation_id, (unreadByConv.get(msg.conversation_id) ?? 0) + 1);
        }
      }
    }

    const items: ChatItem[] = memberships.map((row) => {
      const conv = row.conversations!;
      const members = conv.conversation_members.map((m) => ({
        user_id: m.user_id,
        profile: m.profiles,
      }));
      const other = members.find((m) => m.user_id !== userId);
      const title =
        conv.kind === 'ai'
          ? 'Echo AI'
          : conv.kind === 'dm'
            ? nameOf(other?.profile)
            : conv.title || 'Group chat';

      return {
        id: conv.id,
        title,
        kind: conv.kind,
        category: conv.category,
        is_favorite: row.is_favorite,
        members,
        lastMessage: lastByConv.get(conv.id) ?? null,
        unread: unreadByConv.get(conv.id) ?? 0,
      };
    });

    items.sort((a, b) => {
      const ta = a.lastMessage ? new Date(a.lastMessage.created_at).getTime() : 0;
      const tb = b.lastMessage ? new Date(b.lastMessage.created_at).getTime() : 0;
      return tb - ta;
    });

    setChats(items);
    setLoading(false);
  }, [userId]);

  const loadStories = useCallback(async () => {
    if (!userId) return;
    const { data } = await supabase
      .from('profiles')
      .select('id, username, display_name, avatar_url, xp')
      .neq('id', userId)
      .order('created_at', { ascending: false })
      .limit(8);
    setStories((data as Profile[] | null) ?? []);
  }, [userId]);

  useEffect(() => {
    void load();
    void loadStories();
  }, [load, loadStories]);

  useEffect(() => {
    if (!userId) return;
    const channel = supabase
      .channel(`chat-list-${userId}`)
      .on('postgres_changes', { event: '*', schema: 'public', table: 'messages' }, () => {
        void load();
      })
      .subscribe();

    return () => {
      void supabase.removeChannel(channel);
    };
  }, [userId, load]);

  const onRefresh = async () => {
    setRefreshing(true);
    await Promise.all([load(), loadStories()]);
    setRefreshing(false);
  };

  const visibleChats = useMemo(() => {
    const q = query.trim().toLowerCase();
    return chats.filter((chat) => {
      if (filter === 'favorites' && !chat.is_favorite) return false;
      if (filter === 'work' && chat.category !== 'work') return false;
      if (filter === 'groups' && chat.kind !== 'group') return false;
      if (q) {
        const inTitle = chat.title.toLowerCase().includes(q);
        const inMessage = (chat.lastMessage?.body ?? '').toLowerCase().includes(q);
        if (!inTitle && !inMessage) return false;
      }
      return true;
    });
  }, [chats, filter, query]);

  const toggleFavorite = async (chat: ChatItem) => {
    const next = !chat.is_favorite;
    setChats((prev) => prev.map((c) => (c.id === chat.id ? { ...c, is_favorite: next } : c)));
    await supabase
      .from('conversation_members')
      .update({ is_favorite: next })
      .eq('conversation_id', chat.id)
      .eq('user_id', userId);
  };

  const openMenu = () => {
    Alert.alert(nameOf(profile), profile?.username ? `@${profile.username}` : '', [
      { text: 'Sign out', style: 'destructive', onPress: () => void signOut() },
      { text: 'Cancel', style: 'cancel' },
    ]);
  };

  const renderChat = ({ item }: { item: ChatItem }) => {
    const other =
      item.kind === 'dm' ? item.members.find((m) => m.user_id !== userId) : undefined;
    const online = item.kind === 'dm' ? isOnline(other?.user_id) : false;
    const last = item.lastMessage;
    const mine = last?.sender_id === userId;
    const senderName =
      last && !mine && item.kind !== 'ai'
        ? item.kind === 'group'
          ? `${firstName(nameOf(item.members.find((m) => m.user_id === last.sender_id)?.profile))}: `
          : ''
        : '';
    const preview = last
      ? `${mine ? 'You: ' : senderName}${previewText(last.body, last.kind)}`
      : 'Say hi 👋';

    return (
      <Pressable
        style={styles.row}
        onPress={() => onOpenChat(item.id)}
        onLongPress={() => void toggleFavorite(item)}
        delayLongPress={350}
      >
        <Avatar
          name={item.title}
          uri={item.kind === 'dm' ? other?.profile?.avatar_url : null}
          size={50}
          online={online}
        />
        <View style={styles.rowBody}>
          <Text style={styles.rowName} numberOfLines={1}>
            {item.title}
          </Text>
          <Text style={styles.rowPreview} numberOfLines={1}>
            {item.kind === 'ai' ? '✦ ' : ''}
            {preview}
          </Text>
        </View>
        <View style={styles.rowRight}>
          <Text style={styles.rowTime}>{last ? shortTime(last.created_at) : ''}</Text>
          {item.unread > 0 ? (
            <View style={styles.unread}>
              <Text style={styles.unreadText}>{item.unread > 99 ? '99+' : item.unread}</Text>
            </View>
          ) : mine ? (
            <Ionicons name="checkmark-done" size={16} color={colors.blue} />
          ) : null}
        </View>
      </Pressable>
    );
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <Text style={styles.headerTitle}>Chats</Text>
        <View style={styles.headerIcons}>
          <Pressable
            hitSlop={8}
            onPress={() => {
              setSearching((s) => !s);
              if (searching) setQuery('');
            }}
          >
            <Ionicons name={searching ? 'close' : 'search-outline'} size={23} color={colors.text} />
          </Pressable>
          <Pressable hitSlop={8} onPress={onOpenNew}>
            <Ionicons name="scan-outline" size={22} color={colors.text} />
          </Pressable>
          <Pressable hitSlop={8} onPress={openMenu}>
            <Ionicons name="ellipsis-horizontal" size={23} color={colors.text} />
          </Pressable>
        </View>
      </View>

      {searching ? (
        <View style={styles.searchWrap}>
          <Ionicons name="search-outline" size={18} color={colors.muted} />
          <TextInput
            style={styles.searchInput}
            placeholder="Search chats"
            placeholderTextColor={colors.muted}
            value={query}
            onChangeText={setQuery}
            autoFocus
          />
        </View>
      ) : null}

      <FlatList
        data={visibleChats}
        keyExtractor={(item) => item.id}
        renderItem={renderChat}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
        ListHeaderComponent={
          <>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.stories}
            >
              <Pressable style={styles.storyItem} onPress={onOpenNew}>
                <View style={styles.storyNew}>
                  <Ionicons name="add" size={26} color={colors.muted} />
                </View>
                <Text style={styles.storyName}>New</Text>
              </Pressable>

              {stories.map((person, index) => (
                <Pressable
                  key={person.id}
                  style={styles.storyItem}
                  onPress={() => void loadStories()}
                >
                  <Avatar
                    name={nameOf(person)}
                    uri={person.avatar_url}
                    size={62}
                    badge={(person.xp ?? 0) % 9 + index % 3 + 1}
                  />
                  <Text style={styles.storyName} numberOfLines={1}>
                    {firstName(nameOf(person))}
                  </Text>
                </Pressable>
              ))}
            </ScrollView>

            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.filters}
            >
              {FILTERS.map((f) => {
                const active = filter === f.key;
                return (
                  <Pressable
                    key={f.key}
                    style={[styles.filterChip, active ? styles.filterChipActive : null]}
                    onPress={() => setFilter(f.key)}
                  >
                    <Text style={[styles.filterText, active ? styles.filterTextActive : null]}>
                      {f.label}
                    </Text>
                  </Pressable>
                );
              })}
            </ScrollView>
          </>
        }
        ListEmptyComponent={
          loading ? <View /> : (
            <View style={styles.empty}>
              <Ionicons name="chatbubbles-outline" size={44} color={colors.muted} />
              <Text style={styles.emptyTitle}>
                {filter === 'all' && !query ? 'No chats yet' : 'No chats match'}
              </Text>
              <Text style={styles.emptyText}>Start a chat with a friend or with Echo AI.</Text>
              <Pressable style={styles.emptyBtn} onPress={onOpenNew}>
                <Text style={styles.emptyBtnText}>Start a chat</Text>
              </Pressable>
            </View>
          )
        }
        contentContainerStyle={styles.listContent}
      />

      <BottomNav active="chats" onTab={onTab} onPlus={onOpenNew} />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 20,
    paddingTop: 8,
    paddingBottom: 10,
  },
  headerTitle: { fontSize: 30, fontWeight: '800', color: colors.text },
  headerIcons: { flexDirection: 'row', alignItems: 'center', gap: 18 },
  searchWrap: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    backgroundColor: colors.card,
    marginHorizontal: 20,
    marginBottom: 6,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.border,
  },
  searchInput: { flex: 1, fontSize: 15, color: colors.text, padding: 0 },
  stories: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 14, gap: 14 },
  storyItem: { alignItems: 'center', width: 66 },
  storyNew: {
    width: 62,
    height: 62,
    borderRadius: 31,
    borderWidth: 1.5,
    borderStyle: 'dashed',
    borderColor: colors.muted,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.card,
  },
  storyName: { fontSize: 11, color: colors.muted, marginTop: 5 },
  filters: { paddingHorizontal: 20, gap: 8, paddingBottom: 10 },
  filterChip: {
    paddingHorizontal: 16,
    paddingVertical: 8,
    borderRadius: 999,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
  },
  filterChipActive: { backgroundColor: colors.blue, borderColor: colors.blue },
  filterText: { fontSize: 13, fontWeight: '600', color: colors.textSoft },
  filterTextActive: { color: '#FFFFFF' },
  listContent: { paddingBottom: 16, flexGrow: 1 },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 20,
    paddingVertical: 11,
    gap: 12,
  },
  rowBody: { flex: 1 },
  rowName: { fontSize: 15, fontWeight: '700', color: colors.text },
  rowPreview: { fontSize: 13, color: colors.muted, marginTop: 3 },
  rowRight: { alignItems: 'flex-end', gap: 6, minWidth: 44 },
  rowTime: { fontSize: 11, color: colors.muted },
  unread: {
    minWidth: 20,
    height: 20,
    borderRadius: 10,
    backgroundColor: colors.blue,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 6,
  },
  unreadText: { color: '#FFFFFF', fontSize: 11, fontWeight: '700' },
  empty: { alignItems: 'center', paddingTop: 60, paddingHorizontal: 32 },
  emptyTitle: { fontSize: 17, fontWeight: '700', color: colors.text, marginTop: 12 },
  emptyText: { fontSize: 14, color: colors.muted, marginTop: 6, textAlign: 'center' },
  emptyBtn: {
    marginTop: 16,
    backgroundColor: colors.blue,
    paddingHorizontal: 22,
    paddingVertical: 12,
    borderRadius: 14,
  },
  emptyBtnText: { color: '#FFFFFF', fontWeight: '700', fontSize: 15 },
});
