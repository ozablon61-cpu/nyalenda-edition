import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig({
  base: "/nyalenda-edition/",
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["icon.svg"],
      manifest: {
        name: "The Nyalenda Edition",
        short_name: "Nyalenda",
        description:
          "Complete daily broadsheet across Kisumu, Kenya, Africa, World, Medicine, Science, Earth, Tech, Film, Music, Style, Books & Culture.",
        theme_color: "#1a1816",
        background_color: "#f4efe4",
        display: "standalone",
        start_url: "/nyalenda-edition/",
        scope: "/nyalenda-edition/",
        icons: [
          {
            src: "icon.svg",
            sizes: "any",
            type: "image/svg+xml",
            purpose: "any",
          },
        ],
      },
      workbox: {
        globPatterns: ["**/*.{js,css,html,svg,png,ico,woff2}"],
        navigateFallbackDenylist: [/\/data\//],
        runtimeCaching: [
          {
            urlPattern: /\/data\/.*\.json$/i,
            handler: "NetworkFirst",
            options: {
              cacheName: "edition-data",
              networkTimeoutSeconds: 5,
              expiration: {
                maxEntries: 12,
                maxAgeSeconds: 60 * 60 * 24 * 6,
              },
            },
          },
          {
            urlPattern: ({ request }) => request.destination === "image",
            handler: "CacheFirst",
            options: {
              cacheName: "edition-images",
              expiration: {
                maxEntries: 120,
                maxAgeSeconds: 60 * 60 * 24 * 6,
              },
              cacheableResponse: {
                statuses: [0, 200],
              },
            },
          },
        ],
      },
    }),
  ],
});