import { defineConfig } from "@playwright/test";

// Smoke test against a running web app (default: local dev server) and its backend.
export default defineConfig({
  testDir: "./tests",
  timeout: 90_000,
  use: { baseURL: process.env.WEB_URL || "http://localhost:3000" },
});
