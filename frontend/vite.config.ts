import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // In local development, send /api calls to the FastAPI server on port 8000.
    // On Vercel the same /api path is routed to the backend, so the code never changes.
    proxy: { "/api": "http://localhost:8000" },
  },
});
