import {useSyncExternalStore} from "react";

/** Light / dark theme. "system" follows prefers-color-scheme; index.html applies it before first paint. */
export type ThemePref="system"|"light"|"dark";
const KEY="khazzan.theme";
const media=window.matchMedia("(prefers-color-scheme: dark)");
const listeners=new Set<()=>void>();

function read():ThemePref{try{const v=localStorage.getItem(KEY);return v==="light"||v==="dark"?v:"system";}catch{return "system";}}
let pref=read();
const resolve=(p:ThemePref)=>p==="system"?(media.matches?"dark":"light"):p;

function apply(){
 const theme=resolve(pref),root=document.documentElement;
 root.dataset.theme=theme;root.style.colorScheme=theme;
 document.querySelector('meta[name="theme-color"]')?.setAttribute("content",theme==="dark"?"#0b1216":"#f4f7f8");
 listeners.forEach(l=>l());
}
export function setThemePref(p:ThemePref){
 pref=p;
 try{if(p==="system")localStorage.removeItem(KEY);else localStorage.setItem(KEY,p);}catch{/* private mode: keep in memory */}
 apply();
}
media.addEventListener("change",()=>{if(pref==="system")apply();});
apply();

export function useTheme(){
 const snap=useSyncExternalStore(cb=>{listeners.add(cb);return()=>{listeners.delete(cb);};},()=>`${pref}:${resolve(pref)}`);
 const [p,theme]=snap.split(":") as [ThemePref,"light"|"dark"];
 return {pref:p,theme,setPref:setThemePref,toggle:()=>setThemePref(theme==="dark"?"light":"dark")};
}
