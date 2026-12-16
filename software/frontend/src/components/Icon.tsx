import type { CSSProperties, ReactNode } from "react";
export type IconName = "drop"|"home"|"tank"|"chart"|"bell"|"settings"|"flask"|"logout"|"wifi"|"clock"|"refresh"|"arrow"|"check"|"help"|"chip"|"battery"|"sun"|"sd"|"spark"|"close"|"menu"|"shield"|"moon";
const paths: Record<IconName, ReactNode> = {
 drop:<><path d="M12 3C9 7 5 11 5 15a7 7 0 0 0 14 0c0-4-4-8-7-12Z"/><path d="M6 15q3-3 6 0t6 0"/></>,
 home:<><path d="m3 10 9-7 9 7M5 9v12h14V9M9 21v-8h6v8"/></>,
 tank:<><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0M4 18c0 4 16 4 16 0"/></>,
 chart:<><path d="M3 3v18h18M7 15l4-5 4 3 6-8"/></>,
 bell:<><path d="M5 10a7 7 0 0 1 14 0c0 7 3 7 3 8H2c0-1 3-1 3-8M9 21h6"/></>,
 settings:<><path d="M9.661 4.350 L10.436 2.123 L13.564 2.123 L14.339 4.350 L15.756 4.936 L17.878 3.910 L20.090 6.122 L19.064 8.244 L19.650 9.661 L21.877 10.436 L21.877 13.564 L19.650 14.339 L19.064 15.756 L20.090 17.878 L17.878 20.090 L15.756 19.064 L14.339 19.650 L13.564 21.877 L10.436 21.877 L9.661 19.650 L8.244 19.064 L6.122 20.090 L3.910 17.878 L4.936 15.756 L4.350 14.339 L2.123 13.564 L2.123 10.436 L4.350 9.661 L4.936 8.244 L3.910 6.122 L6.122 3.910 L8.244 4.936Z"/><circle cx="12" cy="12" r="3.5"/></>,
 flask:<><path d="M8 2h8M9 2v7L3 19q-1 3 3 3h12q4 0 3-3L15 9V2M7 14h10"/></>,
 logout:<><path d="M9 3H3v18h6M10 12h12m-4-4 4 4-4 4"/></>,
 wifi:<><path d="M2 8a16 16 0 0 1 20 0M5 12a11 11 0 0 1 14 0M8 16a6 6 0 0 1 8 0"/><circle cx="12" cy="20" r="1"/></>,
 clock:<><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
 refresh:<><path d="M20 7a9 9 0 1 0 1 9M20 2v6h-6"/></>,
 arrow:<path d="M4 12h16m-6-6 6 6-6 6"/>,
 check:<path d="m5 12 4 4L20 5"/>,
 help:<><circle cx="12" cy="12" r="9"/><path d="M9 8a3 3 0 0 1 6 1c0 2-3 2-3 5M12 17v1"/></>,
 chip:<><rect x="6" y="6" width="12" height="12" rx="3"/><path d="M9 1v5m6-5v5M9 18v5m6-5v5M1 9h5m-5 6h5m12-6h5m-5 6h5"/></>,
 battery:<><rect x="2" y="6" width="18" height="12" rx="3"/><path d="M23 10v4M6 10v4"/></>,
 sun:<><circle cx="12" cy="12" r="4"/><path d="M12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2"/></>,
 sd:<><path d="M6 2h12l3 4v16H3V6Z M7 4v5m4-5v5m4-5v5M7 15h10v4H7Z"/></>,
 spark:<><path d="m12 2 3 7 7 3-7 3-3 7-3-7-7-3 7-3Z"/></>,
 close:<path d="m6 6 12 12M6 18 18 6"/>,menu:<path d="M3 6h18M3 12h18M3 18h18"/>,
 moon:<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z"/>,
 shield:<><path d="m12 2 9 4v6c0 5-6 9-9 10-3-1-9-5-9-10V6Z"/><path d="m7 12 3 3 7-7"/></>,
};
export default function Icon({name,size=22,style,className=""}:{name:IconName;size?:number;style?:CSSProperties;className?:string}){return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={className} style={style}>{paths[name]}</svg>}
