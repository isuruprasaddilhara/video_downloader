import { Ionicons } from '@expo/vector-icons';
import React, { useEffect, useState } from 'react';
import {
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { colors, radius, spacing } from '../theme';

type Props = {
  visible: boolean;
  value: string;
  defaultServer: string;
  onClose: () => void;
  onSave: (value: string) => void;
};

export function ServerSettingsModal({
  visible,
  value,
  defaultServer,
  onClose,
  onSave,
}: Props) {
  const [draft, setDraft] = useState(value);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (visible) {
      setDraft(value);
      setError(null);
    }
  }, [visible, value]);

  const submit = () => {
    const trimmed = draft.trim().replace(/\/+$/, '');
    if (!/^https?:\/\/.+/i.test(trimmed)) {
      setError('Enter a full address, e.g. http://192.168.1.20:8000');
      return;
    }
    onSave(trimmed);
  };

  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        style={styles.backdrop}
      >
        <Pressable style={styles.backdropFill} onPress={onClose} />
        <View style={styles.sheet}>
          <View style={styles.handle} />
          <Text style={styles.title}>Server settings</Text>
          <Text style={styles.body}>
            The video extraction runs on a small server on your computer. Start it,
            then enter the address shown there. Your phone must be on the same Wi-Fi.
          </Text>

          <Text style={styles.label}>Server address</Text>
          <TextInput
            value={draft}
            onChangeText={setDraft}
            placeholder="http://192.168.1.20:8000"
            placeholderTextColor={colors.muted}
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="url"
            style={styles.input}
          />
          {error ? <Text style={styles.error}>{error}</Text> : null}

          <Pressable
            onPress={() => {
              setDraft(defaultServer);
              setError(null);
            }}
            style={styles.detectedRow}
          >
            <Ionicons name="sparkles-outline" size={16} color={colors.accent} />
            <Text style={styles.detectedText}>
              Detected on this network: {defaultServer}
            </Text>
          </Pressable>

          <View style={styles.actions}>
            <Pressable onPress={onClose} style={[styles.button, styles.ghost]}>
              <Text style={styles.ghostText}>Cancel</Text>
            </Pressable>
            <Pressable onPress={submit} style={[styles.button, styles.primary]}>
              <Text style={styles.primaryText}>Save</Text>
            </Pressable>
          </View>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, justifyContent: 'flex-end' },
  backdropFill: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    backgroundColor: 'rgba(0,0,0,0.6)',
  },
  sheet: {
    backgroundColor: colors.bg,
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    paddingHorizontal: spacing(5),
    paddingTop: spacing(2),
    paddingBottom: spacing(8),
    borderTopWidth: 1,
    borderColor: colors.borderSoft,
  },
  handle: {
    alignSelf: 'center',
    width: 44,
    height: 5,
    borderRadius: 999,
    backgroundColor: colors.border,
    marginBottom: spacing(4),
  },
  title: { color: colors.text, fontSize: 20, fontWeight: '700' },
  body: {
    color: colors.muted,
    fontSize: 13,
    lineHeight: 19,
    marginTop: spacing(2),
    marginBottom: spacing(5),
  },
  label: {
    color: colors.text,
    fontSize: 13,
    fontWeight: '600',
    marginBottom: spacing(2),
  },
  input: {
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    color: colors.text,
    fontSize: 15,
    paddingHorizontal: spacing(3.5),
    paddingVertical: spacing(3),
  },
  error: { color: colors.danger, fontSize: 12, marginTop: spacing(2) },
  detectedRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing(2),
    marginTop: spacing(4),
  },
  detectedText: { color: colors.accent, fontSize: 12, flexShrink: 1 },
  actions: {
    flexDirection: 'row',
    gap: spacing(3),
    marginTop: spacing(6),
  },
  button: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: spacing(3.5),
    borderRadius: radius.md,
  },
  ghost: { backgroundColor: colors.surface },
  ghostText: { color: colors.text, fontSize: 15, fontWeight: '600' },
  primary: { backgroundColor: colors.accent },
  primaryText: { color: colors.onAccent, fontSize: 15, fontWeight: '700' },
});
