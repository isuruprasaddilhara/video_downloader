import { Ionicons } from '@expo/vector-icons';
import Constants from 'expo-constants';
import * as Clipboard from 'expo-clipboard';
import * as FileSystem from 'expo-file-system/legacy';
import * as MediaLibrary from 'expo-media-library';
import * as Sharing from 'expo-sharing';
import { StatusBar } from 'expo-status-bar';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import { ApiClient } from './src/api';
import type { Job, Quality, ServerHealth, VideoInfo } from './src/api';
import { HistoryList } from './src/components/HistoryList';
import { ProgressCard } from './src/components/ProgressCard';
import { ServerSettingsModal } from './src/components/ServerSettingsModal';
import { VideoCard } from './src/components/VideoCard';
import { loadHistory, loadServer, saveHistory, saveServer } from './src/storage';
import type { HistoryItem } from './src/storage';
import { colors, radius, spacing } from './src/theme';
import { errorMessage, mimeFor, safeFileName } from './src/utils';

// During development Expo tells us the computer's LAN address, so the app can
// guess the backend URL without any manual setup.
const devHost = Constants.expoConfig?.hostUri?.split(':')[0];
export const DEFAULT_SERVER = devHost ? `http://${devHost}:8000` : 'http://localhost:8000';

type SavedFile = { fileId: string; filename: string };

