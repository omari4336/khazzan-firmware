import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api, type DeviceCreated, type Device, type Household, type TankGroup } from "../api";
import { DeviceRow, ErrorBox, Spinner } from "../components/widgets";
import Icon from "../components/Icon";
import { fmtNum } from "../format";
import { useLoad } from "../hooks";

export default function Setup() {
  const { t } = useTranslation();
  const households = useLoad(() => api<Household[]>("/households"), []);
  const [token, setToken] = useState<DeviceCreated | null>(null);

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">{t("setup.title")}</h1>
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <AddHousehold onAdded={households.reload} />
          {households.loading ? <Spinner /> : households.error ? <ErrorBox msg={households.error} retry={households.reload} /> : (
            <>
              {households.data!.length === 0 && <div className="card text-slate-600">{t("setup.noHouseholds")}</div>}
              {households.data!.map((h) => <HouseholdCard key={h.id} h={h} onToken={setToken} />)}
            </>
          )}
        </div>
        <TankDiagram />
      </div>
      {token && <TokenDialog d={token} onClose={() => setToken(null)} />}
    </div>
  );
}

function AddHousehold({ onAdded }: { onAdded: () => void }) {
  const { t } = useTranslation();
  const [name, setName] = useState("");
  const [people, setPeople] = useState(5);
  const [city, setCity] = useState("");
  const [err, setErr] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api("/households", { method: "POST", body: { name, people_count: people, city: city || null } });
      setName(""); setCity(""); setErr(false); onAdded();
    } catch { setErr(true); }
  };
  return (
    <form onSubmit={submit} className="card grid gap-3 sm:grid-cols-4 sm:items-end">
      <h2 className="font-semibold sm:col-span-4">{t("setup.addHousehold")}</h2>
      <div className="sm:col-span-2"><label className="label">{t("setup.householdName")}</label>
        <input className="input" value={name} onChange={(e) => setName(e.target.value)} required /></div>
      <div><label className="label">{t("setup.people")}</label>
        <input className="input" type="number" min={1} max={50} value={people} onChange={(e) => setPeople(+e.target.value)} required /></div>
      <div><label className="label">{t("setup.city")}</label>
        <input className="input" value={city} onChange={(e) => setCity(e.target.value)} /></div>
      {err && <p className="text-sm text-red-600 sm:col-span-4">{t("common.error")}</p>}
      <button className="btn-primary sm:col-span-4 sm:justify-self-start">{t("common.add")}</button>
    </form>
  );
}

function HouseholdCard({ h, onToken }: { h: Household; onToken: (d: DeviceCreated) => void }) {
  const { t } = useTranslation();
  const groups = useLoad(() => api<TankGroup[]>(`/households/${h.id}/tank-groups`), [h.id]);
  const [adding, setAdding] = useState(false);
  return (
    <section className="card space-y-3">
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 className="setup-title"><Icon name="home" size={18} />{h.name}</h2>
        <span className="text-sm text-slate-500">{h.city} · {t("setup.people")}: {h.people_count}</span>
      </div>
      {groups.data?.map((g) => <GroupBlock key={g.id} g={g} onToken={onToken} />)}
      {adding
        ? <AddGroup householdId={h.id} onDone={() => { setAdding(false); groups.reload(); }} />
        : <button className="btn-ghost" onClick={() => setAdding(true)}>+ {t("setup.addGroup")}</button>}
    </section>
  );
}

