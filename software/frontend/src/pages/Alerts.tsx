import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, type Alert, type TankGroupSummary } from "../api";
import { AlertItem, ErrorBox, Spinner } from "../components/widgets";
import Icon from "../components/Icon";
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
    <div className="page-stack">
      <div className="page-heading">
        <div><h1>{t("alerts.title")}</h1></div>
        <div className="range-tabs page-tabs" role="tablist">
          {(["open", "resolved", "all"] as Filter[]).map((f) => (
            <button key={f} onClick={() => setFilter(f)} role="tab" aria-selected={f === filter}
              className={f === filter ? "selected" : ""}>
              {t(`alerts.${f}`)}
            </button>
          ))}
        </div>
      </div>
      {alerts.loading && !alerts.data ? <Spinner /> : alerts.error ? <ErrorBox msg={alerts.error} retry={alerts.reload} /> : (
        alerts.data!.length === 0
          ? <div className="card empty-state"><span className="empty-icon"><Icon name="check" size={24}/></span><h3>{t("alerts.none")}</h3></div>
          : <div className="alert-list">{alerts.data!.map((a) => (
              <AlertItem key={a.id} alert={a} onResolve={resolve} groupName={name(a.tank_group_id)} />))}</div>
      )}
    </div>
  );
}
