import { useTranslation } from "react-i18next";
import { Area, AreaChart, CartesianGrid, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ReadingPoint, SupplyEvent } from "../api";
import { fmtAxis, fmtDateTime, fmtNum } from "../format";

export type Range = "24h" | "7d" | "30d";

/** Fill % over time; supply periods shaded. Time runs left to right in both languages. */
export default function HistoryChart({ points, supply, range, capacity }: {
  points: ReadingPoint[]; supply: SupplyEvent[]; range: Range; capacity: number;
}) {
  const { t, i18n } = useTranslation();
  const validPoints = points.filter(p => Number.isFinite(Date.parse(p.ts)) && Number.isFinite(p.fill_pct) && p.fill_pct>=0 && p.fill_pct<=100 && Number.isFinite(p.volume_l) && p.volume_l>=0);
  const rejected=points.length-validPoints.length;
  const data = validPoints.map((p) => ({ t: new Date(p.ts).getTime(), pct: Math.round(p.fill_pct * 10) / 10, l: p.volume_l }));
  if (!data.length) return <div className="chart-empty"><div className="chart-empty-grid"/><div className="empty-y-axis" aria-hidden="true">{[100,80,60,40,20,0].map(v=><span key={v}>{v}%</span>)}</div>{range==="24h"&&<div className="empty-x-axis" aria-hidden="true">{["00:00","06:00","12:00","18:00","24:00"].map(v=><span key={v}>{v}</span>)}</div>}<span className="chart-empty-symbol">∿</span><strong>{rejected ? (i18n.language === "ar" ? "وصلت قيم غير قابلة للرسم" : "Received values cannot be plotted") : t("dash.noReadings")}</strong><p>{i18n.language === "ar" ? "سيظهر السجل هنا عند استقبال قراءات. لا نملأ الرسم بقيم تجريبية." : "History appears when readings arrive. No sample readings are generated."}</p></div>;
  const x0 = data[0].t, x1 = data[data.length - 1].t === data[0].t ? data[0].t + 1000 : data[data.length - 1].t;
  const shaded = supply
    .map((s) => ({ a: Math.max(new Date(s.start_ts).getTime(), x0), b: Math.min(s.end_ts ? new Date(s.end_ts).getTime() : x1, x1) }))
    .filter((s) => s.b > s.a);

  return (
    <div dir="ltr" className="history-chart">
      {rejected>0 && <p role="alert" className="notice warn">{i18n.language === "ar" ? `${rejected} قيم غير قابلة للرسم؛ لم تُستبدل بتقديرات.` : `${rejected} values could not be plotted; no estimates were substituted.`}</p>}
      <div className="history-chart-plot"><ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: 8, left: -6, bottom: 0 }}>
          <defs>
            <linearGradient id="fillGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" style={{ stopColor: "var(--chart-line)", stopOpacity: 0.32 }} />
              <stop offset="100%" style={{ stopColor: "var(--chart-line)", stopOpacity: 0 }} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
          {shaded.map((s, i) => (
            <ReferenceArea key={i} x1={s.a} x2={s.b} fill="var(--ok)" fillOpacity={0.12} ifOverflow="hidden" />
          ))}
          <XAxis dataKey="t" type="number" scale="time" domain={[x0, x1]} tickFormatter={(v) => fmtAxis(v, range)}
            tick={{ fontSize: 11, fill: "var(--text-3)" }} tickLine={false} axisLine={{ stroke: "var(--chart-grid)" }} minTickGap={28} />
          <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11, fill: "var(--text-3)" }} tickLine={false} axisLine={false} width={50} />
          <Tooltip
            cursor={{ stroke: "var(--chart-line)", strokeOpacity: 0.35 }}
            contentStyle={{ background: "var(--surface-raised)", border: "1px solid var(--border-strong)", borderRadius: 12, boxShadow: "var(--shadow-lg)", padding: "8px 12px", fontSize: 12 }}
            labelStyle={{ color: "var(--text-3)", marginBottom: 4 }}
            itemStyle={{ color: "var(--text)", padding: 0 }}
            labelFormatter={(v) => fmtDateTime(new Date(Number(v)).toISOString())}
            formatter={(v, _n, item) => [`${fmtNum(Number(v))}% · ${fmtNum((item.payload as { l: number }).l)} ${t("common.litres")}`, t("dash.level")]}
          />
          <Area type="linear" dataKey="pct" stroke="var(--chart-line)" strokeWidth={2.25} fill="url(#fillGrad)"
            isAnimationActive={false} dot={data.length === 1 ? { r: 4, fill: "var(--chart-line)" } : false}
            activeDot={{ r: 5, fill: "var(--chart-line)", stroke: "var(--surface)", strokeWidth: 2 }} />
        </AreaChart>
      </ResponsiveContainer></div>
      <div className="history-chart-legend" dir="auto">
        <span className="legend-swatch" />
        {t("dash.supplyPeriod")} · {fmtNum(capacity)} {t("common.litres")} = 100%
      </div>
    </div>
  );
}
