// K32. One approved year change, then read-only owner and excluded viewer sessions.
import { chromium, expect } from "@playwright/test"
import { readFileSync } from "node:fs"
import assert from "node:assert/strict"

const { origin, owner, viewer, phase } = JSON.parse(readFileSync(0, "utf8"))
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d{4,5}$/)
assert(phase === "period" && viewer && owner && owner !== viewer)
const browser = await chromium.launch({ channel: "chrome", headless: true })
let errors = 0
let stage = "period login"
const button = (page, name) => page.getByRole("button", { name, exact: true })
const article = (page, text) =>
  page.getByRole("article").filter({ has: page.getByRole("heading", { name: text, exact: true }) })
function passed(next) {
  console.log("PASS K31 " + stage)
  stage = next
}
async function open(token) {
  const ctx = await browser.newContext({ serviceWorkers: "block", acceptDownloads: false })
  await ctx.route("**/*", (route) => {
    if (new URL(route.request().url()).origin === origin) return route.continue()
    errors++
    return route.abort()
  })
  const page = await ctx.newPage()
  page.setDefaultTimeout(12000)
  page.on("pageerror", () => errors++)
  const initial = await page.goto(origin)
  assert.equal(initial.status(), 200)
  assert.match(initial.headers()["cache-control"], /no-store/)
  await expect(page.locator("table,article,svg")).toHaveCount(0)
  await page.getByLabel("Test session token").fill(token)
  const listing = page.waitForResponse(
    (r) => r.request().method() === "GET" && new URL(r.url()).pathname === "/v1/threads",
  )
  await button(page, "Open workspace").click()
  const response = await listing
  assert.equal(response.status(), 200)
  assert.match(response.headers()["cache-control"], /private.*no-store/)
  if (token === viewer) {
    const list = await response.json()
    assert.equal(list.items.length, 0)
    assert(!list.next_cursor)
  }
  return page
}
async function noLeak(page) {
  const stored = await page.evaluate(() =>
    JSON.stringify([localStorage, sessionStorage, document.cookie, location.href]),
  )
  assert(![owner, viewer, "350.00", "180.00", "product_id"].some((v) => stored.includes(v)))
}
async function verifyAnswer(page, sample, submit) {
  const { input, expected: { total } } = sample
  if (submit) {
    const field = page.getByLabel("Question", { exact: true })
    await expect(field).toBeEnabled()
    await field.fill(input)
    await button(page, "Ask").click()
  }
  const card = article(page, input)
  await expect(card.getByRole("status")).toHaveText("succeeded", { timeout: 20000 })
  await expect(card.locator(".answer")).toContainText("INR " + total)
  await button(card, "View results").click()
  const rows = page.locator(".results tbody tr")
  await expect(rows).toHaveCount(1)
  await expect(rows.locator("td,th")).toHaveText([total])
  await button(page, "Close results").click()
}
async function period() {
  // Keep the year-only proposal separate from the frozen, grouped T1–T7 path.
  const title = "Annual exclusion"
  const samples = [
    { input: "Show India net revenue in 2025 excluding product F.", expected: { total: "350.00" } },
    { input: "Keep these filters for 2024.", expected: { total: "180.00" } },
  ]
  let creates = 0
  let admitted = 0
  function count(request) {
    if (request.method() !== "POST") return
    const path = new URL(request.url()).pathname
    if (path === "/v1/threads") creates++
    else if (/^\/v1\/threads\/[0-9a-f-]{36}\/turns$/.test(path)) admitted++
    else errors++
  }
  const page = await open(owner)
  page.on("request", count)
  stage = "period exclusion"
  await page.getByLabel("Thread name").fill(title)
  await page.getByRole("button", { name: /New thread/ }).click()
  await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible()
  await verifyAnswer(page, samples[0], true)
  passed("period correction")
  await verifyAnswer(page, samples[1], true)
  assert.equal(creates, 1)
  assert.equal(admitted, 2)
  await noLeak(page)
  await button(page, "Sign out").click()
  await expect(page.locator("article,table")).toHaveCount(0)
  await noLeak(page)
  passed("period owner readback")
  const again = await open(owner)
  again.on("request", count)
  await button(again, title).click()
  await expect(again.getByRole("article")).toHaveCount(2)
  for (const sample of samples) await verifyAnswer(again, sample, false)
  await noLeak(again)
  await button(again, "Sign out").click()
  await expect(again.locator("article,table")).toHaveCount(0)
  assert.equal(creates, 1)
  assert.equal(admitted, 2)
  passed("period isolated viewer")
  const other = await open(viewer)
  await expect(button(other, "Sign out")).toBeVisible()
  await expect(button(other, title)).toHaveCount(0)
  await expect(other.locator("article,table")).toHaveCount(0)
  await expect(other.locator("body")).not.toContainText(/350\.00|180\.00/)
  await noLeak(other)
  await button(other, "Sign out").click()
  await expect(other.getByLabel("Test session token")).toBeVisible()
}
try {
  await period()
  assert.equal(errors, 0)
  passed("Chrome complete")
  console.log("PASS K31 Chrome complete")
} catch {
  console.log("FAIL K31 " + stage)
  process.exitCode = 1
} finally {
  await browser.close()
}
