// Only the disposable, loopback development fixture configured by compose_admission.
import { chromium, expect } from "@playwright/test"
import { createHash } from "node:crypto"
import { isDeepStrictEqual } from "node:util"
import { readFileSync } from "node:fs"

const [origin] = process.argv.slice(2)
if (!/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(origin)) throw Error("Local fixture only")
const token = readFileSync(0, "ascii").trim()
const { turns } = JSON.parse(readFileSync("../../eval/sales/v1/critical.json", "utf8"))
const [, , rank, fixed, board] = turns
const browser = await chromium.launch({ channel: "chrome", headless: true })
let phase = "startup"
try {
  const context = await browser.newContext({ serviceWorkers: "block" })
  const page = await context.newPage()
  let failures = 0
  const attempted = new Map()
  page.on("pageerror", () => failures++)
  await page.route("**/*", async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin !== origin || url.href.includes(token)) {
      failures++
      return route.abort()
    }
    if (req.method() === "GET") return route.continue()
    const op = url.pathname.endsWith("/turns")
      ? "create"
      : url.pathname.endsWith("/revisions")
        ? "edit"
        : null
    if (!op || req.method() !== "POST") {
      failures++
      return route.abort()
    }
    const key = req.headers()["idempotency-key"]
    const body = req.postData()
    const before = attempted.get(op)
    if (
      !key ||
      !body ||
      (before &&
        (key !== before.key ||
          body !== before.body ||
          url.href !== before.target ||
          before.count !== 1))
    ) {
      failures++
      return route.abort()
    }
    // Keep the interceptor alive for the browser's full acknowledgement budget.
    const response = await route.fetch({ maxRetries: 0, maxRedirects: 0, timeout: 20000 })
    try {
      if (response.status() !== 202) {
        failures++
        return await route.fulfill({ response })
      }
      const ticket = await response.json()
      if (!before) {
        attempted.set(op, { key, body, target: url.href, ticket, count: 1 })
        // The real server has committed the admission. Only the browser loses its response.
        return await route.abort("connectionreset")
      }
      if (!isDeepStrictEqual(ticket, before.ticket)) failures++
      before.count++
      return await route.fulfill({ response })
    } finally {
      await response.dispose()
    }
  })
  page.setDefaultTimeout(10000)
  const button = (name, within = page) => within.getByRole("button", { name, exact: true })
  const article = (text) =>
    page.getByRole("article").filter({ has: page.getByRole("heading", { name: text, exact: true }) })
  await page.goto(origin)
  await page.getByLabel("Test session token").fill(token)
  await button("Open workspace").click()
  await button("Private comparison").click()
  for (const [op, revision, title] of [
    ["create", 1, board.input],
    ["edit", 2, board.edit],
  ]) {
    phase = op + "-submit"
    if (op === "create") await button("Create private dashboard").click()
    else {
      await button("Edit product chart").click()
      await button("Save horizontal copy").click()
    }
    phase = op + "-drop"
    await expect(button("Retry same request")).toBeEnabled({ timeout: 22000 })
    if (attempted.get(op)?.count !== 1 || failures) throw Error("Unexpected first admission")
    phase = op + "-retry"
    await button("Retry same request").click()
    const card = article(title)
    await expect(card.getByRole("status")).toHaveText("succeeded", { timeout: 22000 })
    if (attempted.get(op)?.count !== 2 || failures) throw Error("Replayed receipt did not match")
    phase = op + "-preview"
    await button("Open private preview", article(board.input)).click()
    const panel = page.getByRole("region", { name: "Private comparison" })
    await expect(panel.getByText("PRIVATE DRAFT · REVISION " + revision, { exact: true })).toBeVisible({
      timeout: 15000,
    })
    phase = op + "-totals"
    await expect(panel.locator(".legend strong")).toHaveText(["350.00", "180.00"])
    await expect(
      panel.getByRole("img", {
        name: revision === 2 ? "Horizontal revenue comparison" : "Revenue comparison",
        exact: true,
      }),
    ).toBeVisible()
    const products = panel.locator("tbody tr")
    await expect(products).toHaveCount(5)
    for (const [n, [name, value]] of rank.expected.rows.entries()) {
      await expect(products.nth(n).locator("th,td")).toHaveText([
        name,
        value,
        fixed.expected.rows[n][1],
      ])
    }
  }
  phase = "retire"
  const first = attempted.get("create"),
    second = attempted.get("edit")
  if (first.key === second.key || first.ticket.turn_id === second.ticket.turn_id || failures)
    throw Error("Invalid identity")
  await button("Sign out").click()
  await expect(page.locator("article,table,svg")).toHaveCount(0)
  const stored = await page.evaluate(() =>
    JSON.stringify([localStorage, sessionStorage, document.cookie]),
  )
  if (
    [token, first.key, second.key, first.body, second.body, "350.00"].some((item) =>
      stored.includes(item),
    )
  )
    throw Error("Browser persistence")
  // The Python parent compares these two commitments in memory. No browser key,
  // ticket, URL, body or credential leaves this process for the comparison.
  const digest = (action, revision, { key, ticket }) =>
    createHash("sha256")
      .update(
        JSON.stringify([
          action,
          revision,
          key,
          ticket.thread_id,
          ticket.branch_id,
          ticket.turn_id,
        ]),
      )
      .digest("hex")
  process.stdout.write(
    [digest("createTurn", 1, first), digest("reviseDashboard", 2, second)].join("\n"),
  )
} catch {
  console.error("HELD " + phase)
  process.exitCode = 1
} finally {
  await browser.close()
}
