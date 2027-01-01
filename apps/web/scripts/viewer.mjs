// R13. Keep actual browser HTTP caching enabled except in the explicitly delayed context.
import { chromium, expect } from "@playwright/test"
import assert from "node:assert/strict"
import { createInterface } from "node:readline"

const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
async function next() {
  const line = await input.next()
  assert(!line.done)
  return line.value
}
const { origin, path, owner, viewer } = JSON.parse(await next())
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d{4,5}$/)
assert.match(path, /^\/bi\/dashboard\/[a-f0-9-]{36}\/$/)
const browser = await chromium.launch({ channel: "chrome", headless: true })
let errors = 0
const pages = []
const field = (p) => p.getByLabel("Test session token")
const panel = (p) => p.getByRole("region", { name: "Private comparison" })
const button = (p, name) => p.getByRole("button", { name, exact: true })
function dashboard(r) {
  return new URL(r.url()).pathname.startsWith("/v1/dashboards/")
}
async function page() {
  const ctx = await browser.newContext({
    serviceWorkers: "block",
    viewport: { width: 1210, height: 860 },
  })
  const p = await ctx.newPage()
  pages.push(p)
  p.setDefaultTimeout(20000)
  p.on("pageerror", () => errors++)
  p.on("request", (r) => {
    if (new URL(r.url()).origin !== origin) errors++
  })
  p.on("response", (r) => {
    if (!dashboard(r)) return
    const h = r.headers()
    if (!/private.*no-store/.test(h["cache-control"])) errors++
    if (r.status() !== 200 && (h["kestrel-chart-orientation"] || h.link)) errors++
  })
  const response = await p.goto(origin + path)
  assert(response.status() === 200 && /no-store/.test(response.headers()["cache-control"]))
  await empty(p)
  return p
}
async function login(p, token, status = 200) {
  await field(p).fill(token)
  const sent = p.waitForResponse(dashboard)
  await button(p, "Open workspace").click()
  const result = await sent
  assert.equal(result.status(), status)
  if (status !== 200) {
    const problem = await result.json()
    assert(["action_denied", "not_found"].includes(problem.code))
    await empty(p)
  }
}
async function empty(p) {
  await expect(field(p)).toBeVisible({ timeout: 23000 })
  await expect(p.locator("svg,table,article")).toHaveCount(0)
  await expect(p.locator("body")).not.toContainText(/350\.00|180\.00|Retained products|Rank 3 of 5|Up INR/)
  const storage = await p.evaluate(async () =>
    JSON.stringify([
      localStorage,
      sessionStorage,
      document.cookie,
      await caches.keys(),
      await indexedDB.databases(),
      location.href,
    ]),
  )
  assert(![owner, viewer, "350.00", "180.00", "product_id", "Rank 3 of 5", "Up INR"].some((v) => storage.includes(v)))
}
async function visible(p, rev) {
  await expect(panel(p)).toContainText("REVISION " + rev, { timeout: 20000 })
  await expect(panel(p).locator("tbody th")).toHaveText(["A", "B", "C", "D", "E"])
  await expect(panel(p).locator(".legend strong")).toHaveText(["350.00", "180.00"])
  const detail = panel(p).locator(".product-focus")
  await expect(detail).toContainText("Select a bar")
  // Keep the row focused during the actual role withdrawal. Use both the
  // original vertical chart and edited horizontal copy without modifying BI.
  await panel(p).locator("svg rect").nth(4).click()
  await expect(detail).toContainText("Product C · Rank 3 of 5")
  await expect(detail).toContainText("Up INR 30.00")
  await expect(button(p, "Inspect product C")).toHaveAttribute("aria-pressed", "true")
}
async function cycle(p) {
  await button(p, "Back to conversations").click()
  await expect(p).toHaveURL(origin + "/")
  const sent = p.waitForResponse(dashboard)
  await p.goBack()
  assert.equal((await sent).status(), 200)
  await visible(p, 2)
}
try {
  const prior = await page()
  await login(prior, owner)
  await visible(prior, 1)
  console.log("first")
  assert.equal(await next(), "second")
  const current = await page()
  await login(current, owner)
  await visible(current, 2)
  await cycle(prior)
  const other = await page()
  await login(other, viewer, 404)
  await login(other, owner)
  await visible(other, 2)
  await button(other, "Sign out").click()
  await empty(other)
  await login(other, viewer, 404)
  console.log("warm")
  assert.equal(await next(), "delay")
  const delayed = await page()
  let release, seen
  const ready = new Promise((r) => {
    seen = r
  })
  const go = new Promise((r) => {
    release = r
  })
  let reads = 0
  await delayed.route("**/v1/results/**", async (route) => {
    if (++reads === 1) return route.continue()
    const response = await route.fetch({ maxRedirects: 0 })
    assert.equal(response.status(), 200)
    seen()
    await go
    await route.fulfill({ response })
  })
  await login(delayed, owner)
  await ready
  await expect(panel(delayed)).toHaveCount(0)
  const withdrawn = [prior, current, delayed].map((p) =>
    p.waitForResponse((r) => dashboard(r) && r.status() === 403, { timeout: 26000 }),
  )
  console.log("held")
  assert.equal(await next(), "revoke")
  const started = Date.now()
  release()
  await Promise.all(withdrawn)
  for (const p of pages) await empty(p)
  // History and the cached login shell must not revive an old view.
  await prior.goForward()
  await empty(prior)
  await prior.goBack()
  await empty(prior)
  await login(current, owner, 403)
  console.log("cleared " + (Date.now() - started))
  assert.equal(await next(), "restore")
  await login(current, owner, 404)
  for (const p of pages) await empty(p)
  assert.equal(errors, 0)
  assert.equal(reads, 2)
  console.log("stale")
  assert.equal(await next(), "end")
  console.log("done")
} catch (error) {
  const line = String(error.stack ?? "").match(/viewer\.mjs:(\d+):/)?.[1] ?? 0
  console.log("failure browser " + line)
  process.exitCode = 1
} finally {
  await browser.close()
  process.stdin.destroy()
}
