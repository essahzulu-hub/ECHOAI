import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { Image } from 'expo-image';
import { colors } from '../theme';

const PALETTE = ['#2F80ED', '#27AE60', '#9B51E0', '#EB5757', '#F2994A', '#00A3C4', '#E85D9A'];

type Props = {
  name?: string | null;
  uri?: string | null;
  size?: number;
  online?: boolean;
  badge?: number | string | null;
  ring?: boolean;
};

function initials(name: string | null | undefined): string {
  const parts = (name ?? '').trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return '?';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[1][0]).toUpperCase();
}

function colorFor(name: string | null | undefined): string {
  const s = name ?? '?';
  let sum = 0;
  for (let i = 0; i < s.length; i += 1) sum += s.charCodeAt(i);
  return PALETTE[sum % PALETTE.length];
}

export function Avatar({ name, uri, size = 48, online, badge, ring }: Props) {
  const dot = Math.max(10, Math.round(size * 0.24));
  return (
    <View style={{ width: size, height: size }}>
      <View
        style={[
          styles.circle,
          { width: size, height: size, borderRadius: size / 2 },
          ring ? styles.ring : null,
          !uri ? { backgroundColor: colorFor(name) } : null,
        ]}
      >
        {uri ? (
          <Image
            source={{ uri }}
            style={{ width: size, height: size, borderRadius: size / 2 }}
            contentFit="cover"
            transition={120}
          />
        ) : (
          <Text style={[styles.initials, { fontSize: Math.round(size * 0.36) }]}>
            {initials(name)}
          </Text>
        )}
      </View>

      {online ? (
        <View
          style={[
            styles.dot,
            styles.onlineDot,
            { width: dot, height: dot, borderRadius: dot / 2, borderWidth: Math.max(2, dot * 0.18) },
          ]}
        />
      ) : null}

      {badge !== undefined && badge !== null ? (
        <View
          style={[
            styles.dot,
            styles.badge,
            { minWidth: dot + 4, height: dot + 4, borderRadius: (dot + 4) / 2 },
          ]}
        >
          <Text style={styles.badgeText}>{badge}</Text>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  circle: {
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
  ring: {
    borderWidth: 2,
    borderColor: colors.card,
  },
  initials: {
    color: '#FFFFFF',
    fontWeight: '700',
  },
  dot: {
    position: 'absolute',
  },
  onlineDot: {
    right: -1,
    bottom: -1,
    backgroundColor: colors.green,
    borderColor: colors.bg,
  },
  badge: {
    right: -4,
    top: -4,
    backgroundColor: colors.blue,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 3,
  },
  badgeText: {
    color: '#FFFFFF',
    fontSize: 10,
    fontWeight: '700',
  },
});
