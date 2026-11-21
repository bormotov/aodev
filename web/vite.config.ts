import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/v1": process.env.AODEV_API_ORIGIN ?? "http://127.0.0.1:8000",
      "/web-config.js": process.env.AODEV_API_ORIGIN ?? "http://127.0.0.1:8000",
    },
  },
  define: {
    __UI_VERSION__: JSON.stringify(process.env.npm_package_version ?? "0.0.0"),
    __BUILD_TIME__: JSON.stringify(process.env.BUILD_TIME ?? undefined),
    __COMMIT__: JSON.stringify(process.env.COMMIT ?? undefined),
  },
  test: { include: ["src/**/*.test.{js,ts,tsx}"] },
});
