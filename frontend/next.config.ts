import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Static export: `next build` emits plain HTML/CSS/JS into ./out, which the
  // FastAPI server mounts directly. There is deliberately no Node server and no
  // app/api directory in this project - FastAPI is the only backend.
  output: "export",
  images: { unoptimized: true },
};

export default nextConfig;