function GroupBlock({ g, onToken }: { g: TankGroup; onToken: (d: DeviceCreated) => void }) {
  const { t } = useTranslation();
  const devices = useLoad(() => api<Device[]>(`/tank-groups/${g.id}/devices`), [g.id]);
  const [uid, setUid] = useState("");
  const [link, setLink] = useState("wifi");
  const [err, setErr] = useState<string | null>(null);
  const add = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const d = await api<DeviceCreated>(`/tank-groups/${g.id}/devices`, { method: "POST", body: { device_uid: uid, link_type: link } });
      setUid(""); setErr(null); devices.reload(); onToken(d);
    } catch (x) { setErr(x instanceof Error ? x.message : "error"); }
  };
  const rotate = async (d: Device) => onToken(await api<DeviceCreated>(`/devices/${d.id}/token`, { method: "POST" }));
  return (
    <div className="rounded-xl border border-slate-200 p-3">
      <div className="setup-title"><Icon name="tank" size={17} />{g.name}</div>
      <div className="mt-1 text-sm text-slate-600">
        {g.n_tanks} × {fmtNum(g.capacity_l_each)} {t("common.litres")} · {t("setup.diagramHeight")} {fmtNum(g.height_mm)} {t("common.mm")} · {t("setup.diagramGap")} {fmtNum(g.sensor_gap_mm)} {t("common.mm")}
      </div>
      <div className="text-sm text-slate-600">{t("setup.total", { v: fmtNum(g.total_capacity_l), lpm: fmtNum(g.litres_per_mm, 2) })}</div>
      <h3 className="mt-3 mb-2 text-sm font-semibold text-slate-700">{t("setup.devices")}</h3>
      <div className="space-y-2">
        {devices.data?.length === 0 && <p className="text-sm text-slate-500">{t("setup.noDevices")}</p>}
        {devices.data?.map((d) => (
          <div key={d.id} className="flex flex-wrap items-center gap-2">
            <div className="grow"><DeviceRow d={{ ...d, online: !!d.last_seen_at && Date.now() - new Date(d.last_seen_at).getTime() < 3_600_000 }} /></div>
            <button className="btn-ghost px-3 py-1 text-xs" onClick={() => rotate(d)}>{t("setup.newToken")}</button>
          </div>
        ))}
      </div>
      <form onSubmit={add} className="mt-3 flex flex-wrap items-end gap-2">
        <div className="min-w-40 grow"><label className="label">{t("setup.deviceUid")}</label>
          <input className="input font-mono" dir="ltr" placeholder="KHZ-0001" value={uid} pattern="[A-Za-z0-9_\-:.]{3,64}"
            onChange={(e) => setUid(e.target.value)} required /></div>
        <div><label className="label">{t("setup.linkType")}</label>
          <select className="input" value={link} onChange={(e) => setLink(e.target.value)}>
            <option value="wifi">Wi-Fi</option><option value="lte">4G</option>
          </select></div>
        <button className="btn-primary">{t("setup.addDevice")}</button>
        {err && <p className="w-full text-sm text-red-600" dir="ltr">{err}</p>}
      </form>
    </div>
  );
}

function AddGroup({ householdId, onDone }: { householdId: number; onDone: () => void }) {
  const { t } = useTranslation();
  const [f, setF] = useState({ name: "الخزانات", n_tanks: 2, capacity_l_each: 2000, height_mm: 1300, sensor_gap_mm: 60 });
  const set = (k: keyof typeof f, v: string) => setF({ ...f, [k]: k === "name" ? v : Number(v) });
  const total = f.n_tanks * f.capacity_l_each;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    await api(`/households/${householdId}/tank-groups`, { method: "POST", body: f });
    onDone();
  };
  const num = (k: keyof typeof f, label: string, min: number) => (
    <div><label className="label">{label}</label>
      <input className="input" type="number" min={min} step="any" value={f[k]} onChange={(e) => set(k, e.target.value)} required /></div>
  );
  return (
    <form onSubmit={submit} className="grid gap-3 rounded-xl bg-slate-50 p-3 sm:grid-cols-2">
      <div className="sm:col-span-2"><label className="label">{t("setup.groupName")}</label>
        <input className="input" value={f.name} onChange={(e) => set("name", e.target.value)} required /></div>
      {num("n_tanks", t("setup.nTanks"), 1)}
      {num("capacity_l_each", t("setup.capacityEach"), 1)}
      {num("height_mm", t("setup.heightMm"), 1)}
      {num("sensor_gap_mm", t("setup.gapMm"), 0)}
      <p className="text-sm text-slate-600 sm:col-span-2">
        {t("setup.total", { v: fmtNum(total), lpm: fmtNum(f.height_mm > 0 ? total / f.height_mm : 0, 2) })}
      </p>
      <div className="flex gap-2 sm:col-span-2">
        <button className="btn-primary">{t("common.save")}</button>
        <button type="button" className="btn-ghost" onClick={onDone}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}

