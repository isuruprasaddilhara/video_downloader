// Small formatting helpers shared by the screens.

export function humanBytes(num: number | null | undefined): string {
  if (!num || num <= 0) return '--';
  const units = ['B', 'KB', 'MB', 'GB'];
  let value = num;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${value.toFixed(value >= 100 || i === 0 ? 0 : 1)} ${units[i]}`;
}

export function humanSpeed(num: number | null | undefined): string {
  return num && num > 0 ? `${humanBytes(num)}/s` : '--';
}

export function humanEta(seconds: number | null | undefined): string {
  if (seconds == null || seconds < 0 || !Number.isFinite(seconds)) return '--:--';
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export function humanDuration(seconds: number | null | undefined): string {
  if (seconds == null || seconds <= 0) return '';
  return humanEta(seconds);
}

/** Strip characters that other operating systems dislike in file names. */
export function safeFileName(name: string): string {
  const cleaned = name.replace(/[\\/:*?"<>|#%\u0000-\u001f]/g, '_').trim();
  const base = cleaned || 'video.mp4';
  if (base.length <= 120) return base;
  const dot = base.lastIndexOf('.');
  const ext = dot > 0 ? base.slice(dot) : '';
  return base.slice(0, Math.max(1, 120 - ext.length)) + ext;
}

export function mimeFor(filename: string): string {
  const ext = filename.toLowerCase().split('.').pop() || '';
  switch (ext) {
    case 'mp4':
    case 'm4v':
      return 'video/mp4';
    case 'mov':
      return 'video/quicktime';
    case 'webm':
      return 'video/webm';
    case 'mkv':
      return 'video/x-matroska';
    case 'm4a':
      return 'audio/mp4';
    case 'mp3':
      return 'audio/mpeg';
    case 'opus':
      return 'audio/opus';
    default:
      return 'application/octet-stream';
  }
}

export function errorMessage(err: unknown): string {
  if (err instanceof Error) return err.message;
  if (typeof err === 'string') return err;
  return 'Something went wrong.';
}
