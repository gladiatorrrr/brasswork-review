// Vite builds the React app into brasswork/app/static/dist, which FastAPI serves.
// The built files are committed, so running the app needs Python only, not Node.
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../brasswork/app/static/dist",
    emptyOutDir: true,
  },
  // `npm run dev`: hot-reloading dev server on :5173 that passes API calls to the Python app on :8000.
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/export": "http://127.0.0.1:8000",
    },
  },
});