/** Side view of connected tanks: the sensor gap and the water height. */
function TankDiagram() {
  const { t } = useTranslation();
  return (
    <aside className="card h-fit">
      <h2 className="mb-2 font-semibold">{t("setup.diagramTitle")}</h2>
      <svg viewBox="0 0 260 200" className="setup-diagram w-full" role="img" aria-label={t("setup.diagramTitle")}>
        {/* two connected tanks */}
        {[20, 140].map((x) => (
          <g key={x}>
            <rect x={x} y="40" width="90" height="140" rx="8" fill="#f8fafc" stroke="#64748b" strokeWidth="2" />
            <rect x={x + 2} y="62" width="86" height="116" rx="6" fill="#67e8f9" opacity="0.6" />
          </g>
        ))}
        <rect x="108" y="168" width="34" height="8" fill="#64748b" />
        {/* sensor */}
        <rect x="52" y="24" width="26" height="14" rx="3" fill="#0e7490" />
        <text x="65" y="18" textAnchor="middle" fontSize="11" fill="#0e7490">{t("setup.diagramSensor")}</text>
        {/* gap */}
        <line x1="65" y1="40" x2="65" y2="62" stroke="#dc2626" strokeWidth="2" markerEnd="url(#a)" markerStart="url(#a)" />
        <text x="72" y="56" fontSize="11" fill="#dc2626">{t("setup.diagramGap")}</text>
        {/* full level line */}
        <line x1="18" y1="62" x2="232" y2="62" stroke="#0e7490" strokeDasharray="4 3" />
        {/* height */}
        <line x1="242" y1="62" x2="242" y2="178" stroke="#0e7490" strokeWidth="2" markerEnd="url(#a)" markerStart="url(#a)" />
        <text x="236" y="125" fontSize="11" fill="#0e7490" textAnchor="end" transform="rotate(-90 236 125)">{t("setup.diagramHeight")}</text>
        <defs>
          <marker id="a" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10z" fill="currentColor" />
          </marker>
        </defs>
      </svg>
      <p className="mt-2 text-sm leading-relaxed text-slate-600">{t("setup.diagramHelp")}</p>
      <p className="mt-2 rounded-lg bg-slate-50 p-2 text-xs text-slate-600" dir="ltr">
        level = gap + height − distance
      </p>
    </aside>
  );
}

function TokenDialog({ d, onClose }: { d: DeviceCreated; onClose: () => void }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(d.device_token); setCopied(true); } catch { /* select manually */ }
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true">
      <div className="card w-full max-w-md space-y-3">
        <h2 className="text-lg font-semibold">{t("setup.tokenTitle")} · <span className="font-mono" dir="ltr">{d.device_uid}</span></h2>
        <p className="notice warn">{t("setup.tokenOnce")}</p>
        <div className="flex gap-2">
          <input readOnly className="input font-mono text-xs" dir="ltr" value={d.device_token} onFocus={(e) => e.target.select()} />
          <button className="btn-primary shrink-0" onClick={copy}>{copied ? t("common.copied") : t("common.copy")}</button>
        </div>
        <p className="text-xs text-slate-500">{t("setup.tokenHelp")}</p>
        <button className="btn-ghost w-full" onClick={onClose}>{t("common.close")}</button>
      </div>
    </div>
  );
}