function Home() {
  const [server, setServer] = useState(DEFAULT_SERVER);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [url, setUrl] = useState('');
  const [info, setInfo] = useState<VideoInfo | null>(null);
  const [quality, setQuality] = useState<Quality>('best');
  const [loadingInfo, setLoadingInfo] = useState(false);
  const [infoError, setInfoError] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [busyAction, setBusyAction] = useState<'save' | 'share' | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ text: string; kind: 'ok' | 'error' } | null>(null);
  const [serverHealth, setServerHealth] = useState<ServerHealth | null>(null);
  const [healthChecked, setHealthChecked] = useState(false);

  const recorded = useRef<Set<string>>(new Set());
  const api = useMemo(() => new ApiClient(server), [server]);

  // Restore the saved server address and download history.
  useEffect(() => {
    let alive = true;
    (async () => {
      const [storedServer, storedHistory] = await Promise.all([loadServer(), loadHistory()]);
      if (!alive) return;
      if (storedServer) setServer(storedServer);
      setHistory(storedHistory);
    })();
    return () => {
      alive = false;
    };
  }, []);

  // Probe the backend whenever the address changes.
  useEffect(() => {
    let alive = true;
    setHealthChecked(false);
    setServerHealth(null);
    api
      .health()
      .then((result) => {
        if (alive) {
          setServerHealth(result);
          setHealthChecked(true);
        }
      })
      .catch(() => {
        if (alive) setHealthChecked(true);
      });
    return () => {
      alive = false;
    };
  }, [api]);

  // Auto-dismiss banners.
  useEffect(() => {
    if (!banner) return;
    const timer = setTimeout(() => setBanner(null), 4500);
    return () => clearTimeout(timer);
  }, [banner]);

  // Poll a running job once a second until it settles.
  useEffect(() => {
    if (!job || job.id === 'pending') return;
    if (!['queued', 'downloading', 'processing'].includes(job.status)) return;

    let active = true;
    const poll = async () => {
      try {
        const next = await api.job(job.id);
        if (active) setJob(next);
      } catch {
        // A single failed poll is harmless; keep trying.
      }
    };
    const timer = setInterval(poll, 1000);
    void poll();
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [api, job?.id, job?.status]);

  // Save a finished download into the history list exactly once.
  useEffect(() => {
    if (!job || job.status !== 'done' || !job.file_id || !job.filename) return;
    if (recorded.current.has(job.id)) return;
    recorded.current.add(job.id);

    const item: HistoryItem = {
      jobId: job.id,
      title: job.title ?? job.filename,
      filename: job.filename,
      fileId: job.file_id,
      quality: (job.quality ?? 'best') as Quality,
      createdAt: Date.now(),
    };
    setHistory((prev) => {
      const next = [item, ...prev.filter((entry) => entry.fileId !== item.fileId)].slice(0, 40);
      void saveHistory(next);
      return next;
    });
  }, [job]);

  const handlePaste = useCallback(async () => {
    try {
      const text = (await Clipboard.getStringAsync()).trim();
      if (text) {
        setUrl(text);
        setInfoError(null);
      } else {
        setBanner({ kind: 'error', text: 'The clipboard is empty.' });
      }
    } catch {
      setBanner({ kind: 'error', text: 'Could not read the clipboard.' });
    }
  }, []);

  const fetchInfo = useCallback(async () => {
    const target = url.trim();
    if (!target) {
      setInfoError('Paste a video link first.');
      return;
    }
    if (!/^https?:\/\//i.test(target)) {
      setInfoError('The link must start with http:// or https://');
      return;
    }

    setLoadingInfo(true);
    setInfoError(null);
    setInfo(null);
    setJob(null);

    try {
      const data = await api.info(target);
      setInfo(data);
      setQuality('best');
    } catch (err) {
      setInfoError(errorMessage(err));
    } finally {
      setLoadingInfo(false);
    }
  }, [api, url]);

  const startDownload = useCallback(async () => {
    if (!info) return;
    setInfoError(null);

    const placeholder: Job = {
      id: 'pending',
      url: info.url,
      quality: quality === 'best' ? null : quality,
      status: 'queued',
      progress: 0,
      downloaded_bytes: 0,
      total_bytes: 0,
      speed: null,
      eta: null,
      title: info.title,
      filename: null,
      file_id: null,
      error: null,
    };
    setJob(placeholder);

    try {
      const { job_id } = await api.startDownload(info.url, quality);
      const created = await api.job(job_id);
      setJob(created);
    } catch (err) {
      setJob({ ...placeholder, status: 'error', error: errorMessage(err) });
    }
  }, [api, info, quality]);

  const cancelJob = useCallback(async () => {
    if (!job || job.id === 'pending') return;
    try {
      await api.cancel(job.id);
    } catch {
      // The poll will surface the real state.
    }
  }, [api, job]);

  const downloadToCache = useCallback(
    async ({ fileId, filename }: SavedFile): Promise<string> => {
      const dir = FileSystem.cacheDirectory;
      if (!dir) throw new Error('This device has no cache directory.');
      const target = `${dir}${Date.now()}-${safeFileName(filename)}`;
      const result = await FileSystem.downloadAsync(api.fileUrl(fileId), target);
      if (result.status !== 200) {
        throw new Error(`The server returned HTTP ${result.status}.`);
      }
      return result.uri;
    },
    [api],
  );

  const saveToGallery = useCallback(
    async (file: SavedFile) => {
      if (Platform.OS === 'web') {
        throw new Error('Saving to the gallery is available on Android and iOS.');
      }
      const permission = await MediaLibrary.requestPermissionsAsync(true);
      if (!permission.granted) {
        throw new Error('Photo library permission is needed to save the video.');
      }
      const localUri = await downloadToCache(file);
      await MediaLibrary.saveToLibraryAsync(localUri);
      setBanner({ kind: 'ok', text: 'Saved to your gallery.' });
    },
    [downloadToCache],
  );

  const shareFile = useCallback(
    async (file: SavedFile) => {
      if (!(await Sharing.isAvailableAsync())) {
        throw new Error('Sharing is not available on this device.');
      }
      const localUri = await downloadToCache(file);
      await Sharing.shareAsync(localUri, {
        mimeType: mimeFor(file.filename),
        dialogTitle: 'Save or share your video',
      });
    },
    [downloadToCache],
  );

  const handleSaveJob = useCallback(async () => {
    if (!job?.file_id || !job.filename) return;
    setBusyAction('save');
    try {
      await saveToGallery({ fileId: job.file_id, filename: job.filename });
    } catch (err) {
      setBanner({ kind: 'error', text: errorMessage(err) });
    } finally {
      setBusyAction(null);
    }
  }, [job, saveToGallery]);

  const handleShareJob = useCallback(async () => {
    if (!job?.file_id || !job.filename) return;
    setBusyAction('share');
    try {
      await shareFile({ fileId: job.file_id, filename: job.filename });
    } catch (err) {
      setBanner({ kind: 'error', text: errorMessage(err) });
    } finally {
      setBusyAction(null);
    }
  }, [job, shareFile]);

  const handleHistorySave = useCallback(
    async (item: HistoryItem) => {
      setBusyId(item.jobId);
      try {
        await saveToGallery({ fileId: item.fileId, filename: item.filename });
      } catch (err) {
        setBanner({ kind: 'error', text: errorMessage(err) });
      } finally {
        setBusyId(null);
      }
    },
    [saveToGallery],
  );

  const handleHistoryShare = useCallback(
    async (item: HistoryItem) => {
      setBusyId(item.jobId);
      try {
        await shareFile({ fileId: item.fileId, filename: item.filename });
      } catch (err) {
        setBanner({ kind: 'error', text: errorMessage(err) });
      } finally {
        setBusyId(null);
      }
    },
    [shareFile],
  );

  const clearHistory = useCallback(async () => {
    setHistory([]);
    await saveHistory([]);
  }, []);

  const handleSaveServer = useCallback(async (value: string) => {
    setServer(value);
    setSettingsOpen(false);
    setInfo(null);
    setJob(null);
    setInfoError(null);
    await saveServer(value);
  }, []);

  const statusColor = serverHealth?.ok
    ? colors.ok
    : healthChecked
      ? colors.danger
      : colors.warn;

  const statusText = serverHealth?.ok
    ? `Server ready${serverHealth.ffmpeg ? ' · ffmpeg on' : ' · no ffmpeg'}`
    : healthChecked
      ? `Server offline · ${server}`
      : 'Checking server…';

  return (
    <SafeAreaView style={styles.root} edges={['top', 'bottom']}>
      <ScrollView
        contentContainerStyle={styles.scroll}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        <View style={styles.headerRow}>
          <View style={{ flex: 1 }}>
            <Text style={styles.title}>Video Downloader</Text>
            <Text style={styles.subtitle}>Paste a link. We handle the rest.</Text>
          </View>
          <Pressable
            onPress={() => setSettingsOpen(true)}
            hitSlop={10}
            style={styles.settingsButton}
          >
            <Ionicons name="settings-outline" size={21} color={colors.text} />
          </Pressable>
        </View>

        <Pressable onPress={() => setSettingsOpen(true)} style={styles.statusPill}>
          <View style={[styles.dot, { backgroundColor: statusColor }]} />
          <Text style={styles.statusText} numberOfLines={1}>
            {statusText}
          </Text>
        </Pressable>

        {banner ? (
          <View
            style={[
              styles.banner,
              banner.kind === 'ok' ? styles.bannerOk : styles.bannerError,
            ]}
          >
            <Text style={styles.bannerText}>{banner.text}</Text>
          </View>
        ) : null}

        <Text style={styles.label}>Video link</Text>
        <View style={styles.inputRow}>
          <TextInput
            value={url}
            onChangeText={setUrl}
            onSubmitEditing={fetchInfo}
            placeholder="https://..."
            placeholderTextColor={colors.muted}
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="url"
            returnKeyType="go"
            style={styles.input}
          />
          <Pressable onPress={handlePaste} hitSlop={8} style={styles.iconSquare}>
            <Ionicons name="clipboard-outline" size={20} color={colors.text} />
          </Pressable>
        </View>

        <Pressable
          onPress={fetchInfo}
          disabled={loadingInfo}
          style={({ pressed }) => [
            styles.fetchButton,
            (pressed || loadingInfo) && { opacity: 0.85 },
          ]}
        >
          {loadingInfo ? (
            <ActivityIndicator color={colors.onAccent} />
          ) : (
            <Ionicons name="search-outline" size={19} color={colors.onAccent} />
          )}
          <Text style={styles.fetchText}>{loadingInfo ? 'Fetching…' : 'Get video'}</Text>
        </Pressable>

        {infoError ? <Text style={styles.errorText}>{infoError}</Text> : null}

        {job ? (
          <View style={styles.section}>
            <ProgressCard
              job={job}
              busyAction={busyAction}
              onCancel={cancelJob}
              onClear={() => setJob(null)}
              onSave={handleSaveJob}
              onShare={handleShareJob}
            />
          </View>
        ) : info ? (
          <View style={styles.section}>
            <VideoCard
              info={info}
              quality={quality}
              onQualityChange={setQuality}
              onDownload={startDownload}
              downloading={loadingInfo}
            />
          </View>
        ) : null}

        <HistoryList
          items={history}
          busyId={busyId}
          onSave={handleHistorySave}
          onShare={handleHistoryShare}
          onClear={clearHistory}
        />

        <Text style={styles.footer}>
          Works with YouTube, TikTok, Instagram, X, Facebook and many other sites. Please
          respect each platform's terms and download only content you have the right to keep.
        </Text>
      </ScrollView>

      <ServerSettingsModal
        visible={settingsOpen}
        value={server}
        defaultServer={DEFAULT_SERVER}
        onClose={() => setSettingsOpen(false)}
        onSave={handleSaveServer}
      />
    </SafeAreaView>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <StatusBar style="light" />
      <Home />
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  scroll: {
    paddingHorizontal: spacing(5),
    paddingTop: spacing(4),
    paddingBottom: spacing(10),
  },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing(3),
  },
  title: { color: colors.text, fontSize: 24, fontWeight: '800', letterSpacing: -0.3 },
  subtitle: { color: colors.muted, fontSize: 13, marginTop: 2 },
  settingsButton: {
    width: 42,
    height: 42,
    borderRadius: radius.md,
    backgroundColor: colors.surfaceAlt,
    borderWidth: 1,
    borderColor: colors.borderSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  statusPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing(2),
    alignSelf: 'flex-start',
    backgroundColor: colors.surfaceAlt,
    borderWidth: 1,
    borderColor: colors.borderSoft,
    borderRadius: radius.pill,
    paddingHorizontal: spacing(3),
    paddingVertical: spacing(1.5),
    marginTop: spacing(4),
  },
  dot: { width: 8, height: 8, borderRadius: 4 },
  statusText: { color: colors.muted, fontSize: 12, flexShrink: 1 },
  banner: {
    borderRadius: radius.md,
    paddingHorizontal: spacing(3.5),
    paddingVertical: spacing(3),
    marginTop: spacing(4),
    borderWidth: 1,
  },
  bannerOk: { backgroundColor: 'rgba(166,227,161,0.10)', borderColor: 'rgba(166,227,161,0.35)' },
  bannerError: { backgroundColor: colors.dangerSoft, borderColor: 'rgba(243,139,168,0.35)' },
  bannerText: { color: colors.text, fontSize: 13 },
  label: {
    color: colors.text,
    fontSize: 13,
    fontWeight: '700',
    marginTop: spacing(6),
    marginBottom: spacing(2),
  },
  inputRow: { flexDirection: 'row', gap: spacing(2.5) },
  input: {
    flex: 1,
    backgroundColor: colors.surfaceAlt,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.md,
    color: colors.text,
    fontSize: 15,
    paddingHorizontal: spacing(3.5),
    paddingVertical: spacing(3),
  },
  iconSquare: {
    width: 48,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
  },
  fetchButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing(2),
    backgroundColor: colors.accent,
    borderRadius: radius.md,
    paddingVertical: spacing(3.5),
    marginTop: spacing(3.5),
  },
  fetchText: { color: colors.onAccent, fontSize: 16, fontWeight: '800' },
  errorText: { color: colors.danger, fontSize: 13, marginTop: spacing(3), lineHeight: 19 },
  section: { marginTop: spacing(5) },
  footer: {
    color: colors.muted,
    fontSize: 11,
    lineHeight: 17,
    marginTop: spacing(8),
    textAlign: 'center',
  },
});
