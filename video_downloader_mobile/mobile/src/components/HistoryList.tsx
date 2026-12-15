import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import type { HistoryItem } from '../storage';
import { colors, radius, spacing } from '../theme';

type Props = {
  items: HistoryItem[];
  busyId: string | null;
  onSave: (item: HistoryItem) => void;
  onShare: (item: HistoryItem) => void;
  onClear: () => void;
};

function when(timestamp: number): string {
  const diff = Date.now() - timestamp;
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export function HistoryList({ items, busyId, onSave, onShare, onClear }: Props) {
  if (items.length === 0) return null;

  return (
    <View style={styles.wrap}>
      <View style={styles.headerRow}>
        <Text style={styles.header}>Recent downloads</Text>
        <Pressable onPress={onClear} hitSlop={8}>
          <Text style={styles.clear}>Clear</Text>
        </Pressable>
      </View>

      {items.map((item) => {
        const busy = busyId === item.jobId;
        return (
          <View key={item.jobId} style={styles.row}>
            <View style={styles.iconCircle}>
              <Ionicons name="videocam-outline" size={18} color={colors.accent} />
            </View>
            <View style={styles.textCol}>
              <Text style={styles.title} numberOfLines={1}>
                {item.title || item.filename}
              </Text>
              <Text style={styles.meta} numberOfLines={1}>
                {when(item.createdAt)} · {item.filename}
              </Text>
            </View>
            <Pressable
              onPress={() => onSave(item)}
              disabled={busy}
              hitSlop={6}
              style={styles.iconButton}
            >
              <Ionicons name="download-outline" size={20} color={colors.text} />
            </Pressable>
            <Pressable
              onPress={() => onShare(item)}
              disabled={busy}
              hitSlop={6}
              style={styles.iconButton}
            >
              <Ionicons name="share-outline" size={19} color={colors.text} />
            </Pressable>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { marginTop: spacing(6) },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: spacing(2.5),
  },
  header: { color: colors.text, fontSize: 15, fontWeight: '700' },
  clear: { color: colors.muted, fontSize: 13, fontWeight: '600' },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing(2.5),
    paddingVertical: spacing(2.5),
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.borderSoft,
  },
  iconCircle: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  textCol: { flex: 1 },
  title: { color: colors.text, fontSize: 14, fontWeight: '600' },
  meta: { color: colors.muted, fontSize: 12, marginTop: 2 },
  iconButton: {
    width: 36,
    height: 36,
    borderRadius: radius.sm,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
