// The web of IntelliLight (milestone 11, D-046). `npm run dev` proxies the Backend of
// `kubectl port-forward svc/backend 8080` in namespace platform, or BACKEND_URL (`make ui-dev`).
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

declare const process: { env: Record<string, string | undefined> }; // no @types/node
const backend = process.env.BACKEND_URL ?? "http://localhost:8080";

export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 1000 }, // leaflet and recharts in one bundle
  server: {
    proxy: {
      "/api": backend,
      "/ws": { target: backend.replace(/^http/, "ws"), ws: true },
    },
  },
});
