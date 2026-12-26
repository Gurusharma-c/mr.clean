import path from "path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backendTarget = process.env.VITE_API_TARGET || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api/ai": { target: backendTarget, changeOrigin: true },
      "/datasets": {
        target: backendTarget,
        changeOrigin: true,
      },
      "/compare": {
        target: backendTarget,
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 4173,
    proxy: {
      "/api/ai": { target: backendTarget, changeOrigin: true },
      "/datasets": {
        target: backendTarget,
        changeOrigin: true,
      },
      "/compare": {
        target: backendTarget,
        changeOrigin: true,
      },
    },
  },
});
