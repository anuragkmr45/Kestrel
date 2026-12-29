// Exercise Fast Refresh on a disposable source copy. Python creates and removes the copy.
import { chromium, expect } from "@playwright/test"
import { readFileSync, realpathSync, writeFileSync } from "node:fs"
import { relative, resolve } from "node:path"

const [url, copy] = process.argv.slice(2)
if (
  !/^http:\/\/127\.0\.0\.1:\d+$/.test(url) ||
  !/^kestrel-hmr-[a-z0-9_]+\/app\/page\.tsx$/.test(
    relative(resolve("../../.private"), realpathSync(copy)),
  )
)
  throw Error("Only synthetic temporary UI permitted")
const marker = "Explore synthetic sales"
const text = readFileSync(copy, "utf8")
if (text.split(marker).length !== 2 || text !== readFileSync("app/page.tsx", "utf8"))
  throw Error("Unexpected source")
const browser = await chromium.launch({ channel: "chrome", headless: true })
try {
  const page = await browser.newPage({ serviceWorkers: "block" })
  const errors = []
  let updates = 0
  page.on("pageerror", (e) => errors.push(e.name))
  page.on("websocket", (ws) => {
    if (new URL(ws.url()).pathname === "/_next/hmr") ws.on("framereceived", () => updates++)
  })
  await page.goto(url)
  const input = page.getByLabel("Test session token")
  await expect(input).toBeVisible({ timeout: 20000 })
  await expect.poll(() => updates, { timeout: 15000 }).toBeGreaterThan(0)
  const before = updates
  await input.fill("local-unsent-marker")
  writeFileSync(copy, text.replace(marker, "Explore the temporary fixture"))
  await expect(page.getByRole("heading", { name: "Explore the temporary fixture" })).toBeVisible({
    timeout: 25000,
  })
  await expect(input).toHaveValue("local-unsent-marker")
  expect(updates).toBeGreaterThan(before)
  expect(errors).toEqual([])
  console.log("PASS Next Fast Refresh in Chrome with unsent form preserved")
} finally {
  await browser.close()
}
