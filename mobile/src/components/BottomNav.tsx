import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { colors } from '../theme';

export type Tab = 'chats' | 'calls' | 'updates';

type Props = {
  active: Tab;
  onTab: (tab: Tab) => void;
  onPlus: () => void;
};

const ITEMS: { key: Tab; label: string; icon: keyof typeof Ionicons.glyphMap; iconActive: keyof typeof Ionicons.glyphMap }[] = [
  { key: 'chats', label: 'Chats', icon: 'chatbubble-ellipses-outline', iconActive: 'chatbubble-ellipses' },
  { key: 'calls', label: 'Call', icon: 'call-outline', iconActive: 'call' },
  { key: 'updates', label: 'Updates', icon: 'time-outline', iconActive: 'time' },
];

export function BottomNav({ active, onTab, onPlus }: Props) {
  return (
    <View style={styles.bar}>
      {ITEMS.map((item) => {
        const isActive = active === item.key;
        return (
          <Pressable key={item.key} style={styles.item} onPress={() => onTab(item.key)}>
            <Ionicons
              name={isActive ? item.iconActive : item.icon}
              size={24}
              color={isActive ? colors.blue : colors.muted}
            />
            <Text style={[styles.label, isActive ? styles.labelActive : null]}>{item.label}</Text>
          </Pressable>
        );
      })}
      <Pressable style={styles.item} onPress={onPlus}>
        <View style={styles.plusCircle}>
          <Ionicons name="add" size={24} color={colors.text} />
        </View>
        <Text style={styles.label}>New</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    backgroundColor: colors.card,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    paddingTop: 8,
    paddingBottom: 6,
    paddingHorizontal: 8,
  },
  item: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 3,
    paddingVertical: 4,
  },
  label: {
    fontSize: 11,
    color: colors.muted,
    fontWeight: '500',
  },
  labelActive: {
    color: colors.blue,
    fontWeight: '700',
  },
  plusCircle: {
    width: 30,
    height: 30,
    borderRadius: 15,
    borderWidth: 1.5,
    borderColor: colors.text,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
