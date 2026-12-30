import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { VitePWA } from "vite-plugin-pwa";

const apiTarget = process.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

const proxyConfig = {
  "/auth": apiTarget,
  "/consents": apiTarget,
  "/triage": apiTarget,
  "/facilities": apiTarget,
  "/emergency": apiTarget,
  "/schemes": apiTarget,
  "/cases": apiTarget,
  "/households": apiTarget,
  "/sync": apiTarget,
  "/admin/rules": apiTarget,
  "/admin/staff": apiTarget,
  "/admin/facilities": apiTarget,
  "/admin/schemes": apiTarget,
  "/admin/audit": apiTarget,
  "/clinician/cases": apiTarget,
  "/clinician/vignettes": apiTarget,
  "/asha/dashboard": apiTarget,
  "/health": apiTarget,
  "/trust-summary": apiTarget,
};

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: [
        "brand/favicon.ico",
        "brand/logo-icon.svg",
        "brand/icon-192.png",
        "brand/icon-512.png",
        "brand/icon-512-maskable.png",
        "brand/og-image.png",
      ],
      manifest: {
        name: "ArogyaPath — Rural Care Navigation",
        short_name: "ArogyaPath",
        description: "Bilingual Tamil/English emergency & care navigation prototype",
        theme_color: "#0B5D6B",
        background_color: "#F7FAFC",
        display: "standalone",
        start_url: "/app",
        icons: [
          {
            src: "brand/icon-192.png",
            sizes: "192x192",
            type: "image/png",
            purpose: "any",
          },
          {
            src: "brand/icon-512.png",
            sizes: "512x512",
            type: "image/png",
            purpose: "any",
          },
          {
            src: "brand/icon-512-maskable.png",
            sizes: "512x512",
            type: "image/png",
            purpose: "maskable",
          },
          {
            src: "brand/logo-icon.svg",
            sizes: "any",
            type: "image/svg+xml",
            purpose: "any",
          },
        ],
      },
      workbox: {
        globPatterns: ["**/*.{js,css,html,svg,png,json,woff2}"],
        navigateFallback: "/index.html",
        runtimeCaching: [
          {
            urlPattern: ({ url }) =>
              url.pathname.startsWith("/emergency/nearest") ||
              url.pathname.startsWith("/facilities/"),
            handler: "NetworkFirst",
            options: {
              cacheName: "arogyapath-facilities-cache",
              networkTimeoutSeconds: 3,
              expiration: {
                maxEntries: 30,
                maxAgeSeconds: 60 * 60 * 24 * 7,
              },
            },
          },
        ],
      },
    }),
  ],
  server: {
    port: 5173,
    proxy: proxyConfig,
  },
  preview: {
    port: 4173,
    proxy: proxyConfig,
  },
});
