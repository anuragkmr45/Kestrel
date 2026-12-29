// Isolated Mac K31. Identities enter only on stdin. Do not record network traffic or traces.
import { chromium, expect } from "@playwright/test"
import { readFileSync } from "node:fs"
import { randomUUID } from "node:crypto"
import assert from "node:assert/strict"

const { origin, owner, viewer } = JSON.parse(readFileSync(0, "utf8"))
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d{4,5}$/)
const { turns } = JSON.parse(readFileSync("../../eval/sales/v1/critical.json", "utf8"))
const [, monthly, rank, fixed, board, denied] = turns
const button = (page, name) => page.getByRole("button", { name, exact: true })
const browser = await chromium.launch({ channel: "chrome", headless: true })
let stage = "open",
  blocked = 0,
  errors = 0
function passed(next) {
  console.log("PASS K31 " + stage)
  stage = next
}
async function open(token, path = "/") {
  const ctx = await browser.newContext({
    viewport: { width: 1210, height: 850 },
    serviceWorkers: "block",
  })
  await ctx.route("**/*", (route) => {
    if (new URL(route.request().url()).origin === origin) return route.continue()
    blocked++
    return route.abort()
  })
  const page = await ctx.newPage()
  page.on("pageerror", () => errors++)
  page.setDefaultTimeout(12000)
  const initial = await page.goto(origin + path)
  assert.equal(initial.status(), 200)
  assert.match(initial.headers()["cache-control"], /no-store/)
  await expect(page.locator("table,article,svg")).toHaveCount(0)
  const authorized = path === "/" ? null : readDashboard(page)
  await page.getByLabel("Test session token").fill(token)
  await button(page, "Open workspace").click()
  if (authorized) {
    const answer = await authorized
    assert.equal(answer.status(), token === viewer ? 404 : 200)
    assert.match(answer.headers()["cache-control"], /private.*no-store/)
    if (token === viewer) {
      assert(!answer.headers().link && !answer.headers()["kestrel-chart-orientation"])
      assert.equal((await answer.json()).code, "not_found")
    }
  }
  return page
}
function readDashboard(page) {
  return page.waitForResponse(
    (r) =>
      r.request().method() === "GET" &&
      /^\/v1\/dashboards\/[0-9a-f-]{36}$/.test(new URL(r.url()).pathname),
  )
}
const article = (page, text) =>
  page.getByRole("article").filter({ has: page.getByRole("heading", { name: text, exact: true }) })
