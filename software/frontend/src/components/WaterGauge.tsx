import {useEffect,useId,useState} from "react";
import {validTankPercentage} from "./WaterTank";
import {fmtNum} from "../format";

/** Round water gauge: fill height = reported fill %, gentle waves on top. No value → empty bowl, never 0. */
export default function WaterGauge({pct,caption}:{pct:number|null;caption:string}){
 const id=`g${useId().replace(/[^a-zA-Z0-9_-]/g,"")}`;
 const p=validTankPercentage(pct);
 // start empty and rise to the value, so the level animates in on load and on change
 const [shown,setShown]=useState(0);
 useEffect(()=>{const f=requestAnimationFrame(()=>setShown(p??0));return()=>cancelAnimationFrame(f);},[p]);
 const top=184-shown*1.68;               // inner bowl spans y=16..184 (r=84 around 100,100)
 const level={transform:`translateY(${top}px)`};
 const wave="M0 0q25 -7 50 0t50 0t50 0t50 0t50 0t50 0t50 0t50 0v230h-400z"; // period 100, loops seamlessly
 const label=p===null?"—":fmtNum(p);
 const number=(cls:string,clip?:string)=><text x="100" y="100" className={`gauge-num ${cls}`} textAnchor="middle" dominantBaseline="central" clipPath={clip}>{label}{p!==null&&<tspan className="gauge-unit" dx="2">%</tspan>}</text>;
 return <div className={`water-gauge${p===null?" is-empty":""}`} dir="ltr">
  <svg viewBox="0 0 200 200" role="img" aria-label={p===null?`${caption}: —`:`${caption}: ${fmtNum(p)}%`}>
   <defs>
    <clipPath id={`${id}-bowl`}><circle cx="100" cy="100" r="84"/></clipPath>
    <clipPath id={`${id}-water`}><rect className="gauge-level" x="0" y="0" width="200" height="230" style={level}/></clipPath>
    <linearGradient id={`${id}-fill`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" className="gauge-stop-a"/><stop offset=".55" className="gauge-stop-b"/></linearGradient>
   </defs>
   <circle className="gauge-ring" cx="100" cy="100" r="95"/>
   <circle className="gauge-bowl" cx="100" cy="100" r="84"/>
   <g clipPath={`url(#${id}-bowl)`}>
    {p!==null&&<g className="gauge-level" style={level}>
     <g className="gauge-wave gauge-wave-back"><path d={wave} transform="translate(-50 -3)" fill={`url(#${id}-fill)`} opacity=".42"/></g>
     <g className="gauge-wave gauge-wave-front"><path d={wave} fill={`url(#${id}-fill)`}/></g>
    </g>}
   </g>
   {number("on-bowl")}
   {p!==null&&number("on-water",`url(#${id}-water)`)}
  </svg>
 </div>;
}
