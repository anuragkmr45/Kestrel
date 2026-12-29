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
