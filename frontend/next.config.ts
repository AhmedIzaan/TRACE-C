import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // A second dev server on the same folder needs its own build directory.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  // Optional: API_PROXY=http://localhost:8002 serves the API from this origin at /api-proxy (no CORS entry needed).
  async rewrites() {
    return process.env.API_PROXY ? [{ source: "/api-proxy/:path*", destination: `${process.env.API_PROXY}/:path*` }] : [];
  },
  cacheComponents: true,
  partialPrefetching: true,
};

export default nextConfig;
