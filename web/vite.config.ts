import { defineConfig } from "vite";

export default defineConfig({
  build: { assetsDir: "static" },
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": "http://127.0.0.1:8765",
      "^/spaces/[^/]+/api(?:/|$)": "http://127.0.0.1:8765",
    },
  },
});
