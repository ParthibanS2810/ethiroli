export interface VoiceItem {
  id: string;
  name: string;
  lang: string;
  age?: number | null;
  age_group?: string | null;
  gender?: string | null;
  description?: string | null;
  sample?: boolean;
  has_reference: boolean;
  created_at?: number;
}

export interface ModelStatusItem {
  name: string;
  label: string;
  status: string;
  license_tier: "permissive" | "non_commercial" | "copyleft";
  license_name: string;
  supports_design: boolean;
  languages: string[];
}

export interface EngineHealth {
  status: string;
  engine: {
    name: string;
    version: string;
    python: string;
    device: { backend: string; vram_gb: number; vendor: string };
    ram_gb: number | null;
    languages: string[];
    models: ModelStatusItem[];
  };
}

export class EthiroliClient {
  constructor(
    public baseUrl: string = "http://127.0.0.1:8765",
    public token: string = ""
  ) {}

  private headers(): HeadersInit {
    const h: Record<string, string> = { "Content-Type": "application/json" };
    if (this.token.trim()) {
      h["Authorization"] = `Bearer ${this.token.trim()}`;
    }
    return h;
  }

  async health(): Promise<EngineHealth> {
    const res = await fetch(`${this.baseUrl}/health`, { headers: this.headers() });
    if (!res.ok) throw new Error(`Engine offline (${res.status})`);
    return res.json();
  }

  async rpc<T = unknown>(method: string, params: Record<string, unknown> = {}): Promise<T> {
    const res = await fetch(`${this.baseUrl}/rpc`, {
      method: "POST",
      headers: this.headers(),
      body: JSON.stringify({ method, params }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data?.error?.message ?? `RPC ${method} failed (${res.status})`);
    }
    return data.result as T;
  }

  async uploadFile(file: Blob, name: string): Promise<{ path: string; bytes: number }> {
    const headers: Record<string, string> = {};
    if (this.token.trim()) {
      headers["Authorization"] = `Bearer ${this.token.trim()}`;
    }
    const res = await fetch(`${this.baseUrl}/files?name=${encodeURIComponent(name)}`, {
      method: "POST",
      headers,
      body: file,
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data?.error?.message ?? `Upload failed (${res.status})`);
    }
    return data as { path: string; bytes: number };
  }

  subscribeEvents(onEvent: (name: string, payload: unknown) => void): () => void {
    const url = `${this.baseUrl}/events?replay=true`;
    const es = new EventSource(url);
    const events = ["ready", "models", "tts.chunk", "tts.done", "job.error", "engine.exited"];
    for (const ev of events) {
      es.addEventListener(ev, (e: MessageEvent) => {
        try {
          onEvent(ev, JSON.parse(e.data));
        } catch {
          onEvent(ev, e.data);
        }
      });
    }
    return () => es.close();
  }
}
