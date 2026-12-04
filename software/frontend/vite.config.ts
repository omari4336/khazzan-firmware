import {defineConfig,loadEnv} from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
export default defineConfig(({command,mode})=>{
 const env=loadEnv(mode,process.cwd(),"");const origin=env.VITE_API_BASE_URL?.trim();
 if(origin){const u=new URL(origin);const local=["localhost","127.0.0.1","[::1]"].includes(u.hostname);if(u.username||u.password||u.search||u.hash||u.pathname!=="/"||(u.protocol!=="https:"&&!(command==="serve"&&local&&u.protocol==="http:"))||(command==="build"&&local))throw new Error("VITE_API_BASE_URL must be a public HTTPS origin without path, credentials or query.");}
 for(const key of Object.keys(env)){if(key.startsWith("VITE_")&&/(?:SECRET|PASSWORD|TOKEN|API_KEY|DATABASE)/i.test(key))throw new Error(`Private value must not be exposed through ${key}`);}
 const target=env.VITE_API_PROXY||"http://127.0.0.1:8000";
 return {plugins:[react(),tailwindcss()],server:{host:"127.0.0.1",port:5174,strictPort:true,proxy:{"/api":{target,changeOrigin:true}}},preview:{host:"127.0.0.1",port:4174,strictPort:true,proxy:{"/api":{target,changeOrigin:true}}},build:{sourcemap:false,rollupOptions:{output:{manualChunks(id){if(id.includes("/node_modules/recharts/")||id.includes("/node_modules/@recharts/")||id.includes("/node_modules/d3-"))return "charts";if(id.includes("/node_modules/react")||id.includes("/node_modules/scheduler/"))return "react";}}}}};
});
