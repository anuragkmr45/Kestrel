import { expect, test } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"

const wire = JSON.parse(readFileSync("../../examples/api/cohort.json", "utf8"))
const turn = wire[7].response.payload
const board = { ...wire[8].response.payload, title: "India · Retained products (INR)" }

for (const [orientation, width] of [
  ["vertical", 1210],
  ["horizontal", 390],
  ["vertical", 320],
] as const) {
  test("read-only product inspection " + orientation + " at " + width, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 844 })
    const fixed = {
      ...wire[4].response.payload,
      expires_at: new Date(Date.now() + 86400000).toISOString(),
    }
    // Exact changes include zero, a missing observation and a one-paisa drop.
    fixed.rows = [["A", "50.00"], ["B", "80.00"], ["C", "70.01"], ["D", "0.00"], ["E", null]]
    const ranked = {
      ...fixed,
      result_id: fixed.analysis.cohort.result_id,
      analysis: {
        ...fixed.analysis,
        cohort: undefined,
        period: { start: "2025-01-01", end_exclusive: "2026-01-01" },
        population: "rank",
        top_n: 5,
      },
      rows: [["A", "90.00"], ["B", "80.00"], ["C", "70.00"], ["D", "60.00"], ["E", "50.00"]],
    }
    const reads: string[] = []
    let revoked = false
    await page.route("**/v1/**", async (route) => {
      const req = route.request()
      expect(req.method()).toBe("GET")
      const path = new URL(req.url()).pathname
      if (path === "/v1/dashboards/" + board.dashboard_id) {
        reads.push("dashboard")
        if (revoked)
          return route.fulfill({
            status: 403,
            json: { code: "action_denied", request_id: randomUUID(), detail: "Access denied" },
          })
        return route.fulfill({
          json: board,
          headers: {
            link: "</v1/turns/" + turn.turn_id + '>; rel="via"',
            "kestrel-chart-orientation": orientation,
          },
        })
      }
      if (path === "/v1/turns/" + turn.turn_id) {
        reads.push("turn")
        return route.fulfill({ json: turn })
      }
      for (const [name, doc] of [["ranked", ranked], ["fixed", fixed]] as const) {
        if (path === "/v1/results/" + doc.result_id) {
          reads.push(name)
          return route.fulfill({ json: doc })
        }
      }
      throw Error("unexpected service read")
    })
    await page.goto("/")
    await expect(page.getByLabel("Test session token")).toBeEnabled()
    // The development Next server serves the shell at /. Docker exercises
    // direct navigation in the separate two-identity withdrawal check.
    await page.evaluate((path) => {
      history.pushState(null, "", path)
      window.dispatchEvent(new PopStateEvent("popstate"))
    }, board.url_path)
    await expect(page.getByText("Open a private dashboard")).toBeVisible()
    await page.getByLabel("Test session token").fill(randomUUID())
    const button = (name: string) => page.getByRole("button", { name, exact: true })
    await button("Open workspace").click()
    const panel = page.getByRole("region", { name: "Private comparison" })
    const detail = panel.locator(".product-focus")
    const bars = panel.locator("svg rect")
    await expect(bars).toHaveCount(9)
    await expect(panel.locator(".legend strong")).toHaveText(["350.00", "Unavailable"])
    await bars.first().click()
    await expect(detail).toContainText("Product A · Rank 1 of 5")
    await expect(detail).toContainText("Up INR 40.00")
    await expect(button("Inspect product A")).toHaveAttribute("aria-pressed", "true")
    const checkWidth = async () => {
      expect(await panel.evaluate((n) => n.scrollWidth <= n.clientWidth + 1)).toBe(true)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    }
    await checkWidth()
    await button("Inspect product B").focus()
    await page.keyboard.press("Space")
    await expect(detail).toContainText("No change")
    await page.keyboard.press("Tab")
    await expect(button("Inspect product C")).toBeFocused()
    await page.keyboard.press("Enter")
    await expect(detail).toContainText("Product C · Rank 3 of 5")
    await expect(detail).toContainText("Down INR 0.01")
    await panel.screenshot({ path: info.outputPath("selection.png") })
    await page.keyboard.press("Escape")
    await expect(detail).toContainText("Select a bar")
    await button("Inspect product D").click()
    await expect(detail).toContainText("2024 · 0.00")
    await expect(detail).toContainText("Up INR 60.00")
    await button("Inspect product E").click()
    await expect(detail).toContainText("2024 · Unavailable")
    await expect(detail).toContainText("Change unavailable")
    await button("2024 only").click()
    await expect(bars).toHaveCount(4)
    await expect(detail).not.toContainText(/Change|2025|50\.00/)
    await expect(panel.locator("tbody th")).toHaveText(["A", "B", "C", "D", "E"])
    await button("Clear selection").click()
    await expect(detail).toContainText("Select a bar")
    await panel.locator("svg .product-series path").last().click()
    await expect(detail).toContainText("2024 · Unavailable")
    await checkWidth()
    expect(reads).toEqual(["dashboard", "turn", "ranked", "fixed", "dashboard"])
    await button("Both years").click()
    revoked = true
    await page.evaluate(() => window.dispatchEvent(new Event("pagehide")))
    await expect(panel).toHaveCount(0)
    await button("Reload dashboard").click()
    await expect(page.getByLabel("Test session token")).toBeVisible()
    await expect(page.locator("body")).not.toContainText(/Change unavailable|Rank 5 of 5|350\.00/)
    expect(reads.slice(5)).toEqual(["dashboard"])
  })
}

