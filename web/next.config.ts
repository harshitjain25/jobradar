import type { NextConfig } from "next";

// The browser calls /api/... on this site, and Next.js forwards it to the FastAPI server.
// So the dashboard needs no CORS setup and no hard-coded API address in the browser code.
const API_URL = process.env.API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;
