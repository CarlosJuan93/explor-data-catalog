import { defineConfig } from "vite";

export default defineConfig({
  root: "src",
  // The connector entities in ../rayfin import these packages; keep a single copy.
  resolve: {
    dedupe: ["@microsoft/rayfin-core", "@microsoft/rayfin-connectors", "@microsoft/rayfin-lib"],
  },
  build: {
    outDir: "../dist",
    emptyOutDir: true,
  },
});
