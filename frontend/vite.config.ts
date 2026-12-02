import { defineConfig } from "vitest/config";
import { viteStaticCopy } from "vite-plugin-static-copy";

export default defineConfig({
  base: "./",
  build: { rollupOptions: { input: { index: "index.html", export: "export.html" } } },
  plugins: [
    viteStaticCopy({
      targets: ["Workers", "ThirdParty", "Assets", "Widgets"].map((folder) => ({
        src: `node_modules/cesium/Build/Cesium/${folder}/**/*`,
        dest: `cesium/${folder}`,
        rename: { stripBase: 5 },
      })),
    }),
  ],
  define: { CESIUM_BASE_URL: JSON.stringify("./cesium") },
  server: { proxy: { "/api": "http://localhost:8001" } },
  test: { environment: "node" },
});
