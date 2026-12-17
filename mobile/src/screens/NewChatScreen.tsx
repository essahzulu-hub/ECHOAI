import React, { useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Pressable,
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
import { nameOf } from '../lib/format';
import { colors } from '../theme';
import type { Profile } from '../types';

type Props = {
  onBack: () => void;
  onOpenChat: (id: string) => void;
};

export function NewChatScreen({ onBack, onOpenChat }: Props) {
  const { session } = useAuth();
  const userId = session?.user.id ?? '';
  const [people, setPeople] = useState<Profile[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let mounted = true;
    (async () => {
      const { data } = await supabase
        .from('profiles')
        .select('id, username, display_name, avatar_url')
        .neq('id', userId)
        .order('display_name', { ascending: true })
        .limit(100);
      if (!mounted) return;
      setPeople((data as Profile[] | null) ?? []);
      setLoading(false);
    })();
    return () => {
      mounted = false;
    };
  }, [userId]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return people;
    return people.filter((p) => {
      const name = nameOf(p).toLowerCase();
      const username = (p.username ?? '').toLowerCase();
      return name.includes(q) || username.includes(q);
    });
  }, [people, query]);

  const toggle = (id: string) => {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const startAiChat = async () => {
    if (busy) return;
    setBusy(true);
    const { data, error } = await supabase.rpc('start_ai_chat');
    setBusy(false);
    if (error || !data) {
      Alert.alert('Echo AI', error?.message ?? 'Could not start the chat.');
      return;
    }
    onOpenChat(String(data));
  };

  const startChat = async () => {
    if (busy || selected.length === 0) return;
    setBusy(true);
    const isGroup = selected.length > 1;
    const { data, error } = await supabase.rpc('create_conversation', {
      p_title: isGroup ? 'New group' : '',
      p_kind: isGroup ? 'group' : 'dm',
      p_member_ids: selected,
      p_category: 'general',
    });
    setBusy(false);
    if (error || !data) {
      Alert.alert('Could not start chat', error?.message ?? 'Try again.');
      return;
    }
    onOpenChat(String(data));
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <Pressable hitSlop={10} onPress={onBack}>
          <Ionicons name="chevron-back" size={26} color={colors.text} />
        </Pressable>
        <Text style={styles.headerTitle}>New chat</Text>
        <View style={{ width: 26 }} />
      </View>

      <View style={styles.searchWrap}>
        <Ionicons name="search-outline" size={18} color={colors.muted} />
        <TextInput
          style={styles.searchInput}
          placeholder="Search people"
          placeholderTextColor={colors.muted}
          value={query}
          onChangeText={setQuery}
        />
      </View>

      <Pressable style={styles.aiCard} onPress={() => void startAiChat()} disabled={busy}>
        <View style={styles.aiIcon}>
          <Ionicons name="sparkles" size={20} color="#FFFFFF" />
        </View>
        <View style={styles.personBody}>
          <Text style={styles.personName}>Echo AI</Text>
          <Text style={styles.personSub}>Your AI companion — always online</Text>
        </View>
        <Ionicons name="chevron-forward" size={20} color={colors.muted} />
      </Pressable>

      <Text style={styles.sectionLabel}>
        {selected.length > 1 ? `${selected.length} people selected — group chat` : 'People'}
      </Text>

      <FlatList
        data={visible}
        keyExtractor={(item) => item.id}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={styles.listContent}
        renderItem={({ item }) => {
          const checked = selected.includes(item.id);
          return (
            <Pressable style={styles.personRow} onPress={() => toggle(item.id)}>
              <Avatar name={nameOf(item)} uri={item.avatar_url} size={44} />
              <View style={styles.personBody}>
                <Text style={styles.personName}>{nameOf(item)}</Text>
                <Text style={styles.personSub}>@{item.username ?? 'user'}</Text>
              </View>
              <View style={[styles.check, checked ? styles.checkOn : null]}>
                {checked ? <Ionicons name="checkmark" size={16} color="#FFFFFF" /> : null}
              </View>
            </Pressable>
          );
        }}
        ListEmptyComponent={
          loading ? (
            <ActivityIndicator color={colors.blue} style={{ marginTop: 30 }} />
          ) : (
            <Text style={styles.emptyText}>
              {query ? 'No people match your search.' : 'No other people yet. Invite friends to join.'}
            </Text>
          )
        }
      />

      <View style={styles.footer}>
        <Pressable
          style={[styles.startBtn, selected.length === 0 || busy ? styles.startBtnDisabled : null]}
          onPress={() => void startChat()}
          disabled={selected.length === 0 || busy}
        >
          {busy ? (
            <ActivityIndicator color="#FFFFFF" />
          ) : (
            <Text style={styles.startBtnText}>
              {selected.length > 1
                ? 'Create group'
                : selected.length === 1
                  ? 'Start chat'
                  : 'Select one or more people'}
            </Text>
          )}
        </Pressable>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 14,
    paddingVertical: 10,
    backgroundColor: colors.card,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  headerTitle: { fontSize: 17, fontWeight: '700', color: colors.text },
  searchWrap: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    backgroundColor: colors.card,
    margin: 16,
    marginBottom: 10,
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.border,
  },
  searchInput: { flex: 1, fontSize: 15, color: colors.text, padding: 0 },
  aiCard: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    backgroundColor: colors.card,
    marginHorizontal: 16,
    padding: 12,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: colors.border,
  },
  aiIcon: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: colors.blue,
    alignItems: 'center',
    justifyContent: 'center',
  },
  sectionLabel: {
    fontSize: 12,
    fontWeight: '700',
    color: colors.muted,
    textTransform: 'uppercase',
    letterSpacing: 0.6,
    paddingHorizontal: 20,
    paddingTop: 18,
    paddingBottom: 6,
  },
  listContent: { paddingHorizontal: 16, paddingBottom: 12, flexGrow: 1 },
  personRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingVertical: 9,
    paddingHorizontal: 4,
  },
  personBody: { flex: 1 },
  personName: { fontSize: 15, fontWeight: '700', color: colors.text },
  personSub: { fontSize: 12, color: colors.muted, marginTop: 2 },
  check: {
    width: 24,
    height: 24,
    borderRadius: 12,
    borderWidth: 1.5,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.card,
  },
  checkOn: { backgroundColor: colors.blue, borderColor: colors.blue },
  emptyText: { textAlign: 'center', color: colors.muted, fontSize: 14, marginTop: 30 },
  footer: {
    paddingHorizontal: 16,
    paddingVertical: 12,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    backgroundColor: colors.card,
  },
  startBtn: {
    backgroundColor: colors.blue,
    borderRadius: 14,
    paddingVertical: 14,
    alignItems: 'center',
  },
  startBtnDisabled: { backgroundColor: '#B9D3FA' },
  startBtnText: { color: '#FFFFFF', fontSize: 15, fontWeight: '700' },
});
