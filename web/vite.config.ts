import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/v1": process.env.AODEV_API_ORIGIN ?? "http://127.0.0.1:8000" },
  },
  test: { include: ["src/**/*.test.{js,ts,tsx}"] },
});
