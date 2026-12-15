import { Ionicons } from '@expo/vector-icons';
import React, { useState } from 'react';
import { Image, Pressable, StyleSheet, Text, View } from 'react-native';
import type { Quality, VideoInfo } from '../api';
import { colors, radius, spacing } from '../theme';
import { humanDuration } from '../utils';

type Props = {
  info: VideoInfo;
  quality: Quality;
  onQualityChange: (quality: Quality) => void;
  onDownload: () => void;
  downloading: boolean;
};

const AUDIO = 'audio' as const;
const BEST = 'best' as const;

function Chip({
  label,
  active,
  onPress,
}: {
  label: string;
  active: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      style={[styles.chip, active && styles.chipActive]}
      android_ripple={{ color: 'rgba(255,255,255,0.08)' }}
    >
      <Text style={[styles.chipText, active && styles.chipTextActive]}>{label}</Text>
    </Pressable>
  );
}

export function VideoCard({ info, quality, onQualityChange, onDownload, downloading }: Props) {
  const [thumbFailed, setThumbFailed] = useState(false);
  const duration = humanDuration(info.duration);
  const isAudio = quality === AUDIO;
  const showThumb = Boolean(info.thumbnail) && !thumbFailed;

  return (
    <View style={styles.card}>
      <View style={styles.thumbWrap}>
        {showThumb ? (
          <Image
            source={{ uri: info.thumbnail as string }}
            style={styles.thumb}
            resizeMode="cover"
            onError={() => setThumbFailed(true)}
          />
        ) : (
          <View style={[styles.thumb, styles.thumbFallback]}>
            <Ionicons name="videocam-outline" size={40} color={colors.muted} />
          </View>
        )}
        {duration ? (
          <View style={styles.durationBadge}>
            <Text style={styles.durationText}>{duration}</Text>
          </View>
        ) : null}
      </View>

      <Text style={styles.title} numberOfLines={3}>
        {info.title}
      </Text>
      <View style={styles.metaRow}>
        <Ionicons name="person-circle-outline" size={15} color={colors.muted} />
        <Text style={styles.meta} numberOfLines={1}>
          {info.uploader || info.extractor || 'Unknown source'}
        </Text>
      </View>

      <Text style={styles.sectionLabel}>Quality</Text>
      <View style={styles.chips}>
        <Chip label="Best" active={quality === BEST} onPress={() => onQualityChange(BEST)} />
        {info.heights.map((height) => (
          <Chip
            key={height}
            label={`${height}p`}
            active={quality === height}
            onPress={() => onQualityChange(height)}
          />
        ))}
        <Chip label="Audio only" active={quality === AUDIO} onPress={() => onQualityChange(AUDIO)} />
      </View>

      <Pressable
        onPress={onDownload}
        disabled={downloading}
        style={({ pressed }) => [
          styles.downloadButton,
          pressed && { backgroundColor: colors.accentPressed },
          downloading && { opacity: 0.7 },
        ]}
      >
        <Ionicons
          name={isAudio ? 'musical-notes-outline' : 'download-outline'}
          size={20}
          color={colors.onAccent}
        />
        <Text style={styles.downloadText}>{isAudio ? 'Download audio' : 'Download video'}</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surfaceAlt,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.borderSoft,
    padding: spacing(3.5),
  },
  thumbWrap: { borderRadius: radius.md, overflow: 'hidden', marginBottom: spacing(3) },
  thumb: { width: '100%', height: 190, backgroundColor: colors.surface },
  thumbFallback: { alignItems: 'center', justifyContent: 'center' },
  durationBadge: {
    position: 'absolute',
    right: spacing(2),
    bottom: spacing(2),
    backgroundColor: 'rgba(0,0,0,0.78)',
    paddingHorizontal: spacing(2),
    paddingVertical: 2,
    borderRadius: radius.sm,
  },
  durationText: { color: '#fff', fontSize: 12, fontWeight: '600' },
  title: { color: colors.text, fontSize: 16, fontWeight: '700', lineHeight: 22 },
  metaRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing(1.5),
    marginTop: spacing(2),
  },
  meta: { color: colors.muted, fontSize: 13, flexShrink: 1 },
  sectionLabel: {
    color: colors.muted,
    fontSize: 12,
    fontWeight: '700',
    letterSpacing: 0.6,
    textTransform: 'uppercase',
    marginTop: spacing(5),
    marginBottom: spacing(2),
  },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing(2) },
  chip: {
    paddingHorizontal: spacing(3),
    paddingVertical: spacing(2),
    borderRadius: radius.pill,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  chipActive: { backgroundColor: colors.accent, borderColor: colors.accent },
  chipText: { color: colors.text, fontSize: 13, fontWeight: '600' },
  chipTextActive: { color: colors.onAccent },
  downloadButton: {
    marginTop: spacing(5),
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing(2),
    backgroundColor: colors.accent,
    borderRadius: radius.md,
    paddingVertical: spacing(4),
  },
  downloadText: { color: colors.onAccent, fontSize: 16, fontWeight: '800' },
});
