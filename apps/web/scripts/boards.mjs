// Isolated Mac K31. Identities enter only on stdin. Do not record network traffic or traces.
import { chromium, expect } from "@playwright/test"
import { readFileSync } from "node:fs"
import { randomUUID } from "node:crypto"
import assert from "node:assert/strict"

const { origin, owner, viewer, phase, operations = [] } = JSON.parse(readFileSync(0, "utf8"))
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d{4,5}$/)
const { turns, paired } = JSON.parse(readFileSync("../../eval/sales/v1/critical.json", "utf8"))
const [, monthly, rank, fixed, board, denied] = turns
const journey = phase === "journey"
const observed = new Set()
// Emit operation names only. Never print requests, responses, URLs, headers or browser errors.
function observe(response) {
  const path = new URL(response.url()).pathname
  if (!path.startsWith("/v1/") || !response.ok()) return
  const normalized = path.replace(/\/[0-9a-f-]{36}(?=\/|$)/g, "/{}")
  for (const [name, method, template, status] of operations)
    if (
      method === response.request().method() &&
      normalized === template &&
      status === response.status()
    )
      observed.add(name)
}
const button = (page, name) => page.getByRole("button", { name, exact: true })
const browser = await chromium.launch({ channel: "chrome", headless: phase !== "desktop" })
let stage = "open",
  blocked = 0,
  errors = 0,
  checkedBars = 0,
  rejectedSwaps = 0
