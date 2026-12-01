import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import path from "node:path";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["grain.svg", "favicon.ico"],
      manifest: {
        name: "Bingery — Anime Discovery",
        short_name: "Bingery",
        description: "Discover, track, and rate anime.",
        theme_color: "#080510",
        background_color: "#080510",
        display: "standalone",
        start_url: "/",
        icons: [
          { src: "/star-gaze-192.png", sizes: "192x192", type: "image/png" },
          { src: "/star-gaze-512.png", sizes: "512x512", type: "image/png" },
          {
            src: "/star-gaze-maskable-512.png",
            sizes: "512x512",
            type: "image/png",
            purpose: "maskable",
          },
        ],
      },
      workbox: {
        globPatterns: ["**/*.{js,css,html,svg,png,webp,woff2}"],
        // Load the animation when its panel approaches the viewport.
        globIgnores: ["**/taste-robot-motion-*.webp"],
        navigateFallbackDenylist: [/^\/api/],
      },
    }),
  ],
  resolve: {
    alias: { "@": path.resolve(__dirname, "src") },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:5000", changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
    // No public source maps in the shipped bundle — they expose the full
    // unminified source. Flip on locally when debugging a prod build.
    sourcemap: false,
  },
});
