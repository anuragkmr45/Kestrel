import type { NextConfig } from "next"

const exportPilot = process.env.KESTREL_WEB_EXPORT === "1"
const config: NextConfig = {
  ...(exportPilot ? { output: "export" as const } : {}),
  poweredByHeader: false,
  devIndicators: false,
  experimental: { cpus: 2 },
  ...(process.env.KESTREL_HOT_RELOAD === "1"
    ? {
        webpack: (configuration) => {
          // Keep the browser CSP intact. Dev source maps otherwise wrap every module in eval().
          configuration.plugins = configuration.plugins.filter(
            (plugin: object | null) => plugin?.constructor.name !== "EvalSourceMapDevToolPlugin",
          )
          return configuration
        },
      }
    : {}),
  ...(!exportPilot
    ? {
        async headers() {
          return [
            {
              source: "/:path*",
              headers: [
                { key: "Referrer-Policy", value: "no-referrer" },
                { key: "X-Content-Type-Options", value: "nosniff" },
                { key: "X-Frame-Options", value: "DENY" },
                {
                  key: "Content-Security-Policy",
                  value:
                    "default-src 'self'; connect-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                },
              ],
            },
          ]
        },
      }
    : {}),
}
export default config
