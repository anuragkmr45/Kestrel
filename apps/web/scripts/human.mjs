// Dedicated local analyst window. No credential arguments, traces, shared profile or auto-renewal.
import { chromium } from "@playwright/test"
import { readFileSync } from "node:fs"
import assert from "node:assert/strict"

const origin = "http://127.0.0.1:3180"
let browser
try {
  let token = readFileSync(0, "ascii")
  assert(token.length <= 4096 && /^[\w-]+\.[\w-]+\.[\w-]+$/.test(token))
  // The API checks the signature and scope. This deadline only shortens the browser lifetime.
  const { exp, iat } = JSON.parse(Buffer.from(token.split(".")[1], "base64url"))
  assert(Number.isSafeInteger(exp) && Number.isSafeInteger(iat) && exp - iat === 900)
  const end = Math.min(exp * 1000, Date.now() + 900000)
  assert(end > Date.now() + 20000)
  browser = await chromium.launch({ channel: "chrome", headless: false })
  const context = await browser.newContext({
    viewport: null,
    serviceWorkers: "block",
    acceptDownloads: false,
  })
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin ? route.continue() : route.abort(),
  )
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const first = await page.goto(origin + "/")
  assert(first.status() === 200 && /no-store/.test(first.headers()["cache-control"]))
  assert(page.url() === origin + "/")
  const field = page.getByLabel("Test session token")
  await field.fill(token)
  token = ""
  const [threads] = await Promise.all([
    page.waitForResponse((r) =>
      r.request().method() === "GET" && new URL(r.url()).pathname === "/v1/threads",
    ),
    page.getByRole("button", { name: "Open workspace", exact: true }).click(),
  ])
  assert(threads.status() === 200 && /no-store/.test(threads.headers()["cache-control"]))
  await page.getByLabel("Thread name").waitFor({ state: "visible" })
  try {
    await field.waitFor({ state: "visible", timeout: Math.max(1, end - Date.now()) })
  } catch (error) {
    if (!page.isClosed() && error.name !== "TimeoutError") throw error
  }
} catch {
  process.exitCode = 1
} finally {
  if (browser) await browser.close().catch(() => { process.exitCode = 1 })
}
