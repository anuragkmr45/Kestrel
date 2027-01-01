// Synthetic history created by scripts.validation.compose_history on a fresh private project.
import { chromium, expect } from "@playwright/test"
import { readFileSync } from "node:fs"

const [origin, phase] = process.argv.slice(2)
if (!/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(origin) || !["before", "prior", "after"].includes(phase))
  throw Error("Local history trial only")
const token = readFileSync(0, "ascii").trim()
const browser = await chromium.launch({ channel: "chrome", headless: true })
try {
  const context = await browser.newContext({
    serviceWorkers: "block",
    viewport: { width: 390, height: 844 },
  })
  const page = await context.newPage()
  const attempts = []
  let unexpected = 0
  page.on("pageerror", () => unexpected++)
  await context.route("**/*", (route) => {
    const req = route.request(),
      url = new URL(req.url())
    if (url.origin !== origin || req.method() !== "GET" || url.href.includes(token)) {
      unexpected++
      return route.abort()
    }
    if (url.pathname.endsWith("/turns")) attempts.push(url.searchParams.get("order") ?? "default")
    return route.continue()
  })
  const click = (name) => page.getByRole("button", { name, exact: true }).click({ timeout: 6000 })
  const titles = page.getByRole("article").getByRole("heading", { level: 2 })
  const question = page.getByLabel("Question", { exact: true })
  const assertRows = async (first, count = 25) => {
    await expect(titles).toHaveText(
      Array.from({ length: count }, (_, i) => "Stored question " + String(first + i).padStart(3, "0")),
    )
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth))
      throw Error("History overflow")
  }
  await page.goto(origin)
  await page.getByLabel("Test session token").fill(token)
  await click("Open workspace")
  await click("Admission history")
  if (phase === "prior") {
    for (const start of [0, 25, 50, 75]) {
      if (start) await click("Next messages")
      await assertRows(start)
      if (start < 75) await expect(question).toBeDisabled()
    }
    expect(attempts).toEqual(["newest", "default", "default", "default", "default"])
  } else {
    const last = phase === "before" ? 75 : 76
    await assertRows(last)
    await expect(question).toBeEnabled()
    for (let start = last - 25; start > -25; start -= 25) {
      await click("Older messages")
      await assertRows(Math.max(start, 0), Math.min(start + 25, 25))
      await expect(question).toBeDisabled()
      await expect(page.getByRole("button", { name: "Report incorrect value" }).first()).toBeDisabled()
    }
    await click("Latest messages")
    await assertRows(last)
    expect(attempts).toEqual(Array(phase === "before" ? 5 : 6).fill("newest"))
  }
  await expect(question).toBeEnabled()
  await click("Sign out")
  await expect(titles).toHaveCount(0)
  const stored = await page.evaluate(() =>
    JSON.stringify([localStorage, sessionStorage, document.cookie]),
  )
  if (unexpected || stored.includes(token) || stored.includes("Stored question"))
    throw Error("Unexpected history exposure")
  console.log("PASS history", phase)
} finally {
  await browser.close()
}
