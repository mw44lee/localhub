import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// mode "demo" = GitHub Pages 체험판 (npm run build:demo). 파이썬은 브라우저 워커에서 실행된다.
export default defineConfig(({ mode }) => {
  const demo = mode === "demo";
  return {
    plugins: [react(), tailwindcss()],
    base: demo ? "./" : "/",
    publicDir: demo ? "public-demo" : "public",
    define: { __BUILD_ID__: JSON.stringify(Date.now().toString(36)) },
    build: { outDir: demo ? "dist-demo" : "dist", emptyOutDir: true },
    server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
  };
});
