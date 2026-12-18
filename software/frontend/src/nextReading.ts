import { readingState, type LatestReading } from "./dataState";

// Field V1 nominal wake interval. expected_by includes grace and is not a sample time.
const cycle = 600_000;

export function nextEstimate(reading: LatestReading | null, now: number, deviceCount: number) {
  if (deviceCount !== 1 || !reading || readingState(reading, now) === "invalid") return null;
  const ts = Date.parse(reading.ts);
  if (ts > now) return null;
  const seconds = Math.ceil((ts + cycle - now) / 1000);
  if (seconds <= 0) return "due";
  return [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2, "0")).join(":");
}

export type Watch =
  | { phase: "idle" }
  | { phase: "waiting"; after: number }
  | { phase: "received"; ts: string };

export function startWatch(latest: LatestReading | null, now: number): Watch {
  const baseline = latest ? Date.parse(latest.ts) : NaN;
  return { phase: "waiting", after: Number.isFinite(baseline) && baseline <= now + 60000
    ? Math.max(now, baseline) : now };
}

export function observe(watch: Watch, latest: LatestReading | null, now: number): Watch {
  if (watch.phase !== "waiting" || !latest || readingState(latest, now) !== "ready") return watch;
  const measured = Date.parse(latest.ts);
  if (measured <= watch.after || measured > now) return watch;
  return { phase: "received", ts: latest.ts };
}
