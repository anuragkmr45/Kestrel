// Actual Chrome, loopback-only FastAPI and PostgreSQL. No request or response mocks.
import { chromium, expect } from "@playwright/test"
import { readFileSync } from "node:fs"

const [origin, scenario] = process.argv.slice(2)
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin) || scenario !== "t1") throw Error("Local pilot only")
const token = readFileSync(0, "ascii")
const browser = await chromium.launch({ channel: "chrome", headless: true })
try {
  const context = await browser.newContext({ serviceWorkers: "block" })
  let external = 0
  await context.route("**/*", route => {
    if (new URL(route.request().url()).origin === origin) return route.continue()
    external++
    return route.abort()
  })
  const page = await context.newPage()
  const errors = []
  page.on("pageerror", e => errors.push(e.name))
  page.setDefaultTimeout(6000)
  const button = name => page.getByRole("button", {name, exact:true})
  const open = async () => {
    await page.goto(origin)
    await page.getByLabel("Test session token").fill(token)
    await button("Open workspace").click()
  }
  const answer = page.getByText("India net revenue in 2025 was INR 400.00.", {exact:true})
  await open()
  await page.getByRole("button", {name:/New thread/}).click()
  await page.getByLabel("Question", {exact:true}).fill("Show India revenue in 2025.")
  await button("Ask").click()
  await expect(answer).toHaveCount(1)
  await button("View results").click()
  await expect(page.getByRole("cell", {name:"400.00",exact:true})).toBeVisible()
  await open()
  await button("Sales analysis").click()
  await expect(answer).toHaveCount(1)
  await expect(page.getByText("Show India revenue in 2025.",{exact:true})).toHaveCount(1)
  await button("View results").click()
  await expect(page.getByRole("cell", {name:"400.00",exact:true})).toBeVisible()
  const persisted = await page.evaluate(() => JSON.stringify([localStorage,sessionStorage,document.cookie]))
  if (persisted.includes(token) || persisted.includes("400.00") || external || errors.length)
    throw Error("Unexpected persistence, browser error or network destination")
  await button("Sign out").click()
  await expect(answer).toHaveCount(0)
  console.log("PASS K11 real browser T1, INR 400.00, reload, authorized result page, sign out")
} finally {
  await browser.close()
}