for (const outcome of ["next", "changed", "denied", "empty"]) {
  test("search one authorized page, then " + outcome, async ({ page }, info) => {
    const t = wire[3].response.payload
    const { thread_id, branch_id, created_at } = t
    const result = {
      ...wire[4].response.payload,
      expires_at: new Date(Date.now() + 86400000).toISOString(),
      rows: [["A", "0.00"], ["B", null], ["C", "70.10"]],
    }
    let reads = 0
    let release!: () => void
    const wait = new Promise<void>((complete) => { release = complete })
    await page.setViewportSize({ width: 360, height: 850 })
    await page.route("**/v1/**", async (route) => {
      expect(route.request().method()).toBe("GET")
      const url = new URL(route.request().url())
      const path = url.pathname
      const thread = { thread_id, root_branch_id: branch_id, title: "Comparison", created_at }
      const send = (json: unknown, status = 200) => route.fulfill({ status, json })
      if (path === "/v1/threads") return send({ items: [thread] })
      if (path === "/v1/threads/" + thread_id) return send(thread)
      if (path.endsWith("/branches"))
        return send({ items: [{ thread_id, branch_id, version: 4, created_at }] })
      if (path.endsWith("/turns")) return send({ items: [t] })
      if (path !== "/v1/results/" + t.result_id) throw Error("unexpected read")
      if (++reads === 1) {
        if (outcome === "empty") return send({ ...result, rows: [] })
        return send({ ...result, next_cursor: "more" })
      }
      expect([...url.searchParams]).toEqual([["cursor", "more"]])
      await wait
      if (outcome === "changed") return send({ ...result, source: "Unrelated private record" })
      if (outcome === "denied")
        return send({ code: "not_found", request_id: randomUUID(), detail: "Unknown" }, 404)
      return send({ ...result, rows: [["D", "2.01"], ["E", "2.02"]] })
    })
    const button = (name: string) => page.getByRole("button", { name, exact: true })
    await page.goto("/")
    await page.getByLabel("Test session token").fill(randomUUID())
    await button("Open workspace").click()
    await button("Comparison").click()
    await button("View results").click()
    const panel = page.getByRole("region", { name: "Query results" })
    if (outcome === "empty") {
      await expect(panel.getByRole("status")).toHaveText("No rows matched this analysis.")
      await expect(panel.locator("table")).toHaveCount(0)
      return
    }
    const rows = panel.locator("tbody tr")
    const filter = panel.getByLabel("Find in this page")
    const onlyMissing = button("Rows with missing values")
    await expect(rows).toHaveCount(3)
    await filter.fill("a")
    await expect(rows).toHaveCount(1)
    await expect(rows.first().locator("td")).toHaveText(["A", "0.00"])
    await onlyMissing.click()
    await expect(panel).toContainText("No matching rows on this page.")
    await expect(panel).toContainText("More rows are available.")
    await filter.clear()
    await expect(rows).toHaveCount(1)
    await expect(rows.first().locator("td")).toHaveText(["B", "Unavailable"])
    await button("Clear filters").click()
    await expect(rows).toHaveCount(3)
    if (outcome === "next")
      await panel.screenshot({ path: info.outputPath("results.png") })
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await filter.fill("70.")
    expect(reads).toBe(1)
    await button("Next rows").click()
    try {
      await expect(page.getByText("Checking access and loading results…")).toBeVisible()
      await expect(panel).toHaveCount(0)
    } finally {
      release()
    }
    if (outcome === "next") {
      await expect(rows).toHaveCount(2)
      await expect(filter).toHaveValue("")
      await expect(rows.first().locator("td")).toHaveText(["D", "2.01"])
      await expect(button("Next rows")).toHaveCount(0)
    } else {
      if (outcome === "denied") await expect(page.getByLabel("Test session token")).toBeVisible()
      else
        await expect(page.getByRole("main").getByRole("alert")).toContainText(
          "The result did not match the saved analysis",
        )
      await expect(panel).toHaveCount(0)
      await expect(page.locator("body")).not.toContainText(/Unrelated private record|70\.10/)
    }
    expect(reads).toBe(2)
  })
}
