// Kestrel local synthetic web gateway. Only the published loopback origin reaches this service.
import { createServer, request } from "node:http"
import { readFileSync, createReadStream, statSync } from "node:fs"
import { spawn } from "node:child_process"
import { createHash } from "node:crypto"
import { extname } from "node:path"

const dev = process.argv[2] === "development"
const port = process.env.KESTREL_WEB_PORT || "3080"
if (
  !/^\d{4,5}$/.test(port) ||
  +port < 1024 ||
  +port > 65535 ||
  process.env.KESTREL_ENVIRONMENT !== "development"
)
  throw Error("Invalid development origin")
const host = "127.0.0.1:" + port
const origin = "http://" + host
const socketPath = "/run/kestrel/http/api.sock"
const next = dev
  ? spawn(
      process.execPath,
      [
        "node_modules/next/dist/bin/next",
        "dev",
        "--hostname",
        "127.0.0.1",
        "--port",
        "3082",
        "--webpack",
      ],
      { stdio: "inherit", env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" } },
    )
  : null
const index = dev ? "" : readFileSync("out/index.html", "utf8")
const hashes = [
  ...new Set(
    Array.from(index.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi))
      .filter((m) => m[1])
      .map((m) => "'sha256-" + createHash("sha256").update(m[1]).digest("base64") + "'"),
  ),
]
const policy =
  "default-src 'self'; connect-src 'self'; script-src 'self' " +
  hashes.join(" ") +
  "; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
