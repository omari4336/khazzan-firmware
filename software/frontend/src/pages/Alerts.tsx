import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, type Alert, type TankGroupSummary } from "../api";
import { AlertItem, ErrorBox, Spinner } from "../components/widgets";
import { useLoad } from "../hooks";

type Filter = "open" | "resolved" | "all";

export default function AlertsPage() {
  const { t } = useTranslation();
  const [filter, setFilter] = useState<Filter>("open");
  const alerts = useLoad(() => api<Alert[]>(`/alerts?status=${filter}`), [filter], 60_000);
  const groups = useLoad(() => api<TankGroupSummary[]>("/tank-groups"), []);
  const name = (id: number) => groups.data?.find((g) => g.id === id)?.household_name;

  const resolve = async (a: Alert) => {
    await api(`/alerts/${a.id}/resolve`, { method: "POST" });
    alerts.reload();
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="me-auto text-xl font-bold">{t("alerts.title")}</h1>
        <div className="flex rounded-xl bg-white p-1 ring-1 ring-slate-200">
          {(["open", "resolved", "all"] as Filter[]).map((f) => (
            <button key={f} onClick={() => setFilter(f)}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium ${f === filter ? "bg-brand-700 text-white" : "text-slate-600"}`}>
              {t(`alerts.${f}`)}
            </button>
          ))}
        </div>
      </div>
      {alerts.loading && !alerts.data ? <Spinner /> : alerts.error ? <ErrorBox msg={alerts.error} retry={alerts.reload} /> : (
        alerts.data!.length === 0
          ? <div className="card py-10 text-center text-slate-500">{t("alerts.none")}</div>
          : <div className="space-y-2">{alerts.data!.map((a) => (
              <AlertItem key={a.id} alert={a} onResolve={resolve} groupName={name(a.tank_group_id)} />))}</div>
      )}
    </div>
  );
}
