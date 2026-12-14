import type { NextConfig } from "next";

const secure = process.env.CODEMIND_SECURE_COOKIES === "true";

// Static security headers. The Content-Security-Policy is per-request (nonce based) and is set in src/proxy.ts.
const securityHeaders = [
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()" },
  ...(secure ? [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }] : []),
];

const config: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
  async redirects() {
    // The FastAPI GitHub OAuth callback redirects to {FRONTEND_URL}/import?github=connected.
    return [{ source: "/import", destination: "/repositories/import", permanent: false }];
  },
};

export default config;
