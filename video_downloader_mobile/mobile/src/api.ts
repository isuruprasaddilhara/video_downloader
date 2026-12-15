// Typed client for the FastAPI backend in ../server.

export type Quality = 'best' | 'audio' | number;

export type VideoInfo = {
  url: string;
  title: string;
  uploader: string;
  duration: number | null;
  thumbnail: string | null;
  webpage_url: string;
  extractor: string;
  heights: number[];
  has_audio: boolean;
};

export type JobStatus =
  | 'queued'
  | 'downloading'
  | 'processing'
  | 'done'
  | 'error'
  | 'cancelled';

export type Job = {
  id: string;
  url: string;
  quality: Quality | null;
  status: JobStatus;
  progress: number;
  downloaded_bytes: number;
  total_bytes: number;
  speed: number | null;
  eta: number | null;
  title: string | null;
  filename: string | null;
  file_id: string | null;
  error: string | null;
  message?: string | null;
};

export type ServerHealth = {
  ok: boolean;
  yt_dlp: string;
  ffmpeg: boolean;
  js_runtimes?: string[];
};

export class ApiClient {
  readonly base: string;

  constructor(base: string) {
    this.base = base.trim().replace(/\/+$/, '');
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`${this.base}${path}`, {
        ...init,
        headers: {
          'Content-Type': 'application/json',
          ...(init?.headers || {}),
        },
      });
    } catch {
      throw new Error(
        `Can't reach the server at ${this.base}. Make sure the backend is running and your phone is on the same Wi-Fi.`,
      );
    }

    const text = await response.text();
    let body: unknown = null;
    if (text) {
      try {
        body = JSON.parse(text);
      } catch {
        body = text;
      }
    }

    if (!response.ok) {
      let detail = `Request failed (HTTP ${response.status}).`;
      if (body && typeof body === 'object' && 'detail' in body) {
        detail = String((body as { detail: unknown }).detail);
      } else if (typeof body === 'string' && body.trim()) {
        detail = body;
      }
      throw new Error(detail);
    }

    return body as T;
  }

  health(): Promise<ServerHealth> {
    return this.request<ServerHealth>('/api/health');
  }

  info(url: string): Promise<VideoInfo> {
    return this.request<VideoInfo>('/api/info', {
      method: 'POST',
      body: JSON.stringify({ url }),
    });
  }

  startDownload(url: string, quality: Quality): Promise<{ job_id: string }> {
    return this.request<{ job_id: string }>('/api/download', {
      method: 'POST',
      body: JSON.stringify({ url, quality: quality === 'best' ? null : quality }),
    });
  }

  job(id: string): Promise<Job> {
    return this.request<Job>(`/api/jobs/${id}`);
  }

  cancel(id: string): Promise<{ ok: boolean }> {
    return this.request<{ ok: boolean }>(`/api/jobs/${id}/cancel`, { method: 'POST' });
  }

  fileUrl(fileId: string): string {
    return `${this.base}/api/files/${fileId}`;
  }
}
