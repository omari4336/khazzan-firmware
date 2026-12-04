import { useState } from "react";
import { useTranslation } from "react-i18next";
import Icon from "./Icon";
import WaterTank,{validTankPercentage} from "./WaterTank";
import {batteryVoltage} from "../dataState";
import type { Alert, Device } from "../api";
import { fmtDateTime, fmtNum, fmtRelative } from "../format";

/** Geometric illustration only; fill uses API data, never a default demo percentage. */
export function TankGauge({pct,litres,capacity}:{pct:number|null;litres:number|null;capacity:number}){
 const {i18n}=useTranslation();const ar=i18n.language==="ar";const p=validTankPercentage(pct);
 return <div className="tank-visual"><div className="tank-illustration"><WaterTank percentage={p} language={i18n.language}/></div><div className="tank-value"><p>{ar?"مستوى الماء":"Water level"}</p><div className="fill-number">{p===null?"—":fmtNum(p)}{p!==null&&<span>%</span>}</div><div className="volume-chip"><Icon name="drop" size={29}/><strong>{litres!==null&&Number.isFinite(litres)?`${fmtNum(litres)} ${ar?"لتر":"L"}`:(ar?"الحجم غير متاح":"Volume unavailable")}</strong></div><p className="capacity-label">{capacity>0&&Number.isFinite(capacity)?`${ar?"من أصل":"of"} ${fmtNum(capacity)} ${ar?"لتر":"L"}`:(ar?"بانتظار إعداد الخزان":"Awaiting tank configuration")}</p></div></div>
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

export function BatteryBadge({mv}:{mv:number|null}){const {i18n}=useTranslation();const voltage=batteryVoltage(mv);if(voltage===null)return <span className="unknown-label">{i18n.language==="ar"?"غير متاح":"Unavailable"}</span>;return <span className="voltage-value" dir="ltr"><Icon name="battery" size={18}/>{voltage.toFixed(2)} V</span>}

export function DeviceRow({d}:{d:Device}){const {i18n}=useTranslation();const ar=i18n.language==="ar";return <article className="device-row"><span className="device-avatar"><Icon name="chip" size={26}/></span><div className="device-identity"><strong dir="ltr">{d.device_uid}</strong><small>{d.firmware_version??(ar?"إصدار البرنامج غير معروف":"Firmware version not reported")}</small></div><span className={`status-pill ${d.online===true?"info":d.online===false?"warning":"neutral"}`}><span className="status-dot"/>{d.online===true?(ar?"اتصال حديث":"Recent contact"):d.online===false?(ar?"اتصال متأخر":"Contact overdue"):(ar?"الاتصال غير معروف":"Contact unknown")}</span><div className="device-field"><small>{ar?"آخر اتصال":"Last contact"}</small><span>{fmtRelative(d.last_seen_at)}</span></div><div className="device-field"><small>Wi-Fi</small><span className="signal-value"><SignalBars rssi={d.last_rssi}/>{d.last_rssi!==null&&Number.isFinite(d.last_rssi)?<b dir="ltr">{d.last_rssi} dBm</b>:(ar?"غير متاح":"Unavailable")}</span></div><div className="device-field"><small>{ar?"جهد البطارية، آخر قيمة":"Battery voltage, last value"}</small><BatteryBadge mv={d.last_battery_mv}/></div></article>}

export function Spinner() {
  const { t } = useTranslation();
  return <div className="loading-state" role="status"><span className="loading-orbit"/><p>{t("common.loading")}</p><div className="skeleton-lines"><span/><span/><span/></div></div>;
}

export function ErrorBox({ msg, retry }: { msg: string; retry?: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="error-state" role="alert"><Icon name="wifi" size={22}/><div>
      {t("common.error")} <span className="opacity-60" dir="ltr">({msg})</span>
      {retry && <button className="ms-2 font-semibold underline" onClick={retry}>{t("common.retry")}</button>}
    </div></div>
  );
}
