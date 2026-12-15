import AsyncStorage from '@react-native-async-storage/async-storage';
import type { Quality } from './api';

const SERVER_KEY = 'vd.server.v1';
const HISTORY_KEY = 'vd.history.v1';
const MAX_HISTORY = 40;

export type HistoryItem = {
  jobId: string;
  title: string;
  filename: string;
  fileId: string;
  quality: Quality;
  createdAt: number;
};

export async function loadServer(): Promise<string | null> {
  try {
    return await AsyncStorage.getItem(SERVER_KEY);
  } catch {
    return null;
  }
}

export async function saveServer(value: string): Promise<void> {
  try {
    await AsyncStorage.setItem(SERVER_KEY, value);
  } catch {
    // Storage is a convenience here; failures must not break the app.
  }
}

export async function loadHistory(): Promise<HistoryItem[]> {
  try {
    const raw = await AsyncStorage.getItem(HISTORY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is HistoryItem =>
        !!item && typeof item.fileId === 'string' && typeof item.filename === 'string',
    );
  } catch {
    return [];
  }
}

export async function saveHistory(items: HistoryItem[]): Promise<void> {
  try {
    await AsyncStorage.setItem(HISTORY_KEY, JSON.stringify(items.slice(0, MAX_HISTORY)));
  } catch {
    // Ignore: history is best-effort.
  }
}
