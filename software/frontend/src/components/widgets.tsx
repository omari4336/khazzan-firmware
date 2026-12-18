import { useState } from "react";
import { useTranslation } from "react-i18next";
import Icon,{type IconName} from "./Icon";
import WaterGauge from "./WaterGauge";
import {validTankPercentage} from "./WaterTank";
import {batteryVoltage} from "../dataState";
import type { Alert, Device, DeviceState } from "../api";
import { fmtDateTime, fmtNum, fmtRelative } from "../format";

/** Overview hero: fill uses API data only, never a default demo percentage. */
export function TankGauge({pct,litres,capacity}:{pct:number|null;litres:number|null;capacity:number}){
 const {i18n}=useTranslation();const ar=i18n.language==="ar";const p=validTankPercentage(pct);const hasLitres=litres!==null&&Number.isFinite(litres);
 return <div className="tank-visual"><WaterGauge pct={p} caption={ar?"مستوى الماء":"Water level"}/><div className="tank-value"><p className="tank-kicker">{ar?"الماء المتوفر":"Water available"}</p><div className="volume-figure">{hasLitres?<><strong>{fmtNum(litres)}</strong><span>{ar?"لتر":"L"}</span></>:<strong className="is-muted">{ar?"الحجم غير متاح":"Volume unavailable"}</strong>}</div><p className="capacity-label">{capacity>0&&Number.isFinite(capacity)?`${ar?"من أصل":"of"} ${fmtNum(capacity)} ${ar?"لتر":"L"}`:(ar?"بانتظار إعداد الخزان":"Awaiting tank configuration")}</p>{p!==null&&<div className="capacity-bar" aria-hidden="true"><span style={{width:`${p}%`}}/></div>}</div></div>
}

const TYPE_ICON: Record<string, IconName> = {
  rapid_drop: "drop", low_water: "drop", leak_suspected: "drop", overflow: "tank", device_offline: "wifi", low_battery: "battery",
};

export function AlertItem({ alert, onResolve, groupName }: {
  alert: Alert; onResolve?: (a: Alert) => Promise<void> | void; groupName?: string;
}) {
  const { t, i18n } = useTranslation();
  const [busy, setBusy] = useState(false);
  const resolved = !!alert.resolved_at;
  return (
    <article className={`alert-item sev-${alert.severity}${resolved ? " is-resolved" : ""}`}>
      <span className="alert-icon"><Icon name={TYPE_ICON[alert.type] ?? "bell"} size={18}/></span>
      <div className="alert-body">
        <div className="alert-head">
          <strong>{t(`alerts.types.${alert.type}`)}</strong>
          <span className="badge">{resolved ? t("alerts.resolved") : t(`alerts.severity.${alert.severity}`)}</span>
          {groupName && <span className="alert-group">{groupName}</span>}
          <time>{fmtDateTime(alert.created_at)}</time>
        </div>
        <p>{i18n.language === "en" ? alert.message_en : alert.message_ar}</p>
        {(resolved || onResolve) && <div className="alert-foot">
          {resolved && <span>{t("alerts.resolvedAt")}: {fmtDateTime(alert.resolved_at)}</span>}
          {!resolved && onResolve && (
            <button className="btn-ghost btn-sm" disabled={busy}
              onClick={async () => { setBusy(true); try { await onResolve(alert); } finally { setBusy(false); } }}>
              <Icon name="check" size={15}/>{t("alerts.resolve")}
            </button>
          )}
        </div>}
      </div>
    </article>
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

/** Server status, or (older API) the online flag: online / deep sleep / offline. */
export function deviceState(d:Device):DeviceState|undefined{return d.status??(d.online===true?"online":d.online===false?"offline":undefined)}
function DeviceStatePill({d,ar}:{d:Device;ar:boolean}){const s=deviceState(d);
  const label=s==="online"?(ar?"متصل":"Online"):s==="sleeping"?(ar?"في وضع السكون":"Deep sleep"):s==="offline"?(ar?"غير متصل":"Offline"):(ar?"الاتصال غير معروف":"Contact unknown");
  return <span className="device-state"><span className={`status-pill ${s==="online"?"ok":s==="sleeping"?"sleep":s==="offline"?"critical":"neutral"}`}>{s==="sleeping"?<Icon name="moon" size={12}/>:<span className="status-dot"/>}{label}</span>
    {s==="sleeping"&&d.expected_by&&<small>{ar?"الاتصال القادم قبل":"Next contact by"} {fmtDateTime(d.expected_by,{weekday:undefined,day:undefined,month:undefined})}</small>}
    {s==="offline"&&d.last_seen_at&&<small>{ar?"لم يتصل في الوقت المتوقع":"Missed its expected contact"}</small>}</span>}

export function DeviceRow({d}:{d:Device}){const {i18n}=useTranslation();const ar=i18n.language==="ar";return <article className="device-row"><span className="device-avatar"><Icon name="chip" size={26}/></span><div className="device-identity"><strong dir="ltr">{d.device_uid}</strong><small>{d.firmware_version??(ar?"إصدار البرنامج غير معروف":"Firmware version not reported")}</small></div><DeviceStatePill d={d} ar={ar}/><div className="device-field"><small>{ar?"آخر اتصال":"Last contact"}</small><span>{fmtRelative(d.last_seen_at)}</span></div><div className="device-field"><small>Wi-Fi</small><span className="signal-value"><SignalBars rssi={d.last_rssi}/>{d.last_rssi!==null&&Number.isFinite(d.last_rssi)?<b dir="ltr">{d.last_rssi} dBm</b>:(ar?"غير متاح":"Unavailable")}</span></div><div className="device-field"><small>{ar?"جهد البطارية، آخر قيمة":"Battery voltage, last value"}</small><BatteryBadge mv={d.last_battery_mv}/></div></article>}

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