function passed(next) {
  console.log("PASS K31 " + stage)
  stage = next
}
async function open(token, path = "/") {
  const ctx = await browser.newContext({
    viewport: { width: 1210, height: 850 },
    serviceWorkers: "block",
    acceptDownloads: false,
  })
  await ctx.route("**/*", (route) => {
    if (new URL(route.request().url()).origin === origin) return route.continue()
    blocked++
    return route.abort()
  })
  const page = await ctx.newPage()
  page.on("response", observe)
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

function checkBars(bars, horizontal, prior) {
  const expected = rank.expected.rows.flatMap(([id, current], i) => {
    const previous = fixed.expected.rows[i][1]
    return [...(prior ? [] : [[id, 2025, current]]), [id, 2024, previous]]
  })
  assert.equal(bars.length, expected.length)
  let end = -1
  for (const [i, [id, year, amount]] of expected.entries()) {
    const { title, fill, x, y, width, height, visible } = bars[i]
    assert.equal(title, id + " · " + year + " · INR " + amount)
    assert.equal(fill, year === 2025 ? "#136158" : "#d89549")
    assert(visible && width > 0 && height > 0)
    // The frozen chart uses an INR 100 axis, even in the 2024-only view.
    const length = Number(amount) * (horizontal ? 5.4 : 2.2)
    assert(Math.abs((horizontal ? width : height) - length) < 0.01)
    assert(Math.abs(horizontal ? x - 54 : 240 - (y + height)) < 0.01)
    const start = horizontal ? y : x
    const left = (horizontal ? 20 : 54) + (horizontal ? 44 : 108) * Math.floor(i / (prior ? 1 : 2))
    assert(start >= left && start > end)
    end = start + (horizontal ? height : width)
    assert(end <= left + (horizontal ? 44 : 108))
  }
}

async function geometry(section, horizontal, prior) {
  const svg = section.locator("svg")
  await expect(svg.locator("text")).toHaveText([
    "0",
    "20",
    "40",
    "60",
    "80",
    "100",
    "A",
    "B",
    "C",
    "D",
    "E",
  ])
  const bars = await svg.locator("rect").evaluateAll((nodes) =>
    nodes.map((node) => {
      const { x, y, width, height } = node.getBBox()
      const visible = node.checkVisibility({ opacityProperty: true, visibilityProperty: true })
      return {
        x,
        y,
        width,
        height,
        visible,
        title: node.querySelector("title")?.textContent,
        fill: node.getAttribute("fill"),
      }
    }),
  )
  checkBars(bars, horizontal, prior)
  checkedBars += bars.length
  // Exchange A and B lengths within a series, preserving the baseline and the total.
  // Use a detached copy so the display and saved chart are never changed.
  const changed = structuredClone(bars)
  const a = changed[0],
    b = changed[prior ? 1 : 2]
  for (const key of horizontal ? ["width"] : ["height", "y"]) {
    const saved = a[key]
    a[key] = b[key]
    b[key] = saved
  }
  assert.throws(() => checkBars(changed, horizontal, prior), assert.AssertionError)
  rejectedSwaps++
}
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
  await geometry(section, rev === 2, prior)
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
  const input = page.getByLabel("Question", { exact: true })
  await expect(input).toBeEnabled()
  await input.fill(text)
  await button(page, "Ask").click()
  await expect(article(page, text).getByRole("status")).toHaveText(status, { timeout: 20000 })
}
async function noLeak(page) {
  const stored = await page.evaluate(() =>
    JSON.stringify([localStorage, sessionStorage, document.cookie, location.href]),
  )
  assert(![owner, viewer, "350.00", "180.00", "product_id"].some((v) => v && stored.includes(v)))
}
async function verifyTable(page, expected) {
  const rows = page.locator(".results tbody tr")
  await expect(rows).toHaveCount(expected.length)
  for (const [i, row] of expected.entries()) {
    await expect(rows.nth(i).locator("td,th")).toHaveText(row.map((value) => value ?? "Unavailable"))
  }
  await button(page, "Close results").click()
}
async function verifyAnswer(page, turn) {
  await submit(page, turn.input, "succeeded")
  const card = article(page, turn.input)
  if (turn.expected.total)
    await expect(card.locator(".answer")).toContainText("INR " + turn.expected.total)
  await button(card, "View results").click()
  await verifyTable(page, turn.expected.rows ?? [[turn.expected.total]])
}
async function analysis() {
  const page = await open(owner)
  await page.getByLabel("Thread name").fill("Private comparison")
  await page.getByRole("button", { name: /New thread/ }).click()
  for (const turn of turns.slice(0, 4)) {
    stage = turn.id
    await verifyAnswer(page, turn)
  }
  await expect(button(page, "Create private dashboard")).toBeEnabled()
  await noLeak(page)
  await button(page, "Sign out").click()
  await expect(page.getByRole("article")).toHaveCount(0)
}
async function branches(page) {
  stage = "T6 denial and T7 restoration"
  await button(page, "Close preview").click()
  await submit(page, denied.input, "denied")
  await expect(article(page, denied.input)).not.toContainText(/INR|[0-9]+\.00/)
  await button(article(page, monthly.input), "Fork here").click()
  const restored = page.getByRole("region", { name: "Restored state" })
  await expect(restored).toContainText("2025-01-01 to before 2026-01-01")
  await expect(restored).toContainText("2024-01-01 to before 2025-01-01")
  await button(page, "View restored results").click()
  await verifyTable(page, monthly.expected.rows)
  await button(page, "Original").click()
  stage = "independent prior ranking"
  await button(article(page, rank.input), "Fork here").click()
  await expect(restored).toBeVisible()
  await verifyAnswer(page, paired[0])
  await button(page, "Original").click()
  await button(article(page, board.input), "Open private preview").click()
  await inspect(page, 1)
}
async function clarification(page) {
  stage = "clarification and cancellation"
  const question = "Show India sales in 2025."
  await page.getByLabel("Thread name").fill("Clarification")
  await page.getByRole("button", { name: /New thread/ }).click()
  await expect(page.getByRole("heading", { name: "Clarification", exact: true })).toBeVisible()
  await submit(page, question, "needs_input")
  const card = article(page, question)
  await page.getByLabel("Clarification", { exact: true }).fill("Net revenue.")
  await button(page, "Reply").click()
  await expect(card.getByRole("status")).toHaveText("succeeded", { timeout: 15000 })
  await expect(card.locator(".answer")).toContainText("INR 400.00")
  await button(card, "Report incorrect value").click()
  await expect(page.getByText("Incorrect value reported")).toBeVisible()
  await page.getByLabel("Thread name").fill("Cancellation")
  await page.getByRole("button", { name: /New thread/ }).click()
  await expect(page.getByRole("heading", { name: "Cancellation", exact: true })).toBeVisible()
  await submit(page, question, "needs_input")
  await button(card, "Cancel request").click()
  await expect(card.getByRole("status")).toHaveText("cancelled")
  await expect(card.locator(".answer,table")).toHaveCount(0)
}
async function savedConversation() {
  const page = await open(owner)
  await button(page, "Private comparison").click()
  await expect(article(page, fixed.input)).toBeVisible()
  await expect(button(page, "Create private dashboard")).toBeEnabled()
  return page
}
async function workspace() {
  const page = await savedConversation()
  await button(page, "Create private dashboard").scrollIntoViewIfNeeded()
  await noLeak(page)
  if (phase === "desktop") {
    // Never perform a mutation for the operator. Close on logout, tab close or the hard limit.
    try {
      await page.getByLabel("Test session token").waitFor({ state: "visible", timeout: 600000 })
    } catch (err) {
      if (!page.isClosed() && err.name !== "TimeoutError") throw err
    }
  } else {
    await button(page, "Sign out").click()
    await expect(page.getByLabel("Test session token")).toBeVisible()
    await expect(page.locator("svg,table,article")).toHaveCount(0)
    await noLeak(page)
  }
}
async function dashboards() {
  const page = await savedConversation()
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
  if (journey) await branches(page)
  passed("ordered 350 and 180 at 1210 and 390")
  await page.setViewportSize({ width: 390, height: 844 })
  await inspect(page, 1)
  await button(page, "2024 only").click()
  await inspect(page, 1, true)
  await button(page, "Both years").click()
  await page.setViewportSize({ width: 1210, height: 850 })
  if (journey) {
    await button(page, "2024 only").click()
    await inspect(page, 1, true)
    await button(page, "Both years").click()
  }
  passed("private horizontal copy")
  await button(page, "Edit product chart").click()
  await button(page, "Save horizontal copy").click()
  await expect(article(page, board.edit).getByRole("status")).toHaveText("succeeded", {
    timeout: 20000,
  })
  assert.equal(changes, 1)
  await button(article(page, board.input), "Open private preview").click()
  await inspect(page, 2)
  if (journey) {
    await button(page, "2024 only").click()
    await inspect(page, 2, true)
    await button(page, "Both years").click()
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await inspect(page, 2)
  if (journey) {
    await button(page, "2024 only").click()
    await inspect(page, 2, true)
    await button(page, "Both years").click()
  }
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
  if (journey) {
    await expect(article(page, fixed.input)).toBeVisible()
    await clarification(page)
  } else {
    passed("T6 denial and T7 earlier branch")
    await submit(page, denied.input, "denied")
    await expect(article(page, denied.input)).not.toContainText(/INR|[0-9]+\.00/)
    await button(article(page, monthly.input), "Fork here").click()
    await button(page, "View restored results").click()
    await expect(page.locator(".results tbody tr")).toHaveCount(monthly.expected.rows.length)
  }
  await noLeak(page)
  passed("owner direct navigation")
  const direct = await open(owner, path)
  await inspect(direct, 3)
  if (journey) {
    await direct.setViewportSize({ width: 390, height: 844 })
    await inspect(direct, 3)
    await button(direct, "2024 only").click()
    await inspect(direct, 3, true)
  }
  await noLeak(direct)
  passed("excluded direct navigation")
  const other = await open(viewer, path)
  await expect(other.getByLabel("Test session token")).toBeVisible({ timeout: 13000 })
  await expect(other.locator("svg,table,article")).toHaveCount(0)
  await expect(other.locator("body")).not.toContainText(/350\.00|180\.00/)
  await noLeak(other)
}
try {
  if (phase === "analysis") await analysis()
  else if (phase === "desktop" || phase === "check") await workspace()
  else await dashboards()
  assert.equal(errors + blocked, 0)
  if (journey) console.log("PASS K31 bars " + checkedBars + " rejected swaps " + rejectedSwaps)
  for (const name of observed) console.log("ROUTE " + name)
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
