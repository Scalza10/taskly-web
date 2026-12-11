import { defineConfig } from "vite";

// The second half of `npm run build`: the knight for the card in Claude and Duet, as one classic script with
// three inside, since a card can't load files. After the page's build, which empties the folder and lists the
// page's files for the service worker: this one isn't the page's, so it stays out of that list.
export default defineConfig({
  publicDir: false,
  build: {
    outDir: "../taskly/static/card",
    emptyOutDir: true,
    chunkSizeWarningLimit: 600,
    lib: { entry: "src/card.ts", formats: ["iife"], name: "tasklyCard", fileName: () => "knight.js" },
  },
});
