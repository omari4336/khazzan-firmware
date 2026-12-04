import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// /api is proxied to the FastAPI backend (http://backend:8000 inside docker compose)
const target = process.env.VITE_API_PROXY ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { host: true, port: 5173, proxy: { "/api": { target, changeOrigin: true } } },
  preview: { port: 5173, proxy: { "/api": { target, changeOrigin: true } } },
});
