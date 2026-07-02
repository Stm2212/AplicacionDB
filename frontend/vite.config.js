import { defineConfig } from "vite";

export default defineConfig({
  root: ".",
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
  server: {
    proxy: {
      "/api": "http://localhost:3001",
      "/health": "http://localhost:3001",
      "/metrics": "http://localhost:3001",
    },
  },
  test: {
    environment: "jsdom",
    include: ["**/*.test.js"],
    globals: true,
  },
});
