import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { BottomNav, type Tab } from '../components/BottomNav';
import { colors } from '../theme';

type Props = {
  tab: 'calls' | 'updates';
  onTab: (tab: Tab) => void;
  onPlus: () => void;
};

const COPY: Record<'calls' | 'updates', { title: string; body: string; icon: keyof typeof Ionicons.glyphMap }> = {
  calls: {
    title: 'Calls',
    body: 'Voice and video calls with friends and Echo AI will appear here.',
    icon: 'call-outline',
  },
  updates: {
    title: 'Updates',
    body: 'Status updates from your friends will appear here.',
    icon: 'time-outline',
  },
};

export function PlaceholderScreen({ tab, onTab, onPlus }: Props) {
  const copy = COPY[tab];
  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <Text style={styles.title}>{copy.title}</Text>
      </View>
      <View style={styles.body}>
        <View style={styles.iconWrap}>
          <Ionicons name={copy.icon} size={38} color={colors.blue} />
        </View>
        <Text style={styles.bodyTitle}>Coming soon</Text>
        <Text style={styles.bodyText}>{copy.body}</Text>
      </View>
      <BottomNav active={tab} onTab={onTab} onPlus={onPlus} />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  header: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 10 },
  title: { fontSize: 30, fontWeight: '800', color: colors.text },
  body: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 36 },
  iconWrap: {
    width: 84,
    height: 84,
    borderRadius: 42,
    backgroundColor: colors.blueSoft,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 16,
  },
  bodyTitle: { fontSize: 18, fontWeight: '700', color: colors.text },
  bodyText: { fontSize: 14, color: colors.muted, textAlign: 'center', marginTop: 6, lineHeight: 20 },
});
