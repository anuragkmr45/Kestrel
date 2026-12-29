// R13. Hold a completed response at the browser boundary and observe every panel insertion.
import { chromium, expect } from "@playwright/test"
import assert from "node:assert/strict"
import { createInterface } from "node:readline"
const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
async function next() {
  const line = await input.next()
  assert(!line.done)
  return line.value
}
const { origin, owner } = JSON.parse(await next())
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d{4,5}$/)
const browser = await chromium.launch({ channel: "chrome", headless: true })
let writes = 0,
  errors = 0
const button = (p, name) => p.getByRole("button", { name, exact: true }).first()
const panel = (p) => p.getByRole("region", { name: "Private comparison" })
async function chat() {
  const page = await browser.newPage({ serviceWorkers: "block" })
  page.setDefaultTimeout(15000)
  page.on("pageerror", () => errors++)
  page.on("request", (r) => {
    if (new URL(r.url()).origin !== origin) errors++
    if (r.method() !== "GET") writes++
  })
  await page.goto(origin)
  await page.getByLabel("Test session token").fill(owner)
  await button(page, "Open workspace").click()
  await button(page, "Private comparison").click()
  await expect(button(page, "Open private preview")).toBeEnabled()
  await page.evaluate(() => {
    window.panels = 0
    const sel = '[aria-label="Private comparison"]'
    new MutationObserver((changes) => {
      for (const event of changes)
        for (const node of event.addedNodes)
          if (node.nodeType === 1 && (node.matches(sel) || node.querySelector(sel))) window.panels++
    }).observe(document, { subtree: true, childList: true })
  })
  return page
}
async function delay(page, skip) {
  let start,
    release,
    done,
    observed = 0
  const ready = new Promise((r) => (start = r))
  const unblock = new Promise((r) => (release = r))
  const complete = new Promise((r) => (done = r))
  const url = "**/v1/dashboards/*"
  async function intercept(route) {
    if (++observed <= skip) return route.continue()
    const r = await route.fetch({ maxRedirects: 0 })
    assert.equal(r.status(), 200)
    assert.equal((await r.json()).revision, 2)
    start()
    const offline = await unblock
    try {
      if (offline) await route.abort("failed")
      else await route.fulfill({ response: r })
    } finally {
      done()
    }
  }
  await page.route(url, intercept)
  if (skip) await button(page, "Open private preview").click()
  await ready
  return async (offline = false) => {
    release(offline)
    await complete
    await page.unroute(url, intercept)
    assert.equal(observed, skip + 1)
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
  }
}
async function concealed(page, expected) {
  await expect(page.getByRole("region", { name: "Private conversation" })).toBeVisible()
  await expect(page.locator("article,svg,table")).toHaveCount(0)
  await expect(page.locator("main")).not.toContainText(/350\.00|180\.00/)
  assert.equal(await page.evaluate(() => window.panels), expected)
}
// Headless Chrome keeps background tabs visible. Exercise the real event listeners
// with explicit DOM visibility transitions, separately from native history traversal.
async function visibility(page, hidden) {
  await page.evaluate((value) => {
    Object.defineProperty(document, "hidden", { value, configurable: true })
    Object.defineProperty(document, "visibilityState", {
      value: value ? "hidden" : "visible",
      configurable: true,
    })
    document.dispatchEvent(new Event("visibilitychange"))
  }, hidden)
}
try {
  const history = await chat()
  await history.evaluate(() => window.history.pushState(null, "", "#review"))
  for (const move of ["goBack", "goForward"]) {
    const reply = await delay(history, 1)
    await history[move]()
    await concealed(history, 0)
    await reply()
    await concealed(history, 0)
    await button(history, "Refresh branch").click()
    await expect(button(history, "Open private preview")).toBeEnabled()
  }
  console.log("history")
  await button(history, "Open private preview").click()
  await expect(panel(history).locator(".legend strong")).toHaveText(["350.00", "180.00"])
  const then = Date.now()
  const fail = await delay(history, 0)
  await expect(history.getByText("Checking private dashboard access…", { exact: true })).toBeVisible()
  await expect(panel(history)).toHaveCount(0)
  await expect(history.locator("svg,table")).toHaveCount(0)
  const elapsed = Date.now() - then
  assert(elapsed < 23000 && elapsed > 10000)
  await fail(true)
  await concealed(history, 1)
  console.log("checked " + elapsed)
  await history.close()
  const first = await chat(),
    second = await chat()
  const before = await delay(first, 1)
  const after = await delay(second, 1)
  for (const page of [first, second]) {
    await visibility(page, true)
    await concealed(page, 0)
  }
  console.log("hidden")
  assert.equal(await next(), "revoked")
  await visibility(first, false)
  await before()
  await concealed(first, 0)
  console.log("released")
  assert.equal(await next(), "restored")
  await visibility(second, false)
  await after()
  for (const page of [first, second]) {
    await concealed(page, 0)
    const answer = page.waitForResponse(
      (r) => new URL(r.url()).pathname.endsWith("/turns") && r.status() === 200,
    )
    await button(page, "Refresh branch").click()
    assert.equal((await (await answer).json()).items.length, 0)
    await expect(page.getByRole("article")).toHaveCount(0)
    assert.equal(await page.evaluate(() => window.panels), 0)
  }
  assert.equal(writes + errors, 0)
  console.log("clear")
  assert.equal(await next(), "end")
  console.log("done")
} catch (error) {
  const line = String(error.stack ?? "").match(/pending\.mjs:(\d+):/)?.[1] ?? 0
  console.log("failure pending " + line)
  process.exitCode = 1
} finally {
  await browser.close()
  process.stdin.destroy()
}
