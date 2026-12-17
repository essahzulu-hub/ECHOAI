export type Profile = {
  id: string;
  username: string | null;
  display_name: string | null;
  avatar_url: string | null;
  xp?: number;
  created_at?: string;
};

export type ConversationKind = 'dm' | 'group' | 'ai';

export type ChatMember = {
  user_id: string;
  profile: Profile | null;
};

export type MessageKind = 'text' | 'image' | 'audio' | 'file';

export type Message = {
  id: string;
  conversation_id: string;
  sender_id: string | null;
  body: string;
  kind: MessageKind;
  attachment_url: string | null;
  reply_to: string | null;
  created_at: string;
  deleted_at: string | null;
};

export type ChatItem = {
  id: string;
  title: string;
  kind: ConversationKind;
  category: string;
  is_favorite: boolean;
  members: ChatMember[];
  lastMessage: Message | null;
  unread: number;
};

export type ConversationInfo = {
  id: string;
  title: string;
  kind: ConversationKind;
  category: string;
  members: ChatMember[];
};
