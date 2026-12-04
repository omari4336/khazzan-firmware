import { useTranslation } from "react-i18next";
import { Area, AreaChart, CartesianGrid, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ReadingPoint, SupplyEvent } from "../api";
import { fmtAxis, fmtDateTime, fmtNum } from "../format";

export type Range = "24h" | "7d" | "30d";

/** Fill % over time; supply periods shaded. Time runs left to right in both languages. */
export default function HistoryChart({ points, supply, range, capacity }: {
  points: ReadingPoint[]; supply: SupplyEvent[]; range: Range; capacity: number;
}) {
  const { t } = useTranslation();
  const data = points.map((p) => ({ t: new Date(p.ts).getTime(), pct: Math.round(p.fill_pct * 10) / 10, l: p.volume_l }));
  if (!data.length) return <div className="py-16 text-center text-slate-500">{t("dash.noReadings")}</div>;
  const x0 = data[0].t, x1 = data[data.length - 1].t;
  const shaded = supply
    .map((s) => ({ a: Math.max(new Date(s.start_ts).getTime(), x0), b: Math.min(s.end_ts ? new Date(s.end_ts).getTime() : x1, x1) }))
    .filter((s) => s.b > s.a);

  return (
    <div dir="ltr" className="h-64 w-full sm:h-72">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
          <defs>
            <linearGradient id="fillGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#0891b2" stopOpacity={0.45} />
              <stop offset="100%" stopColor="#0891b2" stopOpacity={0.05} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
          {shaded.map((s, i) => (
            <ReferenceArea key={i} x1={s.a} x2={s.b} fill="#22c55e" fillOpacity={0.15} ifOverflow="hidden" />
          ))}
          <XAxis dataKey="t" type="number" scale="time" domain={[x0, x1]} tickFormatter={(v) => fmtAxis(v, range)}
            tick={{ fontSize: 11, fill: "#64748b" }} minTickGap={28} />
          <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11, fill: "#64748b" }} width={48} />
          <Tooltip
            labelFormatter={(v) => fmtDateTime(new Date(Number(v)).toISOString())}
            formatter={(v, _n, item) => [`${fmtNum(Number(v))}% · ${fmtNum((item.payload as { l: number }).l)} ${t("common.litres")}`, t("dash.level")]}
          />
          <Area type="monotone" dataKey="pct" stroke="#0e7490" strokeWidth={2} fill="url(#fillGrad)"
            isAnimationActive={false} dot={false} />
        </AreaChart>
      </ResponsiveContainer>
      <div className="mt-1 flex items-center justify-end gap-2 text-xs text-slate-500" dir="auto">
        <span className="inline-block h-3 w-5 rounded-sm bg-green-500/20 ring-1 ring-green-500/40" />
        {t("dash.supplyPeriod")} · {fmtNum(capacity)} {t("common.litres")} = 100%
      </div>
    </div>
  );
}
