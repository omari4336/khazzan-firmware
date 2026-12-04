import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { api, type Alert, type Readings, type Status, type SupplyEvent, type TankGroupSummary } from "../api";
import HistoryChart, { type Range } from "../components/HistoryChart";
import { AlertItem, DeviceRow, ErrorBox, Spinner, TankGauge } from "../components/widgets";
import { fmtDateTime, fmtDay, fmtDuration, fmtRelative } from "../format";
import { useLoad } from "../hooks";

export default function Dashboard() {
  const { t } = useTranslation();
  const groups = useLoad(() => api<TankGroupSummary[]>("/tank-groups"), []);
  const [params, setParams] = useSearchParams();

  if (groups.loading) return <Spinner />;
  if (groups.error) return <ErrorBox msg={groups.error} retry={groups.reload} />;
  const list = groups.data ?? [];
  if (!list.length) {
    return (
      <div className="card py-12 text-center">
        <p className="mb-4 text-slate-600">{t("dash.noGroups")}</p>
        <Link to="/setup" className="btn-primary">{t("dash.goSetup")}</Link>
      </div>
    );
  }
  const gid = Number(params.get("g")) || list[0].id;
  const current = list.find((g) => g.id === gid) ?? list[0];

  return (
    <div className="space-y-4">
      {list.length > 1 && (
        <div className="flex gap-2 overflow-x-auto pb-1">
          {list.map((g) => (
            <button key={g.id} onClick={() => setParams({ g: String(g.id) })}
              className={`shrink-0 rounded-xl px-4 py-2 text-sm font-semibold ring-1 ${g.id === current.id ? "bg-brand-700 text-white ring-brand-700" : "bg-white text-slate-700 ring-slate-200"}`}>
              {g.household_name}{list.filter((x) => x.household_id === g.household_id).length > 1 ? ` · ${g.name}` : ""}
            </button>
          ))}
        </div>
      )}
      <GroupDashboard key={current.id} groupId={current.id} />
    </div>
  );
}

function GroupDashboard({ groupId }: { groupId: number }) {
  const { t } = useTranslation();
  const [range, setRange] = useState<Range>("7d");
  const status = useLoad(() => api<Status>(`/tank-groups/${groupId}/status`), [groupId], 60_000);
  const readings = useLoad(() => api<Readings>(`/tank-groups/${groupId}/readings?range=${range}`), [groupId, range], 120_000);
  const supply = useLoad(() => api<SupplyEvent[]>(`/tank-groups/${groupId}/supply-events?days=31`), [groupId]);
  const [, tick] = useState(0);
  useEffect(() => { const id = setInterval(() => tick((x) => x + 1), 30_000); return () => clearInterval(id); }, []);

  if (status.loading && !status.data) return <Spinner />;
  if (status.error || !status.data) return <ErrorBox msg={status.error ?? ""} retry={status.reload} />;
  const s = status.data;
  const g = s.tank_group;

  const resolve = async (a: Alert) => {
    await api(`/alerts/${a.id}/resolve`, { method: "POST" });
    status.reload();
  };

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      {/* level */}
      <section className="card">
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="font-semibold text-slate-700">{t("dash.level")}</h2>
          <span className="text-xs text-slate-500">{s.household.name}{s.household.city ? ` · ${s.household.city}` : ""}</span>
        </div>
        <TankGauge pct={s.latest?.fill_pct ?? null} litres={s.latest?.volume_l ?? null} capacity={g.total_capacity_l} />
        <p className="mt-3 text-xs text-slate-500">
          {s.latest ? `${t("dash.lastUpdate")}: ${fmtRelative(s.latest.ts)}` : t("dash.noReadings")}
        </p>
      </section>

      {/* forecast */}
      <section className="card">
        <h2 className="mb-3 font-semibold text-slate-700">{t("dash.forecast")}</h2>
        <Forecast s={s} />
      </section>

      {/* alerts */}
      <section className="card">
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="font-semibold text-slate-700">{t("dash.activeAlerts")}</h2>
          <Link to="/alerts" className="text-xs font-semibold text-brand-700">{t("dash.allAlerts")}</Link>
        </div>
        {s.open_alerts.length === 0
          ? <p className="py-6 text-center text-sm text-slate-500">{t("dash.noActiveAlerts")}</p>
          : <div className="max-h-80 space-y-2 overflow-y-auto">{s.open_alerts.map((a) => <AlertItem key={a.id} alert={a} onResolve={resolve} />)}</div>}
      </section>

      {/* history */}
      <section className="card lg:col-span-3">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <h2 className="me-auto font-semibold text-slate-700">{t("dash.history")}</h2>
          <div className="flex rounded-xl bg-slate-100 p-1">
            {(["24h", "7d", "30d"] as Range[]).map((r) => (
              <button key={r} onClick={() => setRange(r)}
                className={`rounded-lg px-3 py-1 text-sm font-medium ${r === range ? "bg-white text-brand-800 shadow-sm" : "text-slate-600"}`}>
                {t(`dash.range${r}`)}
              </button>
            ))}
          </div>
        </div>
        {readings.loading && !readings.data ? <Spinner /> : readings.error ? <ErrorBox msg={readings.error} /> : (
          <HistoryChart points={readings.data?.points ?? []} supply={supply.data ?? []} range={range} capacity={g.total_capacity_l} />
        )}
      </section>

      {/* devices */}
      <section className="card lg:col-span-3">
        <h2 className="mb-3 font-semibold text-slate-700">{t("dash.devices")}</h2>
        <div className="space-y-2">{s.devices.map((d) => <DeviceRow key={d.id} d={d} />)}</div>
      </section>
    </div>
  );
}

function Forecast({ s }: { s: Status }) {
  const { t } = useTranslation();
  const p = s.prediction;
  const next = s.next_supply_at;
  return (
    <div className="space-y-4">
      {s.supply_ongoing && (
        <div className="rounded-xl bg-green-50 p-3 text-sm font-semibold text-green-800">💧 {t("dash.supplyNow")}</div>
      )}
      <div>
        <div className="text-sm text-slate-500">{t("dash.lastsUntil")}</div>
        {p?.empty_at ? (
          <>
            <div className="text-2xl font-bold text-slate-800">{fmtDateTime(p.empty_at, { minute: undefined })}</div>
            <div className="text-sm text-slate-600">{t("dash.inAbout", { d: fmtDuration(p.hours_to_empty) })}</div>
          </>
        ) : <div className="text-lg text-slate-500">{t("dash.noForecast")}</div>}
      </div>
      <div>
        <div className="text-sm text-slate-500">{t("dash.nextSupply")}</div>
        <div className="text-lg font-semibold text-slate-800">{next ? fmtDay(next) : <span className="text-sm font-normal text-slate-500">{t("dash.nextSupplyUnknown")}</span>}</div>
      </div>
      {p && p.runs_out_before_supply !== null && !s.supply_ongoing && (
        <div className={`rounded-xl p-3 text-sm font-semibold ${p.runs_out_before_supply ? "bg-red-50 text-red-700" : "bg-emerald-50 text-emerald-800"}`}>
          {p.runs_out_before_supply ? `⚠️ ${t("dash.runsOut")}` : `✓ ${t("dash.enough")}`}
        </div>
      )}
      {p && <div className="text-xs text-slate-400" dir="ltr">{t("dash.model")}: {p.model_name}</div>}
    </div>
  );
}
