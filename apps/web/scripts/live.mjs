// Actual Chrome, loopback-only FastAPI and PostgreSQL. K18 uses a server-side BI fixture.
import { chromium, expect } from "@playwright/test"
import { readFileSync } from "node:fs"

const [origin, scenario] = process.argv.slice(2)
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin) || !["t1","journey"].includes(scenario)) throw Error("Local pilot only")
const input = readFileSync(0, "ascii")
const [token, regional, viewer] = scenario === "journey" ? JSON.parse(input) : [input.trim()]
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
  // Thread list is ordered newest first. Repeated runs may keep prior saved threads.
  await button("Sales analysis").first().click()
  await expect(answer).toHaveCount(1)
  await expect(page.getByText("Show India revenue in 2025.",{exact:true})).toHaveCount(1)
  await button("View results").click()
  await expect(page.getByRole("cell", {name:"400.00",exact:true})).toBeVisible()
  if (scenario === "journey") {
    const { journey } = await import("./journey.mjs")
    await journey({page, button, regional, viewer})
  }
  const persisted = await page.evaluate(() => JSON.stringify([localStorage,sessionStorage,document.cookie]))
  if ([token,regional,viewer].filter(Boolean).some(t => persisted.includes(t)) || persisted.includes("400.00") || external || errors.length)
    throw Error("Unexpected persistence, browser error or network destination")
  await button("Sign out").click()
  await expect(answer).toHaveCount(0)
  console.log("PASS K11 real browser T1, INR 400.00, reload, authorized result page, sign out")
  if(scenario === "journey") console.log("PASS K18 Chrome T1–T7, both access scopes, private fixture and edit, rerank and monthly restore")
} finally {
  await browser.close()
}
