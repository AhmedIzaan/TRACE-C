import type { NextConfig } from "next";

// Security headers for the screens (T10.6). The API sets its own (backend/app/security.py). The policy allows this site's scripts and styles, the API for data, and images
// from the API (page previews, logos); nothing may frame the app. Next.js writes small inline scripts and styles, so those two allow 'unsafe-inline'; in development the
// hot-reload tooling also needs 'unsafe-eval' and a websocket, so the policy is sent only for a production build.
const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
// Match the backend's S3_PUBLIC_ENDPOINT so browsers can use signed upload URLs.
const uploadOrigin = new URL(process.env.NEXT_PUBLIC_S3_UPLOAD_URL ?? "http://localhost:8333").origin;
const production = process.env.NODE_ENV === "production";
// A relative API path (a reverse proxy on this same origin) is already covered by 'self'; a bare path is not a valid policy source.
const apiSource = api.startsWith("/") ? "" : api;
const policy = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  `img-src 'self' data: blob: ${apiSource}`,
  `connect-src 'self' ${apiSource} ${uploadOrigin}`,
  "font-src 'self' data:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  // A second dev server on the same folder needs its own build directory.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  // Optional: API_PROXY=http://localhost:8002 serves the API from this origin at /api-proxy (no CORS entry needed).
  async rewrites() {
    return process.env.API_PROXY ? [{ source: "/api-proxy/:path*", destination: `${process.env.API_PROXY}/:path*` }] : [];
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
        ...(production ? [{ key: "Content-Security-Policy", value: policy }, { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }] : []),
      ],
    }];
  },
  cacheComponents: true,
  partialPrefetching: true,
};

export default nextConfig;