const panel = (page) => page.getByRole("region", { name: "Private comparison" })
async function inspect(page, rev, prior = false) {
  const section = panel(page)
  await expect(section.getByText("PRIVATE DRAFT · REVISION " + rev, { exact: true })).toBeVisible({
    timeout: 15000,
  })
  await expect(
    section.getByRole("img", {
      name: rev === 2 ? "Horizontal revenue comparison" : "Revenue comparison",
      exact: true,
    }),
  ).toBeVisible()
  await expect(section.locator("rect")).toHaveCount(prior ? 5 : 10)
  const rows = section.locator("tbody tr")
  await expect(rows).toHaveCount(5)
  for (const [i, [product, left]] of rank.expected.rows.entries()) {
    const right = fixed.expected.rows[i][1]
    await expect(rows.nth(i).locator("th,td")).toHaveText(
      prior ? [product, right] : [product, left, right],
    )
  }
  await expect(section.locator(".legend strong")).toHaveText(prior ? ["180.00"] : ["350.00", "180.00"])
  assert(await section.evaluate((node) => node.scrollWidth <= node.clientWidth + 1))
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  if (process.env.KESTREL_QA_CAPTURE === "1" && !prior) {
    await section.screenshot({
      path: "../../.private/k31-" + rev + "-" + page.viewportSize().width + ".png",
    })
  }
}
async function submit(page, text, status) {
  await page.getByLabel("Question", { exact: true }).fill(text)
  await button(page, "Ask").click()
  await expect(article(page, text).getByRole("status")).toHaveText(status, { timeout: 20000 })
}
async function noLeak(page) {
  const stored = await page.evaluate(() =>
    JSON.stringify([localStorage, sessionStorage, document.cookie, location.href]),
  )
  assert(![owner, viewer, "350.00", "180.00", "product_id"].some((v) => stored.includes(v)))
}
try {
  const page = await open(owner)
  await button(page, "Private comparison").click()
  await expect(article(page, fixed.input)).toBeVisible()
  passed("private creation")
  let creation = 0,
    changes = 0
  page.on("request", (r) => {
    if (r.method() !== "POST") return
    const path = new URL(r.url()).pathname
    if (path.endsWith("/turns")) creation++
    if (path.endsWith("/revisions")) changes++
  })
  await button(page, "Create private dashboard").click()
  await expect(article(page, board.input).getByRole("status")).toHaveText("succeeded", {
    timeout: 20000,
  })
  assert.equal(creation, 1)
  await button(article(page, board.input), "Open private preview").click()
  await inspect(page, 1)
  const path = await panel(page).getByRole("link").getAttribute("href")
  assert.match(path, /^\/bi\/dashboard\/[0-9a-f-]{36}\/$/)
  passed("ordered 350 and 180 at 1210 and 390")
  await page.setViewportSize({ width: 390, height: 844 })
  await inspect(page, 1)
  await button(page, "2024 only").click()
  await inspect(page, 1, true)
  await button(page, "Both years").click()
  await page.setViewportSize({ width: 1210, height: 850 })
  passed("private horizontal copy")
  await button(page, "Edit product chart").click()
  await button(page, "Save horizontal copy").click()
  await expect(article(page, board.edit).getByRole("status")).toHaveText("succeeded", {
    timeout: 20000,
  })
  assert.equal(changes, 1)
  await button(article(page, board.input), "Open private preview").click()
  await inspect(page, 2)
  await page.setViewportSize({ width: 390, height: 844 })
  await inspect(page, 2)
  await page.setViewportSize({ width: 1210, height: 850 })
  passed("stale edit conflict")
  // Admit a separate current edit, then deliver the original stale command unmodified.
  let intervened = false
  await page.route(
    "**/revisions",
    async (route) => {
      try {
        const r = route.request()
        const data = r.postDataJSON()
        assert.equal(data.base_revision, 2)
        assert.equal(data.expected_version, 6)
        const headers = { authorization: "Bearer " + owner }
        const receipt = await page.request.post(r.url(), {
          data,
          headers: { ...headers, "idempotency-key": randomUUID() },
          maxRedirects: 0,
        })
        assert.equal(receipt.status(), 202)
        const ticket = await receipt.json()
        assert.match(ticket.turn_id, /^[0-9a-f-]{36}$/)
        await expect
          .poll(
            async () => {
              const answer = await page.request.get(origin + "/v1/turns/" + ticket.turn_id, {
                headers,
                maxRedirects: 0,
              })
              return (await answer.json()).status
            },
            { timeout: 15000 },
          )
          .toBe("succeeded")
        intervened = true
        await route.continue()
      } catch {
        await route.abort()
      }
    },
    { times: 1 },
  )
  await button(page, "Edit product chart").click()
  const stale = page.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/revisions"),
    { timeout: 24000 },
  )
  await button(page, "Save vertical copy").click()
  const conflict = await stale
  assert.equal(conflict.status(), 409)
  assert.equal((await conflict.json()).code, "revision_conflict")
  passed("conflict message and reload")
  await expect(page.locator("main").getByRole("alert")).toContainText(
    /dashboard changed|branch or dashboard/i,
    {
      timeout: 20000,
    },
  )
  assert(intervened)
  await expect(panel(page)).toHaveCount(0)
  await button(page, "Reload dashboard").click()
  await inspect(page, 3)
  assert.equal(changes, 2)
  passed("logical link to latest revision")
  await panel(page).getByRole("link").click()
  await expect(page).toHaveURL(origin + path)
  await inspect(page, 3)
  await noLeak(page)
  passed("back and forward reauthorize")
  await page.goBack()
  await expect(page).toHaveURL(origin + "/")
  await expect(panel(page)).toHaveCount(0)
  await expect(button(page, "Private comparison")).toBeVisible()
  const renewed = readDashboard(page)
  await page.goForward()
  assert.equal((await renewed).status(), 200)
  await inspect(page, 3)
  await expect(page).toHaveURL(origin + path)
  await button(page, "Back to conversations").click()
  await button(page, "Private comparison").click()
  passed("T6 denial and T7 earlier branch")
  await submit(page, denied.input, "denied")
  await expect(article(page, denied.input)).not.toContainText(/INR|[0-9]+\.00/)
  await button(article(page, monthly.input), "Fork here").click()
  await button(page, "View restored results").click()
  await expect(page.locator(".results tbody tr")).toHaveCount(monthly.expected.rows.length)
  await noLeak(page)
  passed("owner direct navigation")
  const direct = await open(owner, path)
  await inspect(direct, 3)
  await noLeak(direct)
  passed("excluded direct navigation")
  const other = await open(viewer, path)
  await expect(other.getByLabel("Test session token")).toBeVisible({ timeout: 13000 })
  await expect(other.locator("svg,table,article")).toHaveCount(0)
  await expect(other.locator("body")).not.toContainText(/350\.00|180\.00/)
  await noLeak(other)
  assert.equal(errors + blocked, 0)
  passed("Chrome complete")
  console.log("PASS K31 Chrome complete")
} catch (err) {
  console.log("FAIL K31 " + stage)
  if (process.env.KESTREL_QA_DEBUG === "1") {
    const frame = String(err.stack || "").match(/boards\.mjs:(\d+):/)
    console.log("FAIL K31 local line " + (frame?.[1] ?? "unknown"))
  }
  process.exitCode = 1
} finally {
  await browser.close()
}
