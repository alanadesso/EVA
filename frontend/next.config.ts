import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // EVA is wrapped in Capacitor later -> ship as a static SPA bundle.
  // This disables middleware, rewrites/proxies, and Request-reading Route Handlers.
  output: "export",
  images: {
    // No Next.js Image Optimization server in a static export.
    unoptimized: true,
  },
  // Emit `/en/index.html` style folders so a static host / Capacitor shell
  // can serve directory routes cleanly.
  trailingSlash: true,
};

export default nextConfig;
