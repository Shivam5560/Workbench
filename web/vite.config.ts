import { defineConfig } from "vitest/config"
import react from "@vitejs/plugin-react"

const port = process.env.WORKBENCH_PORT ?? "4567"

export default defineConfig({
  plugins: [react()],
  build: { outDir: "../src/workbench/static", emptyOutDir: true },
  server: {
    // The backend only accepts Host 127.0.0.1:<port>, so the proxy sends exactly that.
    proxy: {
      "/api": {
        target: `http://127.0.0.1:${port}`,
        changeOrigin: false,
        headers: { host: `127.0.0.1:${port}` },
      },
    },
  },
  test: { environment: "jsdom" },
})
