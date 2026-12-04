export type ReadingState = "waiting" | "ready" | "stale" | "invalid";
export interface LatestReading {ts:string;fill_pct:number;volume_l:number;level_mm:number}
export function readingState(latest:LatestReading|null|undefined,now=Date.now(),staleMs=15*60*1000):ReadingState {
 if(!latest)return "waiting";
 const time=Date.parse(latest.ts);
 if(!Number.isFinite(time)||time>now+60000||!Number.isFinite(latest.fill_pct)||latest.fill_pct<0||latest.fill_pct>100||!Number.isFinite(latest.volume_l)||latest.volume_l<0||!Number.isFinite(latest.level_mm)||latest.level_mm<0)return "invalid";
 return now-time>staleMs?"stale":"ready";
}
export function batteryVoltage(mv:number|null|undefined):number|null{return typeof mv==="number"&&Number.isFinite(mv)&&mv>0?mv/1000:null;}
export function resolveApiUrl(path:string,origin:string,isDevelopment:boolean):string{
 if(!path.startsWith("/")||path.startsWith("//"))throw new Error("Invalid API path");
 const configured=origin.trim().replace(/\/$/,"");
 if(!configured){if(!isDevelopment)throw new Error("API_NOT_CONFIGURED: configure a public HTTPS API origin");return `/api/v1${path}`;}
 let url:URL;try{url=new URL(configured);}catch{throw new Error("Invalid API origin");}
 const local=["localhost","127.0.0.1","[::1]"].includes(url.hostname);
 if(url.username||url.password||url.search||url.hash||url.pathname!=="/"||(!isDevelopment&&local)||(url.protocol!=="https:"&&!(isDevelopment&&local&&url.protocol==="http:")))throw new Error("API origin must use HTTPS without a path or credentials");
 return `${url.origin}/api/v1${path}`;
}
