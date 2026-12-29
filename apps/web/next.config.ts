import type { NextConfig } from "next"

const exportPilot = process.env.KESTREL_WEB_EXPORT === "1"
const config: NextConfig = {
  ...(exportPilot ? {output: "export" as const} : {}),
  poweredByHeader: false,
  devIndicators: false,
  experimental: { cpus: 2 },
  ...(!exportPilot ? { async headers() {
    return [{
      source: "/:path*",
      headers: [
        {key: "Referrer-Policy", value: "no-referrer"},
        {key: "X-Content-Type-Options", value: "nosniff"},
        {key: "X-Frame-Options", value: "DENY"},
        {key: "Content-Security-Policy", value: "default-src 'self'; connect-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"},
      ],
    }]
  }} : {}),
}
export default config
