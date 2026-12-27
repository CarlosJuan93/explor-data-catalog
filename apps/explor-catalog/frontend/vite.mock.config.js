import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

// Development server with mocked data (no Fabric tenant needed): npm run dev:mock
export default defineConfig({
  root: "src",
  server: { port: 5173 },
  resolve: {
    alias: [
      {
        find: "./services/rayfin-client.js",
        replacement: fileURLToPath(new URL("./dev/mock-client.js", import.meta.url)),
      },
    ],
  },
});
