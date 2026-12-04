import {useId,type CSSProperties} from "react";

export function validTankPercentage(value:unknown):number|null {
  return typeof value==="number"&&Number.isFinite(value)&&value>=0&&value<=100?value:null;
}

/** Front three-quarter cutaway illustration. Percentage is height, not inferred volume. */
export default function WaterTank({percentage,language="ar"}:{percentage:number|null;language?:string}) {
  const id=`tank-${useId().replace(/[^a-zA-Z0-9_-]/g,"")}`;
  const p=validTankPercentage(percentage),ar=language==="ar";
  const url=(name:string)=>`url(#${id}-${name})`;
  const surfaceY=356-(p??0)*2.46;
  const interior="M106 112 Q110 96 222 96 Q334 96 338 112 L338 352 Q338 371 222 371 Q106 371 106 352 Z";
  return <svg className="water-tank-svg" viewBox="0 0 390 430" role="img" aria-labelledby={`${id}-title ${id}-desc`} data-level={p===null?"unknown":p}>
    <title id={`${id}-title`}>{p===null?(ar?"مستوى الماء غير معروف":"Water level unknown"):`${p}%`}</title>
    <desc id={`${id}-desc`}>{ar?"خزان أسطواني توضيحي. التعبئة تعتمد على نسبة صالحة فقط؛ الغياب لا يعني صفراً.":"Illustrative cylindrical tank. Only a valid percentage drives the fill; unavailable does not mean zero."}</desc>
    <defs>
      <linearGradient id={`${id}-shell`}><stop stopColor="#6d94aa"/><stop offset=".08" stopColor="#b9d4e2"/><stop offset=".22" stopColor="#d8e8ef"/><stop offset=".46" stopColor="#91b0c2"/><stop offset=".72" stopColor="#c7dbe6"/><stop offset=".91" stopColor="#e5f0f5"/><stop offset="1" stopColor="#8aabbe"/></linearGradient>
      <linearGradient id={`${id}-shoulder`} x1="0" y1="0" x2=".25" y2="1"><stop stopColor="#f9fdff"/><stop offset=".45" stopColor="#e1edf3"/><stop offset="1" stopColor="#8eafc1"/></linearGradient>
      <linearGradient id={`${id}-lid`}><stop stopColor="#163f58"/><stop offset=".24" stopColor="#3b718c"/><stop offset=".55" stopColor="#123d58"/><stop offset=".85" stopColor="#426e86"/><stop offset="1" stopColor="#0c3049"/></linearGradient>
      <linearGradient id={`${id}-water`}><stop stopColor="#007b99"/><stop offset=".13" stopColor="#05adc2"/><stop offset=".34" stopColor="#1ac8d6"/><stop offset=".62" stopColor="#079fb5"/><stop offset=".86" stopColor="#21cbd8"/><stop offset="1" stopColor="#057b98"/></linearGradient>
      <linearGradient id={`${id}-reflection`}><stop stopColor="#effaff" stopOpacity="0"/><stop offset=".15" stopColor="#fff" stopOpacity=".62"/><stop offset=".24" stopColor="#fff" stopOpacity=".12"/><stop offset=".7" stopColor="#fff" stopOpacity="0"/><stop offset=".9" stopColor="#fff" stopOpacity=".35"/><stop offset="1" stopColor="#16475f" stopOpacity=".2"/></linearGradient>
      <linearGradient id={`${id}-rib`} x1="0" y1="0" x2="0" y2="1"><stop stopColor="#f1fbff"/><stop offset=".35" stopColor="#d4e8f1"/><stop offset=".65" stopColor="#779eaf"/><stop offset="1" stopColor="#49778e"/></linearGradient>
      <radialGradient id={`${id}-shadow`}><stop stopColor="#153b50" stopOpacity=".28"/><stop offset="1" stopColor="#153b50" stopOpacity="0"/></radialGradient>
      <clipPath id={`${id}-range`}><rect x="99" y="110" width="248" height="246"/></clipPath><clipPath id={`${id}-interior`}><path d={interior}/></clipPath>
      <mask id={`${id}-shine-mask`}><rect width="390" height="430" fill="white"/><path d="M107 124Q215 104 339 124" fill="none" stroke="black" strokeWidth="2"/></mask>
    </defs>
    <ellipse cx="223" cy="400" rx="139" ry="19" fill={url("shadow")}/>
    <g className="tank-scale" fill="currentColor" fontFamily="Arial,sans-serif" fontSize="14">
      <path d="M72 110H82M77 110V356M72 356H82" stroke="currentColor" strokeWidth="1.4" fill="none"/>
      {[0,20,40,60,80,100].map(n=><g key={n}><path d={`M70 ${356-n*2.46}H84`} stroke="currentColor" strokeWidth="1.2"/><text x="62" y={361-n*2.46} textAnchor="end" direction="ltr">{n}%</text></g>)}
      {p!==null&&<path data-level-marker="true" d={`M87 ${surfaceY-4}l7 4-7 4Z`} fill="#087e96"/>}
    </g>
    <path d="M122 359L120 389Q135 394 149 389L154 361M292 362L298 391Q312 394 324 387L321 358" fill={url("shell")} stroke="#6f93a8"/>
    <path d="M147 362L143 389L153 386L160 363M310 362L314 389L324 387L321 358" fill="#6e94a9"/>
    <ellipse cx="222" cy="361" rx="116" ry="27" fill="#93b2c4" stroke="#7599ae"/>
    <path d="M106 114Q113 93 151 83L169 68Q219 54 275 68L291 83Q334 94 338 114L338 352Q338 371 222 371Q106 371 106 352Z" fill={url("shell")} stroke="#8fafc2" strokeWidth="1.4"/>
    <path d="M107 111Q115 94 151 84L169 68Q219 55 275 68L292 84Q329 94 338 111Q223 92 107 111Z" fill={url("shoulder")}/>
    <path d="M144 87L145 70Q159 66 176 65L177 80M272 81V64L292 69L294 88" fill="#c9e0ec" stroke="#95b5c7"/>
    <path d="M180 66V51Q221 39 262 51V66Q223 60 180 66Z" fill={url("lid")} stroke="#739cb3"/>
    <ellipse cx="221" cy="51" rx="41" ry="8" fill="#24546f" stroke="#98bdce"/>
    {Array.from({length:11},(_,i)=><path key={i} d={`M${185+i*7} 52v11`} stroke="#86adbf" strokeOpacity={i%3===0?.65:.28} strokeWidth="1"/>)}
    <path d="M111 112Q222 94 334 112" stroke="#f4fbff" strokeWidth="3" fill="none"/>
    <g clipPath={url("interior")}>
      <g clipPath={url("range")}>{p!==null&&<g className="tank-water-level" style={{transform:`translateY(${surfaceY}px)`} as CSSProperties} data-water-fill="true">
        <rect x="99" y="0" width="248" height="290" fill={url("water")} fillOpacity=".94"/>
        <g className="tank-water-surface" style={{opacity:p===0?0:1}}><path d="M97 0Q139 -8 181 0T265 0T349 0V12H97Z" fill="#33d6df" fillOpacity=".8"/><path d="M97 0Q139 -8 181 0T265 0T349 0" stroke="#d9ffff" strokeWidth="2" fill="none"/><path d="M97 5Q150 -2 203 5T309 5T415 5" stroke="#78edf2" strokeOpacity=".6" strokeWidth="1.3" fill="none"/></g>
      </g>}</g>
      <rect x="104" y="95" width="236" height="280" fill={url("reflection")} mask={url("shine-mask")}/>
      <path d="M119 120V348" stroke="#fff" strokeOpacity=".4" strokeWidth="3"/>
      <path d="M324 117V348" stroke="#ecfaff" strokeOpacity=".45" strokeWidth="1.4"/>
    </g>
    {[145,202,259,316].map((y,i)=><g key={y}><path d={`M105 ${y+3}Q216 ${y-11} 340 ${y+3}`} stroke="#436f87" strokeOpacity=".28" strokeWidth="6" fill="none"/><path d={`M105 ${y}Q216 ${y-14} 340 ${y}`} stroke={url("rib")} strokeWidth="5" strokeLinecap="round" fill="none"/>{i<2&&<path d={`M192 ${y-7}H250`} stroke="#b2cbd9" strokeWidth="8"/>}</g>)}
    <g fill="#123f59" aria-hidden="true"><path d="M222 128C222 128 209 144 209 151a13 13 0 0 0 26 0c0-7-13-23-13-23Z" fill="none" stroke="#15465e" strokeWidth="2.3"/><path d="M212 151q5-5 10 0t10 0q-2 11-10 10t-10-10" fill="#12b8ce"/><text x="222" y="183" textAnchor="middle" fontFamily="Tahoma,sans-serif" fontSize="18" fontWeight="700">خزّان</text><text x="222" y="195" textAnchor="middle" fontFamily="Arial,sans-serif" fontSize="6.5" letterSpacing="2">KHAZZAN</text></g>
    <path d="M106 351Q222 371 338 351V361Q222 385 106 361Z" fill={url("shoulder")} stroke="#99b9c9"/>
    <path d="M108 352Q222 372 336 352" stroke="#f4fcff" strokeWidth="2.5" fill="none"/>
    {p===null&&<g><rect x="190" y="266" width="64" height="32" rx="16" fill="#e7f1f6" fillOpacity=".9"/><text x="222" y="288" textAnchor="middle" fill="#57788a" fontSize="23">—</text></g>}
  </svg>;
}
