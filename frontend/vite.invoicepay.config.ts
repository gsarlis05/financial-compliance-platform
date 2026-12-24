import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The Invoicing & Payroll app: its own page, address (5174) and build (dist-invoicepay).
export default defineConfig({
  root: "invoicepay",
  plugins: [react()],
  build: { outDir: "../dist-invoicepay", emptyOutDir: true },
  server: {
    port: 5174,
    strictPort: true,
    proxy: {
      "/api": "http://127.0.0.1:8001",
      "/auth": "http://127.0.0.1:8001",
    },
  },
});
