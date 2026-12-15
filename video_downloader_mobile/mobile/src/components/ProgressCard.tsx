import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import type { Job } from '../api';
import { colors, radius, spacing } from '../theme';
import { humanBytes, humanEta, humanSpeed } from '../utils';

type Props = {
  job: Job;
  busyAction: 'save' | 'share' | null;
  onCancel: () => void;
  onClear: () => void;
  onSave: () => void;
  onShare: () => void;
};

export function ProgressCard({ job, busyAction, onCancel, onClear, onSave, onShare }: Props) {
  const active = job.status === 'queued' || job.status === 'downloading' || job.status === 'processing';

  if (active) {
    const pct = Math.max(0, Math.min(100, job.progress || 0));
    const heading =
      job.status === 'queued'
        ? 'Starting download…'
        : job.status === 'processing'
          ? 'Finishing up…'
          : 'Downloading';
    return (
      <View style={styles.card}>
        <View style={styles.headerRow}>
          <View style={styles.iconCircle}>
            <Ionicons name="cloud-download-outline" size={22} color={colors.accent} />
          </View>
          <View style={{ flex: 1 }}>
            <Text style={styles.heading}>{heading}</Text>
            <Text style={styles.sub} numberOfLines={1}>
              {job.title || 'Fetching video…'}
            </Text>
          </View>
          <Text style={styles.percent}>{pct.toFixed(0)}%</Text>
        </View>

        <View style={styles.track}>
          <View style={[styles.fill, { width: `${pct}%` }]} />
        </View>

        <Text style={styles.stats}>
          {humanBytes(job.downloaded_bytes)} / {humanBytes(job.total_bytes)}
          {'   •   '}
          {humanSpeed(job.speed)}
          {'   •   '}ETA {humanEta(job.eta)}
        </Text>

        <Pressable onPress={onCancel} style={[styles.button, styles.ghost]}>
          <Ionicons name="close-outline" size={18} color={colors.text} />
          <Text style={styles.ghostText}>Cancel</Text>
        </Pressable>
      </View>
    );
  }

  if (job.status === 'done') {
    return (
      <View style={styles.card}>
        <View style={styles.headerRow}>
          <View style={[styles.iconCircle, styles.iconOk]}>
            <Ionicons name="checkmark" size={22} color={colors.ok} />
          </View>
          <View style={{ flex: 1 }}>
            <Text style={styles.heading}>Ready to keep</Text>
            <Text style={styles.sub} numberOfLines={2}>
              {job.filename || job.title || 'Your video is ready'}
            </Text>
          </View>
        </View>

        <Pressable
          onPress={onSave}
          disabled={busyAction !== null}
          style={[styles.button, styles.primary, busyAction && { opacity: 0.6 }]}
        >
          <Ionicons name="images-outline" size={19} color={colors.onAccent} />
          <Text style={styles.primaryText}>
            {busyAction === 'save' ? 'Saving…' : 'Save to Gallery'}
          </Text>
        </Pressable>

        <Pressable
          onPress={onShare}
          disabled={busyAction !== null}
          style={[styles.button, styles.ghost, busyAction && { opacity: 0.6 }]}
        >
          <Ionicons name="share-outline" size={19} color={colors.text} />
          <Text style={styles.ghostText}>
            {busyAction === 'share' ? 'Opening…' : 'Share or save elsewhere'}
          </Text>
        </Pressable>

        <Pressable onPress={onClear} style={styles.linkButton}>
          <Text style={styles.linkText}>Start a new download</Text>
        </Pressable>
      </View>
    );
  }

  if (job.status === 'error') {
    return (
      <View style={[styles.card, styles.cardError]}>
        <View style={styles.headerRow}>
          <View style={[styles.iconCircle, styles.iconError]}>
            <Ionicons name="alert-circle-outline" size={22} color={colors.danger} />
          </View>
          <Text style={styles.heading}>Couldn't download that</Text>
        </View>
        <Text style={styles.errorText}>{job.error || 'Unknown error.'}</Text>
        <Pressable onPress={onClear} style={[styles.button, styles.ghost]}>
          <Text style={styles.ghostText}>Try another link</Text>
        </Pressable>
      </View>
    );
  }

  // cancelled
  return (
    <View style={styles.card}>
      <View style={styles.headerRow}>
        <View style={styles.iconCircle}>
          <Ionicons name="close-outline" size={22} color={colors.muted} />
        </View>
        <Text style={styles.heading}>Cancelled</Text>
      </View>
      <Pressable onPress={onClear} style={[styles.button, styles.ghost]}>
        <Text style={styles.ghostText}>Dismiss</Text>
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
    padding: spacing(4),
  },
  cardError: { borderColor: colors.dangerSoft },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing(3),
  },
  iconCircle: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  iconOk: { backgroundColor: 'rgba(166,227,161,0.12)' },
  iconError: { backgroundColor: 'rgba(243,139,168,0.12)' },
  heading: { color: colors.text, fontSize: 16, fontWeight: '700' },
  sub: { color: colors.muted, fontSize: 13, marginTop: 2 },
  percent: { color: colors.accent, fontSize: 18, fontWeight: '800' },
  track: {
    height: 10,
    borderRadius: radius.pill,
    backgroundColor: colors.surface,
    overflow: 'hidden',
    marginTop: spacing(4),
  },
  fill: { height: '100%', borderRadius: radius.pill, backgroundColor: colors.accent },
  stats: { color: colors.muted, fontSize: 12, marginTop: spacing(2.5) },
  errorText: { color: colors.danger, fontSize: 13, lineHeight: 19, marginTop: spacing(3) },
  button: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing(2),
    borderRadius: radius.md,
    paddingVertical: spacing(3.5),
    marginTop: spacing(3.5),
  },
  primary: { backgroundColor: colors.accent },
  primaryText: { color: colors.onAccent, fontSize: 15, fontWeight: '800' },
  ghost: { backgroundColor: colors.surface },
  ghostText: { color: colors.text, fontSize: 15, fontWeight: '600' },
  linkButton: { alignItems: 'center', paddingTop: spacing(3.5) },
  linkText: { color: colors.accent, fontSize: 13, fontWeight: '600' },
});
