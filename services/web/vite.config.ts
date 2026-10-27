// The web of IntelliLight (milestone 11, D-046). `npm run dev` proxies the Backend of
// `kubectl port-forward svc/backend 8080` in namespace platform.
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 1000 }, // leaflet and recharts in one bundle
  server: {
    proxy: {
      "/api": "http://localhost:8080",
      "/ws": { target: "ws://localhost:8080", ws: true },
    },
  },
});
