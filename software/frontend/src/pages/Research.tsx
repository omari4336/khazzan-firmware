import { useTranslation } from "react-i18next";
import { api, type DeviceStats, type MetricRow, type ModelMetrics } from "../api";
import { ErrorBox, Spinner } from "../components/widgets";
import { fmtNum } from "../format";
import { useLoad } from "../hooks";

export default function Research() {
  const { t, i18n } = useTranslation();
  const stats = useLoad(() => api<DeviceStats[]>("/research/devices?days=30"), []);
  const metrics = useLoad(() => api<ModelMetrics>("/research/model-metrics"), []);
  const s = t("research.seconds");

  return (
    <div className="research-page space-y-4">
      <div>
        <h1 className="text-xl font-bold">{t("research.title")}</h1>
        <p className="text-sm text-slate-600">{t("research.intro")}</p>
      </div>

      <section className="card">
        <h2 className="mb-3 font-semibold">{t("research.linkQuality")}</h2>
        {stats.loading ? <Spinner /> : stats.error ? <ErrorBox msg={stats.error} /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="text-start text-xs text-slate-500">
                <tr className="border-b border-slate-200">
                  {["device", "link", "readings", "delivery", "gaps", "missing", "outages", "late", "delayMedian", "delayP95", "delayMax"]
                    .map((k) => <th key={k} className="px-2 py-2 text-start font-medium">{t(`research.${k}`)}</th>)}
                </tr>
              </thead>
              <tbody>
                {stats.data?.length===0&&<tr><td colSpan={11} className="px-2 py-5 text-center text-slate-500">{i18n.language==="ar"?"لا توجد بيانات اتصال مسجلة بعد.":"No connection records available yet."}</td></tr>}
                {stats.data!.map((d) => (
                  <tr key={d.device_id} className="border-b border-slate-100">
                    <td className="px-2 py-2 font-mono" dir="ltr">{d.device_uid}</td>
                    <td className="px-2 py-2">{d.link_type === "lte" ? "4G" : "Wi-Fi"}</td>
                    <td className="px-2 py-2 tabular-nums">{fmtNum(d.reading_count)}</td>
                    <td className="px-2 py-2 tabular-nums font-semibold">{d.delivery_rate === null ? "–" : `${fmtNum(d.delivery_rate * 100, 1)}%`}</td>
                    <td className="px-2 py-2 tabular-nums">{fmtNum(d.gaps)}</td>
                    <td className="px-2 py-2 tabular-nums">{fmtNum(d.missing_minutes)}</td>
                    <td className="px-2 py-2 tabular-nums">{fmtNum(d.outages)}</td>
                    <td className="px-2 py-2 tabular-nums">{fmtNum(d.late_readings)}</td>
                    <td className="px-2 py-2 tabular-nums">{fmtNum(d.delay_median_s)} {s}</td>
                    <td className="px-2 py-2 tabular-nums">{fmtNum(d.delay_p95_s)} {s}</td>
                    <td className="px-2 py-2 tabular-nums">{fmtNum(d.delay_max_s)} {s}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card space-y-5">
        <h2 className="font-semibold">{t("research.models")}</h2>
        {metrics.loading ? <Spinner /> : metrics.error ? <ErrorBox msg={metrics.error} /> : metrics.data!.available.length === 0
          ? <p className="text-sm text-slate-500">{t("research.noMetrics")}</p> : (
            <>
              <MetricTable title={t("research.forecast")} rows={(metrics.data!.tables.forecast_metrics ?? []).filter((r) => r.rows === "all" && r.segment !== "alert")}
                cols={["method", "segment", "n", "mae_h", "median_ae_h"]} />
              <MetricTable title={`${t("research.forecast")} – runs_out_before_supply`} rows={(metrics.data!.tables.forecast_metrics ?? []).filter((r) => r.rows === "all" && r.segment === "alert")}
                cols={["method", "precision", "recall", "f1", "accuracy"]} />
              <MetricTable title={t("research.leak")} rows={metrics.data!.tables.leak_metrics ?? []}
                cols={["detector", "condition", "detection_rate", "median_delay_h", "false_alarms_per_house_week", "hour_f1", "pr_auc", "min_detectable_lph"]} />
              <MetricTable title={t("research.live")} rows={metrics.data!.tables.forecast_live_vs_ideal ?? []} />
              <MetricTable title={t("research.learning")} rows={metrics.data!.tables.learning_curve ?? []} />
            </>
          )}
      </section>
    </div>
  );
}

function MetricTable({ title, rows, cols }: { title: string; rows: MetricRow[]; cols?: string[] }) {
  if (!rows.length) return null;
  const keys = cols ?? Object.keys(rows[0]);
  const cell = (v: MetricRow[string]) => typeof v === "number" ? fmtNum(v, Number.isInteger(v) ? 0 : 3) : v ?? "–";
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold text-slate-700">{title}</h3>
      <div className="overflow-x-auto" dir="ltr">
        <table className="w-full min-w-[560px] text-xs">
          <thead><tr className="border-b border-slate-200 text-slate-500">{keys.map((k) => <th key={k} className="px-2 py-1.5 text-left font-medium">{k}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => (
            <tr key={i} className="border-b border-slate-100">{keys.map((k) => <td key={k} className="px-2 py-1.5 tabular-nums">{cell(r[k])}</td>)}</tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}
