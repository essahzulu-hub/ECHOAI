import React, { useEffect, useState } from 'react';
import { ActivityIndicator, BackHandler, StyleSheet, Text, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { AuthProvider, useAuth } from './src/context/AuthContext';
import { isSupabaseConfigured } from './src/supabase';
import { AuthScreen } from './src/screens/AuthScreen';
import { ChatsScreen } from './src/screens/ChatsScreen';
import { ChatScreen } from './src/screens/ChatScreen';
import { NewChatScreen } from './src/screens/NewChatScreen';
import { PlaceholderScreen } from './src/screens/PlaceholderScreens';
import type { Tab } from './src/components/BottomNav';
import { colors } from './src/theme';

type Route =
  | { name: 'tabs'; tab: Tab }
  | { name: 'chat'; id: string }
  | { name: 'new' };

function Main() {
  const { session, loading } = useAuth();
  const [route, setRoute] = useState<Route>({ name: 'tabs', tab: 'chats' });

  useEffect(() => {
    if (!session) setRoute({ name: 'tabs', tab: 'chats' });
  }, [session]);

  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (route.name !== 'tabs') {
        setRoute({ name: 'tabs', tab: 'chats' });
        return true;
      }
      if (route.tab !== 'chats') {
        setRoute({ name: 'tabs', tab: 'chats' });
        return true;
      }
      return false;
    });
    return () => sub.remove();
  }, [route]);

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color={colors.blue} />
      </View>
    );
  }

  if (!session) return <AuthScreen />;

  if (route.name === 'chat') {
    return (
      <ChatScreen
        conversationId={route.id}
        onBack={() => setRoute({ name: 'tabs', tab: 'chats' })}
      />
    );
  }

  if (route.name === 'new') {
    return (
      <NewChatScreen
        onBack={() => setRoute({ name: 'tabs', tab: 'chats' })}
        onOpenChat={(id) => setRoute({ name: 'chat', id })}
      />
    );
  }

  if (route.tab === 'chats') {
    return (
      <ChatsScreen
        onOpenChat={(id) => setRoute({ name: 'chat', id })}
        onOpenNew={() => setRoute({ name: 'new' })}
        onTab={(tab) => setRoute({ name: 'tabs', tab })}
      />
    );
  }

  return (
    <PlaceholderScreen
      tab={route.tab}
      onTab={(tab) => setRoute({ name: 'tabs', tab })}
      onPlus={() => setRoute({ name: 'new' })}
    />
  );
}

function ConfigMissing() {
  return (
    <View style={styles.center}>
      <Text style={styles.configTitle}>EchoAI needs Supabase keys</Text>
      <Text style={styles.configText}>
        Copy mobile/.env.example to mobile/.env and set EXPO_PUBLIC_SUPABASE_URL and
        EXPO_PUBLIC_SUPABASE_ANON_KEY. Then restart the app.
      </Text>
    </View>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <StatusBar style="dark" />
      {isSupabaseConfigured ? (
        <AuthProvider>
          <Main />
        </AuthProvider>
      ) : (
        <ConfigMissing />
      )}
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.bg,
    padding: 28,
  },
  configTitle: { fontSize: 19, fontWeight: '700', color: colors.text, marginBottom: 10 },
  configText: { fontSize: 14, color: colors.muted, textAlign: 'center', lineHeight: 20 },
});
