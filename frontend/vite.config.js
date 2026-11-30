import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const here = dirname(fileURLToPath(import.meta.url));

/**
 * Locate a file inside an installed package by walking up for
 * node_modules. Deliberately avoids require.resolve: maplibre-gl
 * publishes no CommonJS "exports" entry, so require.resolve throws.
 */
function findInNodeModules(relativePath) {
  let directory = here;
  for (let depth = 0; depth < 6; depth += 1) {
    const candidate = join(directory, "node_modules", relativePath);
    if (existsSync(candidate)) return candidate;
    directory = resolve(directory, "..");
  }
  return null;
}

/**
 * Ship MapLibre's web worker alongside the bundle.
 *
 * MapLibre resolves its worker at RUNTIME as
 *     new URL("./maplibre-gl-worker.mjs", import.meta.url)
 * relative to its own module. Because that path is built from a string
 * rather than a static import, no bundler traces it, so the file is
 * never emitted and the worker fails to load.
 *
 * The failure is quiet and easy to miss: markers are plain DOM elements
 * and keep working, but MapLibre parses every GeoJSON source inside that
 * worker -- so the density heatmap renders blank with nothing but a
 * console warning. This plugin copies the worker next to the emitted
 * MapLibre chunk so the runtime URL resolves.
 */
function maplibreWorker() {
  return {
    name: "maplibre-worker-asset",
    apply: "build",
    closeBundle() {
      const worker = findInNodeModules("maplibre-gl/dist/maplibre-gl-worker.mjs");
      if (!worker) {
        this.warn(
          "maplibre-gl-worker.mjs not found - GeoJSON sources and the " +
          "density heatmap will not render"
        );
        return;
      }
      const target = join(here, "dist", "assets");
      mkdirSync(target, { recursive: true });
      copyFileSync(worker, join(target, "maplibre-gl-worker.mjs"));
    },
  };
}

export default defineConfig({
  plugins: [react(), maplibreWorker()],

  build: {
    rollupOptions: {
      output: {
        // MapLibre is large and changes rarely; its own chunk keeps the
        // app bundle small, and the worker above is copied beside it.
        manualChunks: { "maplibre-gl": ["maplibre-gl"] },
      },
    },
    chunkSizeWarningLimit: 1200,
  },

  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.js"],
    css: false,
  },
});
