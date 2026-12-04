import {useTranslation} from "react-i18next";
import {api,type TankGroupSummary,type Device} from "../api";
import {useLoad} from "../hooks";
import {ErrorBox,Spinner} from "../components/widgets";
export default function DeviceProfiles(){
 const {i18n}=useTranslation();const ar=i18n.language==="ar";
 const profiles=useLoad(async()=>{
  const groups=await api<TankGroupSummary[]>('/tank-groups');
  const lists=await Promise.all(groups.map(g=>api<Device[]>(`/tank-groups/${g.id}/devices`)));
  return Promise.all(lists.flat().map(async d=>({device:d,profile:await api<{version:number;capabilities:Record<string,unknown>}|null>(`/devices/${d.id}/profile`)})));
 },[]);
 return <section className="card mt-5"><h2>{ar?'ملفات تجهيز الأجهزة':'Device capability profiles'}</h2><p className="muted">{ar?'مواصفات يحددها فريق التركيب. ليست قياسات لحظية أو دليلاً على الشحن أو سلامة المكونات.':'Installation metadata, not live measurements or proof of charging or component health.'}</p>{profiles.loading?<Spinner/>:profiles.error?<ErrorBox msg={profiles.error} retry={profiles.reload}/>:profiles.data?.map(({device,profile})=><div key={device.id} className="mt-5"><h3>{device.device_uid} · {profile?`v${profile.version}`:(ar?'غير مُعدّ':'Not configured')}</h3>{profile&&<dl className="detail-list">{Object.entries(profile.capabilities).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v===null||v==='unknown'?(ar?'غير معروف':'Unknown'):typeof v==='boolean'?(v?(ar?'مدعوم':'Supported'):(ar?'غير مدعوم':'Unsupported')):String(v)}</dd></div>)}</dl>}</div>)}</section>;
}
