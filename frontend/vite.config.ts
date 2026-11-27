import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: process.env.CONDUCTOR_BACKEND ?? "http://127.0.0.1:8000", rewrite: path => path.replace(/^\/api/, "") } },
  },
  test: { environment: "jsdom", setupFiles: ["./src/test/setup.ts"] },
});
