import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Image } from 'expo-image';
import * as ImagePicker from 'expo-image-picker';
import { Ionicons } from '@expo/vector-icons';
import { supabase } from '../supabase';
import { useAuth } from '../context/AuthContext';
import { Avatar } from '../components/Avatar';
import { clockTime, dayLabel, firstName, isOnline, nameOf, previewText, sameDay } from '../lib/format';
import { colors } from '../theme';
import type { ConversationInfo, ConversationKind, Message, Profile } from '../types';

type ConversationRow = {
  id: string;
  title: string;
  kind: ConversationKind;
  category: string;
  conversation_members: { user_id: string; profiles: Profile | null }[];
};

type Props = {
  conversationId: string;
  onBack: () => void;
};

const QUICK_ACTIONS: { label: string; icon: keyof typeof Ionicons.glyphMap }[] = [
  { label: 'Files', icon: 'document-attach-outline' },
  { label: 'Images', icon: 'image-outline' },
  { label: 'Audio', icon: 'mic-outline' },
  { label: 'Video', icon: 'videocam-outline' },
];

export function ChatScreen({ conversationId, onBack }: Props) {
  const { session } = useAuth();
  const userId = session?.user.id ?? '';

  const [info, setInfo] = useState<ConversationInfo | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(true);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [aiPending, setAiPending] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const scrollRef = useRef<React.ComponentRef<typeof ScrollView>>(null);

  const appendMessage = useCallback((msg: Message) => {
    setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]));
  }, []);

  const load = useCallback(async () => {
    if (!userId) return;
    setLoading(true);

    const { data: conv } = await supabase
      .from('conversations')
      .select(
        'id, title, kind, category, conversation_members(user_id, profiles(id, username, display_name, avatar_url))',
      )
      .eq('id', conversationId)
      .maybeSingle();

    if (conv) {
      const row = conv as unknown as ConversationRow;
      setInfo({
        id: row.id,
        title: row.title,
        kind: row.kind,
        category: row.category,
        members: row.conversation_members.map((m) => ({ user_id: m.user_id, profile: m.profiles })),
      });
    }

    const { data: msgs } = await supabase
      .from('messages')
      .select('*')
      .eq('conversation_id', conversationId)
      .order('created_at', { ascending: true })
      .limit(300);

    setMessages((msgs as Message[] | null) ?? []);
    setLoading(false);

    await supabase
      .from('conversation_members')
      .update({ last_read_at: new Date().toISOString() })
      .eq('conversation_id', conversationId)
      .eq('user_id', userId);
  }, [conversationId, userId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const channel = supabase
      .channel(`chat-${conversationId}`)
      .on(
        'postgres_changes',
        {
          event: '*',
          schema: 'public',
          table: 'messages',
          filter: `conversation_id=eq.${conversationId}`,
        },
        (payload) => {
          if (payload.eventType === 'INSERT') {
            appendMessage(payload.new as Message);
          } else if (payload.eventType === 'UPDATE') {
            const next = payload.new as Message;
            setMessages((prev) => prev.map((m) => (m.id === next.id ? next : m)));
          }
        },
      )
      .subscribe();

    return () => {
      void supabase.removeChannel(channel);
    };
  }, [conversationId, appendMessage]);

  const title = useMemo(() => {
    if (!info) return 'Chat';
    if (info.kind === 'ai') return 'Echo AI';
    if (info.kind === 'dm') {
      const other = info.members.find((m) => m.user_id !== userId);
      return nameOf(other?.profile);
    }
    return info.title || 'Group chat';
  }, [info, userId]);

  const otherProfile =
    info?.kind === 'dm' ? info.members.find((m) => m.user_id !== userId)?.profile : null;

  const subtitle = useMemo(() => {
    if (!info) return '';
    if (info.kind === 'ai') return 'Always online';
    if (info.kind === 'dm') return isOnline(otherProfile?.id) ? 'Active now' : 'Offline';
    const active = info.members.filter((m) => isOnline(m.user_id)).length;
    return `${Math.max(active, 1)} People Active`;
  }, [info, otherProfile]);

  const senderName = useCallback(
    (msg: Message) => {
      if (msg.sender_id === null) return 'Echo AI';
      if (msg.sender_id === userId) return 'You';
      const member = info?.members.find((m) => m.user_id === msg.sender_id);
      return firstName(nameOf(member?.profile));
    },
    [info, userId],
  );

  const sendMessage = async () => {
    const body = text.trim();
    if (!body || sending || !userId) return;
    setSending(true);
    setAiError(null);

    const { data: inserted, error } = await supabase
      .from('messages')
      .insert({
        conversation_id: conversationId,
        sender_id: userId,
        body,
        kind: 'text',
        reply_to: replyTo?.id ?? null,
      })
      .select('*')
      .single();

    setSending(false);

    if (error) {
      Alert.alert('Send failed', error.message);
      return;
    }

    setText('');
    setReplyTo(null);
    if (inserted) appendMessage(inserted as Message);

    if (info?.kind === 'ai') {
      setAiPending(true);
      const { data, error: fnError } = await supabase.functions.invoke('ai-chat', {
        body: { conversation_id: conversationId },
      });
      setAiPending(false);
      if (fnError || data?.error) {
        setAiError(
          data?.error
            ? `Echo AI: ${data.error}`
            : 'Echo AI could not reply. Check the ai-chat function and its API keys.',
        );
      } else if (data?.message) {
        appendMessage(data.message as Message);
      }
    }
  };

  const pickImage = async () => {
    if (!userId || uploading) return;
    const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!permission.granted) {
      Alert.alert('Permission needed', 'Allow photo access to send images.');
      return;
    }

    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'],
      quality: 0.7,
    });
    if (result.canceled || result.assets.length === 0) return;

    const asset = result.assets[0];
    setUploading(true);
    try {
      const buffer = await fetch(asset.uri).then((r) => r.arrayBuffer());
      const ext = (asset.fileName?.split('.').pop() ?? 'jpg').toLowerCase();
      const contentType = asset.mimeType ?? 'image/jpeg';
      const path = `${userId}/${conversationId}/${Date.now()}.${ext}`;

      const { error: uploadError } = await supabase.storage
        .from('chat-media')
        .upload(path, buffer, { contentType, upsert: false });
      if (uploadError) throw new Error(uploadError.message);

      const { data: pub } = supabase.storage.from('chat-media').getPublicUrl(path);
      const { data: inserted, error: insertError } = await supabase
        .from('messages')
        .insert({
          conversation_id: conversationId,
          sender_id: userId,
          body: 'Photo',
          kind: 'image',
          attachment_url: pub.publicUrl,
          reply_to: replyTo?.id ?? null,
        })
        .select('*')
        .single();
      if (insertError) throw new Error(insertError.message);
      if (inserted) appendMessage(inserted as Message);
      setReplyTo(null);
    } catch (error) {
      Alert.alert('Upload failed', error instanceof Error ? error.message : 'Try again.');
    } finally {
      setUploading(false);
    }
  };

  const deleteMessage = async (msg: Message) => {
    const now = new Date().toISOString();
    setMessages((prev) => prev.map((m) => (m.id === msg.id ? { ...m, deleted_at: now } : m)));
    await supabase.from('messages').update({ deleted_at: now }).eq('id', msg.id);
  };

  const openMessageMenu = (msg: Message) => {
    if (msg.deleted_at) return;
    const options: { text: string; style?: 'destructive' | 'cancel'; onPress?: () => void }[] = [
      { text: 'Reply', onPress: () => setReplyTo(msg) },
    ];
    if (msg.sender_id === userId) {
      options.push({ text: 'Delete', style: 'destructive', onPress: () => void deleteMessage(msg) });
    }
    options.push({ text: 'Cancel', style: 'cancel' });
    Alert.alert('Message', undefined, options);
  };

  const onQuickAction = (label: string) => {
    if (label === 'Images') {
      void pickImage();
      return;
    }
    Alert.alert(`${label} messages`, `${label} messages are not available yet. Photos work now.`);
  };

  const openInfo = () => {
    const names = (info?.members ?? [])
      .map((m) => nameOf(m.profile))
      .filter(Boolean)
      .join(', ');
    Alert.alert(title, names || 'No members', [{ text: 'Close', style: 'cancel' }]);
  };

  const rows = useMemo(() => {
    const out: (
      | { type: 'day'; key: string; label: string }
      | { type: 'msg'; key: string; msg: Message }
    )[] = [];
    let prev: string | null = null;
    for (const msg of messages) {
      if (!prev || !sameDay(prev, msg.created_at)) {
        out.push({ type: 'day', key: `day-${msg.id}`, label: dayLabel(msg.created_at) });
      }
      out.push({ type: 'msg', key: msg.id, msg });
      prev = msg.created_at;
    }
    return out;
  }, [messages]);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        {/* Header */}
        <View style={styles.header}>
          <Pressable hitSlop={10} onPress={onBack} style={styles.backBtn}>
            <Ionicons name="chevron-back" size={26} color={colors.text} />
          </Pressable>
          <Avatar
            name={title}
            uri={otherProfile?.avatar_url}
            size={38}
            online={info?.kind === 'ai' ? true : isOnline(otherProfile?.id)}
          />
          <View style={styles.headerBody}>
            <Text style={styles.headerTitle} numberOfLines={1}>
              {title}
            </Text>
            <View style={styles.headerSubRow}>
              <View style={styles.activeDot} />
              <Text style={styles.headerSub} numberOfLines={1}>
                {subtitle}
              </Text>
            </View>
          </View>
          <Pressable
            hitSlop={10}
            onPress={() =>
              Alert.alert('Calls', 'Voice and video calls are coming soon.')
            }
          >
            <Ionicons name="call-outline" size={21} color={colors.text} />
          </Pressable>
          <Pressable hitSlop={10} onPress={openInfo}>
            <Ionicons name="ellipsis-horizontal" size={22} color={colors.text} />
          </Pressable>
        </View>

        {/* Messages */}
        <ScrollView
          ref={scrollRef}
          style={styles.flex}
          contentContainerStyle={styles.messages}
          onContentSizeChange={() => scrollRef.current?.scrollToEnd({ animated: true })}
          keyboardShouldPersistTaps="handled"
        >
          {loading ? (
            <ActivityIndicator color={colors.blue} style={{ marginTop: 40 }} />
          ) : null}

          {rows.map((row) => {
            if (row.type === 'day') {
              return (
                <Text key={row.key} style={styles.dayLabel}>
                  {row.label}
                </Text>
              );
            }

            const msg = row.msg;
            const mine = msg.sender_id === userId;
            const quoted = msg.reply_to
              ? messages.find((m) => m.id === msg.reply_to) ?? null
              : null;

            return (
              <View key={row.key} style={[styles.msgRow, mine ? styles.msgRowMine : null]}>
                <Pressable
                  onLongPress={() => openMessageMenu(msg)}
                  delayLongPress={300}
                  style={[styles.bubble, mine ? styles.bubbleMine : styles.bubbleTheirs]}
                >
                  {!mine && info?.kind === 'group' ? (
                    <Text style={styles.senderLabel}>{senderName(msg)}</Text>
                  ) : null}

                  {quoted ? (
                    <View style={[styles.quote, mine ? styles.quoteMine : null]}>
                      <Text
                        style={[styles.quoteName, mine ? styles.textLight : null]}
                        numberOfLines={1}
                      >
                        {senderName(quoted)}
                      </Text>
                      <Text
                        style={[styles.quoteText, mine ? styles.textLight : null]}
                        numberOfLines={2}
                      >
                        {quoted.deleted_at
                          ? 'Deleted message'
                          : previewText(quoted.body, quoted.kind)}
                      </Text>
                    </View>
                  ) : null}

                  {msg.deleted_at ? (
                    <Text style={[styles.deletedText, mine ? styles.textLight : null]}>
                      This message was deleted
                    </Text>
                  ) : (
                    <>
                      {msg.kind === 'image' && msg.attachment_url ? (
                        <Image
                          source={{ uri: msg.attachment_url }}
                          style={styles.msgImage}
                          contentFit="cover"
                          transition={150}
                        />
                      ) : null}
                      {msg.body && msg.kind !== 'image' ? (
                        <Text style={[styles.msgText, mine ? styles.textLight : null]}>
                          {msg.body}
                        </Text>
                      ) : null}
                    </>
                  )}

                  <View style={styles.metaRow}>
                    <Text style={[styles.metaText, mine ? styles.textLight : null]}>
                      {clockTime(msg.created_at)}
                    </Text>
                    {mine ? (
                      <Ionicons
                        name="checkmark-done"
                        size={15}
                        color="rgba(255,255,255,0.85)"
                      />
                    ) : null}
                  </View>
                </Pressable>
              </View>
            );
          })}

          {aiPending ? (
            <View style={styles.msgRow}>
              <View style={[styles.bubble, styles.bubbleTheirs]}>
                <Text style={styles.typingText}>Echo AI is typing…</Text>
              </View>
            </View>
          ) : null}

          {aiError ? (
            <View style={styles.errorBanner}>
              <Ionicons name="alert-circle-outline" size={16} color={colors.red} />
              <Text style={styles.errorBannerText}>{aiError}</Text>
            </View>
          ) : null}
        </ScrollView>

        {/* Composer */}
        <View style={styles.composerArea}>
          {replyTo ? (
            <View style={styles.replyBar}>
              <View style={styles.replyBarBody}>
                <Text style={styles.replyBarName}>Replying to {senderName(replyTo)}</Text>
                <Text style={styles.replyBarText} numberOfLines={1}>
                  {previewText(replyTo.body, replyTo.kind)}
                </Text>
              </View>
              <Pressable hitSlop={10} onPress={() => setReplyTo(null)}>
                <Ionicons name="close" size={20} color={colors.muted} />
              </Pressable>
            </View>
          ) : null}

          {uploading ? (
            <View style={styles.uploadingRow}>
              <ActivityIndicator size="small" color={colors.blue} />
              <Text style={styles.uploadingText}>Uploading photo…</Text>
            </View>
          ) : null}

          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={styles.actions}
          >
            {QUICK_ACTIONS.map((action) => (
              <Pressable
                key={action.label}
                style={styles.actionChip}
                onPress={() => onQuickAction(action.label)}
              >
                <Ionicons name={action.icon} size={16} color={colors.blue} />
                <Text style={styles.actionText}>{action.label}</Text>
              </Pressable>
            ))}
          </ScrollView>

          <View style={styles.inputRow}>
            <View style={styles.inputWrap}>
              <TextInput
                style={styles.input}
                placeholder="Type message..."
                placeholderTextColor={colors.muted}
                value={text}
                onChangeText={setText}
                multiline
                maxLength={4000}
              />
              <Pressable
                hitSlop={8}
                onPress={() => Alert.alert('Voice notes', 'Voice notes are coming soon.')}
              >
                <Ionicons name="mic-outline" size={21} color={colors.muted} />
              </Pressable>
            </View>
            <Pressable
              style={[
                styles.sendBtn,
                !text.trim() || sending ? styles.sendBtnDisabled : null,
              ]}
              onPress={() => {
                if (text.trim()) void sendMessage();
              }}
            >
              {sending ? (
                <ActivityIndicator size="small" color="#FFFFFF" />
              ) : (
                <Ionicons name="send" size={18} color="#FFFFFF" />
              )}
            </Pressable>
          </View>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  flex: { flex: 1 },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
    backgroundColor: colors.card,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  backBtn: { paddingRight: 2 },
  headerBody: { flex: 1, marginLeft: 2 },
  headerTitle: { fontSize: 16, fontWeight: '700', color: colors.text },
  headerSubRow: { flexDirection: 'row', alignItems: 'center', gap: 5, marginTop: 2 },
  activeDot: { width: 7, height: 7, borderRadius: 4, backgroundColor: colors.green },
  headerSub: { fontSize: 12, color: colors.muted },
  messages: { paddingHorizontal: 14, paddingTop: 10, paddingBottom: 16 },
  dayLabel: {
    alignSelf: 'center',
    fontSize: 11,
    color: colors.muted,
    marginVertical: 10,
  },
  msgRow: { flexDirection: 'row', justifyContent: 'flex-start', marginBottom: 8 },
  msgRowMine: { justifyContent: 'flex-end' },
  bubble: {
    maxWidth: '82%',
    borderRadius: 18,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  bubbleTheirs: {
    backgroundColor: colors.bubbleIn,
    borderBottomLeftRadius: 6,
  },
  bubbleMine: {
    backgroundColor: colors.blue,
    borderBottomRightRadius: 6,
  },
  senderLabel: { fontSize: 11, fontWeight: '700', color: colors.blue, marginBottom: 3 },
  msgText: { fontSize: 15, color: colors.text, lineHeight: 21 },
  textLight: { color: '#FFFFFF' },
  deletedText: { fontSize: 14, fontStyle: 'italic', color: colors.muted },
  msgImage: { width: 210, height: 210, borderRadius: 12, marginBottom: 6, backgroundColor: colors.border },
  metaRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'flex-end',
    gap: 4,
    marginTop: 4,
  },
  metaText: { fontSize: 10, color: colors.muted },
  quote: {
    borderLeftWidth: 3,
    borderLeftColor: colors.blue,
    backgroundColor: 'rgba(47, 128, 237, 0.08)',
    borderRadius: 8,
    paddingHorizontal: 8,
    paddingVertical: 5,
    marginBottom: 6,
  },
  quoteMine: {
    borderLeftColor: '#FFFFFF',
    backgroundColor: 'rgba(255, 255, 255, 0.18)',
  },
  quoteName: { fontSize: 11, fontWeight: '700', color: colors.blue },
  quoteText: { fontSize: 12, color: colors.textSoft, marginTop: 2 },
  typingText: { fontSize: 14, color: colors.muted, fontStyle: 'italic' },
  errorBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    backgroundColor: '#FDECEC',
    borderRadius: 12,
    padding: 10,
    marginTop: 6,
  },
  errorBannerText: { flex: 1, fontSize: 12, color: colors.red },
  composerArea: {
    backgroundColor: colors.card,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    paddingTop: 8,
    paddingBottom: 10,
    paddingHorizontal: 12,
  },
  replyBar: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    backgroundColor: colors.bg,
    borderRadius: 12,
    paddingHorizontal: 12,
    paddingVertical: 8,
    marginBottom: 8,
  },
  replyBarBody: { flex: 1 },
  replyBarName: { fontSize: 12, fontWeight: '700', color: colors.blue },
  replyBarText: { fontSize: 12, color: colors.muted, marginTop: 1 },
  uploadingRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 8 },
  uploadingText: { fontSize: 12, color: colors.muted },
  actions: { gap: 8, paddingBottom: 10 },
  actionChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    backgroundColor: colors.blueSoft,
    borderRadius: 999,
    paddingHorizontal: 12,
    paddingVertical: 7,
  },
  actionText: { fontSize: 13, fontWeight: '600', color: colors.blue },
  inputRow: { flexDirection: 'row', alignItems: 'flex-end', gap: 8 },
  inputWrap: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: 8,
    backgroundColor: colors.bg,
    borderRadius: 22,
    borderWidth: 1,
    borderColor: colors.border,
    paddingHorizontal: 14,
    paddingVertical: 8,
    minHeight: 44,
  },
  input: {
    flex: 1,
    fontSize: 15,
    color: colors.text,
    paddingTop: 0,
    paddingBottom: 0,
    maxHeight: 110,
  },
  sendBtn: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: colors.blue,
    alignItems: 'center',
    justifyContent: 'center',
  },
  sendBtnDisabled: { backgroundColor: '#B9D3FA' },
});
