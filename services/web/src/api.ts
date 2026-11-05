// The Backend API (services/backend): reads are open, changes need basic auth (D-031). The
// password stays in sessionStorage of this tab only, never in localStorage or the bundle.

export type Generation = {
  generation: number;
  candidate_version: string;
  promoted: boolean;
  previous_version: string | null;
  current_version: string | null;
  vs_native_pct_change: number | null;
  vs_native_ci_low: number | null;
  vs_native_ci_high: number | null;
  wait_ci_high: number;
  n_bad_cells: number;
  fqe_value: number | null;
  exam_discounted_return: number | null;
};

export type Kpi = {
  role: string;
  demand: string;
  n_runs: number;
  mean_wait_s: number;
  mean_travel_time_s: number;
  arrival_rate: number;
  n_teleports: number;
  mean_queue_ratio: number;
};

export type GenerationDetail = Generation & { kpi: Kpi[] };

export type Step = { name: string; phase: string; seconds: number | null };
export type Workflow = {
  name: string;
  generation: number | null;
  phase: string | null;
  started: string | null;
  finished: string | null;
  steps: Step[];
};

export type LightState = {
  tls_id: string;
  run_id: string;
  sim_time: number;
  link: "cloud" | "fallback" | "native";
  program: "rl" | "native";
  mode: string;
  model_version: string | null;
  queue_ratio: number;
};

export type Override = {
  tls_id: string;
  reason: string;
  until: string | null;
  until_sim_time: number | null;
};

// The streaming monitor (D-033, D-047): the latest closed one-minute window of each light, live or
// replayed with a region prefix r<n>- on its tls_id, and the jam alerts
export type Congestion = {
  tls_id: string;
  window_start: number;
  run_id: string;
  sim_window_start: number;
  level: number;
  colour: "green" | "yellow" | "red";
  replayed: boolean;
  n_points: number;
};

export type Alert = {
  tls_id: string;
  run_id: string;
  sim_window_start: number;
  level: number;
  replayed: boolean;
  created_at: string;
  override_at: string | null;
};

export type Live = {
  lights: LightState[];
  overrides: Override[];
  congestion: Congestion[];
  alerts: Alert[];
  at: string;
};

const REGION = /^r(\d+)-(.+)$/s; // intellilight_core.ids.split_region

// "live" for a light of Live, "r<n>" for replay region n, and the id of the light on the map
export function splitRegion(tlsId: string): [string, string] {
  const m = REGION.exec(tlsId);
  return m ? [`r${m[1]}`, m[2]] : ["live", tlsId];
}

export type MapGeometry = {
  bounds: [[number, number], [number, number]];
  lanes: { id: string; coords: [number, number][] }[];
  lights: { tls_id: string; lat: number; lon: number }[];
};

const AUTH_KEY = "intellilight-auth";

export function credentials(): string | null {
  try {
    return sessionStorage.getItem(AUTH_KEY);
  } catch {
    return null;
  }
}

export function login(user: string, password: string): void {
  try {
    sessionStorage.setItem(AUTH_KEY, btoa(`${user}:${password}`));
  } catch {
    // private window: the password is asked again on the next change
  }
}

export function logout(): void {
  try {
    sessionStorage.removeItem(AUTH_KEY);
  } catch {
    // nothing stored
  }
}

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export async function change<T>(method: "POST" | "DELETE", path: string, body?: unknown): Promise<T> {
  const auth = credentials();
  const r = await fetch(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(auth ? { Authorization: `Basic ${auth}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (r.status === 401) throw new Error("Sai mật khẩu hoặc chưa đăng nhập");
  if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export function liveSocket(onLive: (live: Live) => void): () => void {
  let ws: WebSocket | null = null;
  let stopped = false;
  const open = () => {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${scheme}://${location.host}/ws/live`);
    ws.onmessage = (e) => onLive(JSON.parse(e.data) as Live);
    ws.onclose = () => {
      if (!stopped) setTimeout(open, 2000); // the Backend restarted: try again
    };
  };
  open();
  return () => {
    stopped = true;
    ws?.close();
  };
}
