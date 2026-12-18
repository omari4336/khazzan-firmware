import {resolveApiUrl} from "./dataState";
// Typed client for the Khazzan backend (/api is proxied to FastAPI by Vite).

export type Lang = "ar" | "en";

export interface User { role?: "user"|"admin"; id: number; email: string; name: string; language: Lang; created_at: string }
export interface Household { id: number; name: string; people_count: number; city: string | null }
export interface TankGroup {
  id: number; household_id: number; name: string; n_tanks: number; capacity_l_each: number;
  height_mm: number; sensor_gap_mm: number; total_capacity_l: number; litres_per_mm: number;
}
export interface TankGroupSummary extends TankGroup { household_name: string }
export type DeviceState = "online" | "sleeping" | "offline";
export interface Device {
  id: number; tank_group_id: number; device_uid: string; link_type: string; firmware_version: string | null;
  last_seen_at: string | null; last_rssi: number | null; last_battery_mv: number | null; online?: boolean;
  /** online = just sent; sleeping = deep sleep, next contact due by expected_by; offline = overdue (server rule). */
  status?: DeviceState; expected_by?: string | null;
}
export interface DeviceCreated extends Device { device_token: string }
export interface Prediction {
  id: number; created_at: string; hours_to_empty: number | null; runs_out_before_supply: boolean | null;
  model_name: string; next_supply_at: string | null; empty_at: string | null;
}
export interface Alert {
  id: number; tank_group_id: number; type: string; severity: "info" | "warning" | "critical";
  message_ar: string; message_en: string; created_at: string; resolved_at: string | null;
  details: Record<string, unknown> | null;
}
export interface Status {
  tank_group: TankGroup; household: Household;
  latest: { ts: string; level_mm: number; volume_l: number; fill_pct: number } | null;
  prediction: Prediction | null; next_supply_at: string | null; supply_ongoing: boolean;
  devices: Device[]; open_alerts: Alert[];
}
export interface ReadingPoint { ts: string; level_mm: number; volume_l: number; fill_pct: number }
export interface Readings { resolution: "raw" | "hourly"; start: string; end: string; points: ReadingPoint[] }
export interface SupplyEvent { id: number; start_ts: string; end_ts: string | null; source: string }
export interface DeviceStats {
  device_id: number; device_uid: string; link_type: string; tank_group_id: number; days: number;
  reading_count: number; interval_s: number | null; expected_count: number | null; delivery_rate: number | null;
  gaps: number; missing_minutes: number; outages: number; late_readings: number;
  delay_median_s: number | null; delay_p95_s: number | null; delay_max_s: number | null;
}
export type MetricRow = Record<string, string | number | null>;
export interface ModelMetrics { available: string[]; tables: Record<string, MetricRow[]> }

export function apiUrl(path:string):string{return resolveApiUrl(path,import.meta.env.VITE_API_BASE_URL??"",import.meta.env.DEV);}
const TOKEN_KEY = "khazzan.token";

export function getToken(): string | null {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
}
export function setToken(t: string | null) {
  try { if (t) localStorage.setItem(TOKEN_KEY, t); else localStorage.removeItem(TOKEN_KEY); } catch { /* private mode */ }
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(apiUrl(path), {
    method: opts.method ?? "GET", headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("khazzan:logout"));
  }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: {msg?: string}) => d.msg ?? "Invalid request").join("; ") : "Request failed";
    } catch { /* not json */ }
    throw new ApiError(res.status, msg);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}
