import {useState} from "react";
import {useTranslation} from "react-i18next";
import WaterTank from "../components/WaterTank";

/** Isolated visual fixtures; never fetched, persisted or presented as device telemetry. */
export default function TankFixtures(){
 const {i18n}=useTranslation();const ar=i18n.language==="ar";const [level,setLevel]=useState(50);
 return <main className="tank-fixtures" dir={ar?"rtl":"ltr"}>
  <header><div><h1>{ar?"معاينة هندسة الخزان":"Tank material & geometry review"}</h1><p>{ar?"حالات تطوير مصطنعة فقط — ليست قياسات جهاز ولا بيانات API":"Synthetic development fixtures only — not device readings or API data"}</p></div><button onClick={()=>void i18n.changeLanguage(ar?"en":"ar")}>{ar?"English":"العربية"}</button></header>
  <div className="tank-fixture-grid">{[0,25,50,75,100,null].map(p=><section className="tank-fixture-card" key={p??"unknown"}><WaterTank percentage={p} language={i18n.language}/><h2>{p===null?(ar?"غير معروف":"Unknown"):`${p}%`}</h2><p>{p===null?(ar?"لا نفترض مستوى ماء":"No level assumed"):(ar?"حالة اختبار مرئية":"Visual fixture")}</p></section>)}</div>
  <details className="tank-transition-fixture"><summary>{ar?"اختبار الانتقال بين القراءات":"Reading transition fixture"}</summary><label>{ar?"نسبة اختبار فقط":"Fixture percentage"}<input type="range" min="0" max="100" value={level} onChange={e=>setLevel(Number(e.target.value))}/>{level}%</label><WaterTank percentage={level} language={i18n.language}/></details>
 </main>;
}
