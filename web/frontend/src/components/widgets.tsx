import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { Alert, Device } from "../api";
import { fmtDateTime, fmtNum, fmtRelative } from "../format";

/** Vertical tank with the fill level, percentage and litres. */
export function TankGauge({ pct, litres, capacity }: { pct: number | null; litres: number | null; capacity: number }) {
  const { t } = useTranslation();
  const p = pct === null ? 0 : Math.max(0, Math.min(100, pct));
  const color = pct === null ? "#cbd5e1" : p < 15 ? "#ef4444" : p < 35 ? "#f59e0b" : "#0891b2";
  const h = 150, top = 10, w = 96;
  const y = top + h * (1 - p / 100);
  return (
    <div className="flex items-center gap-5">
      <svg viewBox="0 0 116 176" className="h-44 w-28 shrink-0" role="img" aria-label={`${fmtNum(p)}%`}>
        <defs>
          <clipPath id="tank-clip"><rect x="10" y={top} width={w} height={h} rx="14" /></clipPath>
        </defs>
        <rect x="10" y={top} width={w} height={h} rx="14" fill="#f8fafc" stroke="#94a3b8" strokeWidth="3" />
        <g clipPath="url(#tank-clip)">
          <rect x="10" y={y} width={w} height={top + h - y} fill={color} opacity="0.85">
            <animate attributeName="y" from={top + h} to={y} dur="0.8s" fill="freeze" />
          </rect>
          <path d={`M10 ${y} q12 -5 24 0 t24 0 t24 0 t24 0 v6 h-96z`} fill="#fff" opacity="0.35" />
        </g>
        {[25, 50, 75].map((m) => (
          <line key={m} x1="10" x2="22" y1={top + h * (1 - m / 100)} y2={top + h * (1 - m / 100)} stroke="#94a3b8" />
        ))}
      </svg>
      <div>
        <div className="text-5xl font-bold tabular-nums" style={{ color }}>
          {pct === null ? "–" : `${fmtNum(p)}%`}
        </div>
        <div className="mt-1 text-lg font-semibold text-slate-700">
          {litres === null ? "–" : `${fmtNum(litres)} ${t("common.litres")}`}
        </div>
        <div className="text-sm text-slate-500">{t("dash.ofCapacity", { cap: fmtNum(capacity) })}</div>
      </div>
    </div>
  );
}

const SEV_STYLE: Record<string, string> = {
  critical: "border-red-300 bg-red-50",
  warning: "border-amber-300 bg-amber-50",
  info: "border-sky-300 bg-sky-50",
};
const SEV_BADGE: Record<string, string> = {
  critical: "bg-red-600 text-white",
  warning: "bg-amber-500 text-white",
  info: "bg-sky-600 text-white",
};
const TYPE_ICON: Record<string, string> = {
  low_water: "🚱", leak_suspected: "💧", overflow: "🌊", device_offline: "📡", low_battery: "🔋",
};

export function AlertItem({ alert, onResolve, groupName }: {
  alert: Alert; onResolve?: (a: Alert) => Promise<void> | void; groupName?: string;
}) {
  const { t, i18n } = useTranslation();
  const [busy, setBusy] = useState(false);
  const resolved = !!alert.resolved_at;
  return (
    <div className={`rounded-xl border p-3 ${resolved ? "border-slate-200 bg-white opacity-75" : SEV_STYLE[alert.severity]}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xl" aria-hidden>{TYPE_ICON[alert.type] ?? "⚠️"}</span>
        <span className="font-semibold">{t(`alerts.types.${alert.type}`)}</span>
        <span className={`rounded-full px-2 py-0.5 text-xs ${resolved ? "bg-slate-200 text-slate-600" : SEV_BADGE[alert.severity]}`}>
          {resolved ? t("alerts.resolved") : t(`alerts.severity.${alert.severity}`)}
        </span>
        {groupName && <span className="text-xs text-slate-500">· {groupName}</span>}
        <span className="ms-auto text-xs text-slate-500">{fmtDateTime(alert.created_at)}</span>
      </div>
      <p className="mt-2 text-sm leading-relaxed text-slate-700">
        {i18n.language === "en" ? alert.message_en : alert.message_ar}
      </p>
      <div className="mt-2 flex items-center gap-2">
        {resolved && <span className="text-xs text-slate-500">{t("alerts.resolvedAt")}: {fmtDateTime(alert.resolved_at)}</span>}
        {!resolved && onResolve && (
          <button className="btn-ghost ms-auto px-3 py-1 text-xs" disabled={busy}
            onClick={async () => { setBusy(true); try { await onResolve(alert); } finally { setBusy(false); } }}>
            ✓ {t("alerts.resolve")}
          </button>
        )}
      </div>
    </div>
  );
}

export function SignalBars({ rssi }: { rssi: number | null }) {
  const bars = rssi === null ? 0 : rssi >= -55 ? 4 : rssi >= -65 ? 3 : rssi >= -75 ? 2 : rssi >= -85 ? 1 : 0;
  return (
    <span className="inline-flex items-end gap-0.5" title={rssi === null ? "" : `${rssi} dBm`} dir="ltr">
      {[1, 2, 3, 4].map((b) => (
        <span key={b} className={`w-1.5 rounded-sm ${b <= bars ? "bg-brand-600" : "bg-slate-300"}`} style={{ height: 4 + b * 3 }} />
      ))}
    </span>
  );
}

export function BatteryBadge({ mv }: { mv: number | null }) {
  if (mv === null) return <span className="text-slate-400">–</span>;
  // 1-cell Li-ion: ~3.3 V empty, ~4.2 V full
  const pct = Math.max(0, Math.min(100, ((mv - 3300) / 900) * 100));
  const low = mv < 3400;
  return (
    <span className={`inline-flex items-center gap-1 ${low ? "font-semibold text-red-600" : "text-slate-700"}`} dir="ltr">
      <span className="relative inline-block h-3 w-6 rounded-sm border border-current">
        <span className={`absolute inset-y-0 left-0 ${low ? "bg-red-500" : "bg-emerald-500"}`} style={{ width: `${pct}%` }} />
      </span>
      {(mv / 1000).toFixed(2)} V
    </span>
  );
}

export function DeviceRow({ d }: { d: Device }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl bg-slate-50 p-3 text-sm">
      <span className="font-mono font-semibold" dir="ltr">{d.device_uid}</span>
      <span className={`rounded-full px-2 py-0.5 text-xs ${d.online ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-700"}`}>
        {d.online ? t("dash.online") : t("dash.offline")}
      </span>
      <span className="text-slate-600">{t("dash.lastSeen")}: {fmtRelative(d.last_seen_at)}</span>
      <span className="flex items-center gap-1 text-slate-600">{t("dash.signal")}: <SignalBars rssi={d.last_rssi} />
        {d.last_rssi !== null && <span className="text-xs" dir="ltr">{d.last_rssi} dBm</span>}</span>
      <span className="flex items-center gap-1 text-slate-600">{t("dash.battery")}: <BatteryBadge mv={d.last_battery_mv} /></span>
    </div>
  );
}

export function Spinner() {
  const { t } = useTranslation();
  return <div className="py-10 text-center text-slate-500">{t("common.loading")}</div>;
}

export function ErrorBox({ msg, retry }: { msg: string; retry?: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="rounded-xl bg-red-50 p-4 text-sm text-red-700">
      {t("common.error")} <span className="opacity-60" dir="ltr">({msg})</span>
      {retry && <button className="ms-2 font-semibold underline" onClick={retry}>{t("common.retry")}</button>}
    </div>
  );
}