const headers = {
  "Cache-Control": "private, no-store",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "X-Content-Type-Options": "nosniff",
  "Cross-Origin-Resource-Policy": "same-origin",
  ...(dev ? {} : { "Content-Security-Policy": policy }),
}
// A cold context opens several parallel connections. Retaining them after
// startup can exhaust all 96 slots before the next group loads its scripts.
// Close only static requests. Leave API responses, SSE and hot reload alone.
const staticHeaders = { ...headers, Connection: "close" }
const types = {
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".woff2": "font/woff2",
  ".svg": "image/svg+xml",
}
function fail(res, status) {
  if (res.headersSent) return res.destroy()
  res.writeHead(status, headers).end()
}
function local(req) {
  return (
    req.headersDistinct.host?.length === 1 &&
    req.headers.host === host &&
    (!req.headers.origin || req.headers.origin === origin) &&
    (!req.headers["sec-fetch-site"] ||
      ["none", "same-origin"].includes(req.headers["sec-fetch-site"])) &&
    /^\/(?!\/)/.test(req.url) &&
    !req.url.includes("\\") &&
    !req.url.includes("..")
  )
}
function proxy(req, res, api) {
  const passed = { host: api ? "127.0.0.1" : host }
  for (const key of api
    ? [
        "authorization",
        "last-event-id",
        "idempotency-key",
        "if-match",
        "content-type",
        "content-encoding",
        "accept",
        "content-length",
      ]
    : ["accept", "content-type", "content-length", "rsc", "next-router-state-tree", "next-url"]) {
    const values = req.headersDistinct[key] || []
    if (values.length > 1) return fail(res, 400)
    if (values.length) passed[key] = values[0]
  }
  passed["accept-encoding"] = "identity"
  const upstream = request(
    {
      ...(api ? { socketPath } : { host: "127.0.0.1", port: 3082 }),
      method: req.method,
      path: req.url,
      headers: passed,
      agent: false,
    },
    (r) => {
      const outgoing = { ...headers }
      for (const k of [
        "content-type",
        "x-request-id",
        "retry-after",
        "etag",
        "content-security-policy",
        "www-authenticate",
        "vary",
      ]) {
        if (r.headers[k]) outgoing[k] = r.headers[k]
      }
      if (api && r.statusCode === 200 && /^\/v1\/dashboards\/[0-9a-f-]{36}$/.test(req.url)) {
        const via = r.headers.link
        const orientation = r.headers["kestrel-chart-orientation"]
        if (
          /^<\/v1\/turns\/[0-9a-f-]{36}>; rel="via"$/.test(via || "") &&
          ["horizontal", "vertical"].includes(orientation)
        ) {
          outgoing.link = via
          outgoing["kestrel-chart-orientation"] = orientation
        }
      }
      res.writeHead(r.statusCode, outgoing)
      r.on("error", () => res.destroy())
      r.pipe(res)
    },
  )
  upstream.on("error", () => fail(res, 503))
  upstream.setTimeout(45000, () => upstream.destroy())
  req.on("error", () => upstream.destroy())
  res.on("close", () => upstream.destroy())
  req.pipe(upstream)
}
const server = createServer(
  { maxHeaderSize: 16384, headersTimeout: 10000, requestTimeout: 20000 },
  (req, res) => {
    if (!local(req)) return fail(res, 403)
    const path = req.url.split("?")[0]
    if (path.startsWith("/v1/") || path === "/readyz") {
      if (!["GET", "POST"].includes(req.method)) return fail(res, 405)
      if (Number(req.headers["content-length"] || 0) > 65536) return fail(res, 413)
      return proxy(req, res, true)
    }
    if (!["GET", "HEAD"].includes(req.method)) return fail(res, 405)
    if (path === "/healthz")
      return res
        .writeHead(200, { ...headers, "Content-Type": "application/json" })
        .end('{"status":"ready"}')
    if (path === "/favicon.ico") return res.writeHead(204, headers).end()
    // Return only the public login shell. No dashboard data or raw Superset redirect.
    if (/^\/bi\/dashboard\/[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\/$/.test(req.url)) {
      if (dev) {
        req.url = "/"
        return proxy(req, res, false)
      }
      return res.writeHead(200, { ...staticHeaders, "Content-Type": "text/html; charset=utf-8" }).end(index)
    }
    if (dev)
      return path === "/" || path.startsWith("/_next/static/") ? proxy(req, res, false) : fail(res, 404)
    if (path === "/")
      return res.writeHead(200, { ...staticHeaders, "Content-Type": "text/html; charset=utf-8" }).end(index)
    if (!/^\/_next\/static\/[A-Za-z0-9_.~@\/-]+$/.test(path) || !Object.hasOwn(types, extname(path)))
      return fail(res, 404)
    const file = "out" + path
    if (!statSync(file, { throwIfNoEntry: false })?.isFile()) return fail(res, 404)
    res.writeHead(200, { ...staticHeaders, "Content-Type": types[extname(file)] })
    createReadStream(file)
      .on("error", () => res.destroy())
      .pipe(res)
  },
)
server.maxConnections = 96
server.on("clientError", (_, socket) => socket.destroy())
if (dev) {
  next.once("exit", () => {
    if (server.listening) process.exit(1)
  })
  server.on("upgrade", (req, socket, initial) => {
    if (
      !local(req) ||
      req.headers.origin !== origin ||
      req.method !== "GET" ||
      req.url.split("?")[0] !== "/_next/hmr" ||
      req.headers.upgrade?.toLowerCase() !== "websocket" ||
      req.headers["sec-websocket-version"] !== "13" ||
      !/^[a-zA-Z0-9+/]{22}==$/.test(req.headers["sec-websocket-key"] || "")
    )
      return socket.destroy()
    const channel = request({
      host: "127.0.0.1",
      port: 3082,
      path: req.url,
      agent: false,
      headers: {
        host,
        origin,
        connection: "Upgrade",
        upgrade: "websocket",
        "sec-websocket-version": "13",
        "sec-websocket-key": req.headers["sec-websocket-key"],
      },
    })
    channel.once("upgrade", (res, remote, head) => {
      const accept = res.headers["sec-websocket-accept"] || ""
      if (res.statusCode !== 101 || !/^[a-zA-Z0-9+/]{27}=$/.test(accept)) {
        remote.destroy()
        return socket.destroy()
      }
      socket.write(
        "HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Accept: " +
          accept +
          "\r\n\r\n",
      )
      if (initial.length) remote.write(initial)
      if (head.length) socket.write(head)
      remote.on("error", () => socket.destroy()).on("close", () => socket.destroy())
      socket.on("close", () => remote.destroy())
      socket.pipe(remote).pipe(socket)
    })
    channel.on("error", () => socket.destroy()).on("response", () => socket.destroy())
    socket.on("error", () => channel.destroy())
    channel.end()
  })
}
server.listen(3080, "0.0.0.0")
function shutdown() {
  next?.kill("SIGTERM")
  server.close(() => process.exit(0))
  setTimeout(() => process.exit(1), 5000).unref()
}
process.once("SIGTERM", shutdown)
process.once("SIGINT", shutdown)
