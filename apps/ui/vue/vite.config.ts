import { fileURLToPath, URL } from "node:url";
import tailwind from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  plugins: [vue(), tailwind()],
  // Keep the brand image on the app origin under Tauri's self-only CSP.
  build: { assetsInlineLimit: 0 },
  server: {
    host: "localhost",
    port: 1420,
    strictPort: true,
    proxy: { "/api": {
      target: process.env.AGENT_API_URL || "http://127.0.0.1:8000",
      // Only a direct loopback request may access the desktop credential store.
      configure(proxy) {
        proxy.on("proxyReq", req => req.removeHeader("x-orbit-local"));
      },
      rewrite: path => path.slice(4),
    } },
  },
});
