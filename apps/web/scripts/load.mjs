// K36. Distinct, loopback-only Chrome contexts, coordinated by a private pipe.
// Timing starts immediately before Ask, after all users have filled the question.
import { chromium } from "@playwright/test"
import { readFileSync } from "node:fs"
import { createInterface } from "node:readline"
import { observeWave } from "./host-cpu.mjs"

const origin = process.argv[2]
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error("Local test endpoint required")
const { turns } = JSON.parse(readFileSync("../../eval/sales/v1/critical.json", "utf8"))
const cases = [
  ...turns.slice(0, 4).map(({ id, input, expected }) => ({
    id, input, rows: expected.rows ?? [[expected.total]], total: expected.total,
  })),
  { id: "exclude", input: "Show India net revenue in 2025 excluding product F.",
    rows: [["350.00"]], total: "350.00", restart: true },
  { id: "simulation", input: "Keep these filters for 2024.", rows: [["180.00"]], total: "180.00" },
]
const send = value => process.stdout.write(JSON.stringify(value) + "\n")
const controls = createInterface({ input: process.stdin, terminal: false, crlfDelay: Infinity })
const messages = controls[Symbol.asyncIterator]()
async function read() {
  const { value, done } = await messages.next()
  if (done || value.length > 90000) throw Error("Unavailable control")
  return JSON.parse(value)
}
const ms = start => Math.round(performance.now() - start)
const btn = (root, name) => root.getByRole("button", { name, exact: true })
const turnPath = /^\/v1\/threads\/[a-f0-9-]{36}\/turns$/
const resultPath = /^\/v1\/results\/[a-f0-9-]{36}$/
const turn = r => r.method() === "POST" && turnPath.test(new URL(r.url()).pathname)
const id = value => /^[0-9a-f-]{36}$/.test(value) ? value : null
const users = []
let external = 0
let broken = false
let stopped

async function open(browser, token, ordinal) {
  const context = await browser.newContext({ serviceWorkers: "block", viewport: {width: 1280, height: 820} })
  await context.route("**/*", route => {
    const target = new URL(route.request().url())
    if (target.origin === origin && !target.searchParams.has("session") && !target.href.includes(token))
      return route.continue()
    external++
    return route.abort()
  })
  const page = await context.newPage()
  page.setDefaultTimeout(30000)
  const user = { context, page, ordinal, errors: 0 }
  page.on("pageerror", () => { user.errors++ })
  page.on("crash", () => { broken = true })
  let phase = "landing"
  let failure = null
  let brokenAssets = 0
  let reset = false
  const diagnostic = r => { if (r.status() >= 400) failure = r.status() }
  const failed = r => {
    if (["script","document","stylesheet"].includes(r.resourceType())) brokenAssets++
    if (["net::ERR_CONNECTION_RESET","net::ERR_EMPTY_RESPONSE","net::ERR_CONNECTION_CLOSED"].includes(
        r.failure()?.errorText)) reset = true
  }
  page.on("response", diagnostic)
  page.on("requestfailed",failed)
  try {
    const response = await page.goto(origin)
    if (!response.headers()["content-security-policy"]?.includes("form-action 'none'"))
      throw Error("Old sign-in shell")
    phase = "login"
    const input = page.getByLabel("Test session token")
    if ((await input.getAttribute("name")) !== null) throw Error("Native submission")
    await input.fill(token)
    await btn(page, "Open workspace").click()
    phase = "thread"
    await page.getByRole("button", { name: /New thread/ }).click()
    phase = "question"
    await page.getByLabel("Question", { exact: true }).waitFor()
  } catch (e) {
    stopped ??= {phase, ordinal, failure, errors:user.errors, timeout:e.name === "TimeoutError", brokenAssets, reset}
    throw e
  } finally {
    page.off("response",diagnostic)
    page.off("requestfailed",failed)
  }
  users[ordinal - 1] = user
}

async function turnover({page}) {
  const data = {create:0,list:0,branches:0,history:0,confirmed:false,repeated:0}
  let settle
  const observed = new Promise(resolve => { settle = resolve })
  const note = r => {
    const path = new URL(r.url()).pathname
    const k = path === "/v1/threads" ? (r.request().method()==="POST"?"create":"list") :
      path.endsWith("/branches")?"branches":turnPath.test(path)?"history":null
    if (!k) return
    if (data[k]) data.repeated++
    data[k]=r.status()
    if (data.list && data.create && data.branches && data.history) settle()
    if (data.create>=400 || data.branches>=400) settle()
  }
  await page.getByLabel("Thread name", {exact:true}).fill("New comparison")
  let timer
  page.on("response",note)
  try {
    await page.getByRole("button", { name: /New thread/ }).click()
    await Promise.race([observed,new Promise(resolve=>{timer=setTimeout(resolve,6000)})])
    if (data.create===201 && [data.list,data.branches,data.history].every(x=>x===200)) {
      await page.locator('aside button[aria-pressed="true"]').filter({hasText:"New comparison"}).waitFor({timeout:3000})
      await page.getByRole("article").first().waitFor({state:"detached",timeout:3000})
      await page.getByLabel("Question", {exact:true}).waitFor({timeout:3000})
      data.confirmed=true
    }
  } catch { data.confirmed=false }
  finally {
    clearTimeout(timer)
    page.off("response",note)
  }
  return data
}

async function prepare({page,ordinal,errors}, item) {
  let phase="start", failure=null, brokenAssets=0, reset=false
  const response = r=> {
    if (r.status()>=400) failure ??= r.status()
  }
  const failed = () => { reset=true }
  page.on("response", response)
  page.on("requestfailed", failed)
  try {
    phase="composer"
    const input = page.getByLabel("Question", { exact: true })
    await input.fill(item.input)
    phase="ask-ready"
    await btn(page, "Ask").waitFor()
  } catch (e) {
    stopped ??= {phase, ordinal, failure, errors, timeout:e.name === "TimeoutError", brokenAssets, reset}
    throw e
  } finally {
    page.off("response", response)
    page.off("requestfailed", failed)
  }
}

async function submit(user, item) {
  const { page, ordinal } = user
  const row = { ordinal, issued: 0, admitted: false, http: null, correlation: null, ticket: null,
                request: null, thread: null, issued_ms: null, sameRequest: true,
                streams: 0, status: "unconfirmed", first_ms: null, admission_ms: null,
                response_ms: null, complete_ms: null, render_ms: null, result: null }
  let fault = "submit"
  const request = r => {
    if (!turn(r)) return
    const key = id(r.headers()["idempotency-key"])
    const thread = id(new URL(r.url()).pathname.split("/").at(-2))
    if (row.issued++ === 0) {
      row.request = key
      row.thread = thread
      row.issued_ms = ms(start)
    } else if (row.request !== key || row.thread !== thread) row.sameRequest = false
  }
  const response = r => {
    const path = new URL(r.url()).pathname
    if (path.endsWith("/events") && r.status() === 200) row.streams++
    if (resultPath.test(path) && r.status() === 200) {
      row.response_ms = ms(start)
      row.result = id(path.split("/").at(-1))
    }
  }
  page.on("request", request)
  page.on("response", response)
  const start = performance.now()
  try {
    const [reply] = await Promise.all([
      page.waitForResponse(r => turn(r.request())),
      btn(page, "Ask").click(),
    ])
    row.http = reply.status()
    row.admission_ms = ms(start)
    row.correlation = id(reply.headers()["x-request-id"])
    if (row.http !== 202) {
      row.status = "refused"
      return row
    }
    row.admitted = true
    row.ticket = id((await reply.json()).turn_id)
    fault = "answer"
    const card = page.getByRole("article").filter({
      has: page.getByRole("heading", {name:item.input, exact:true}),
    })
    // Poll on animation frames. Locator retries otherwise round some waits
    // up by half a second and distort small-batch tail measurements.
    await page.waitForFunction(text => {
      const el = [...document.querySelectorAll("article")].find(x => x.querySelector("h2")?.textContent === text)
      return !!el?.querySelector(".answer,.problem") ||
        ["needs_input","cancelled","reconciling"].includes(el?.querySelector("[role=status]")?.textContent)
    }, item.input, { polling:"raf", timeout:60000 })
    row.first_ms = ms(start)
    const status = (await card.getByRole("status").textContent())?.trim()
    if (status !== "succeeded") {
      row.status = ["failed","denied","cancelled","needs_input","reconciling"].includes(status)
        ? status : "unexpected"
      return row
    }
    fault = "answer_value"
    if (item.total && !(await card.locator(".answer").textContent()).includes("INR "+item.total))
      return row
    fault = "result"
    await btn(card, "View results").click()
    const rows = page.locator(".results tbody tr")
    await page.waitForFunction(count => document.querySelectorAll(".results tbody tr").length >= count,
      item.rows.length, { polling:"raf" })
    row.complete_ms = ms(start)
    row.render_ms = row.response_ms === null ? null : row.complete_ms - row.response_ms
    const actual = await rows.evaluateAll(list => list.map(r =>
      [...r.querySelectorAll("td,th")].map(el => el.textContent.trim())))
    const expected = item.rows.map(r => r.map(value => value ?? "Unavailable"))
    fault = "table_value"
    if (JSON.stringify(actual) !== JSON.stringify(expected)) return row
    await btn(page, "Close results").click()
    await rows.first().waitFor({state:"detached"})
    row.status = "succeeded"
    return row
  } catch (e) {
    row.status = e.name === "TimeoutError" ? "timeout" : "interrupted"
    return row
  } finally {
    page.off("request", request)
    page.off("response", response)
    row.awaited_ms = ms(start)
    if (row.status !== "succeeded") row.failed_at = fault
    if (user.errors) row.status = "page_error"
  }
}

let browser
try {
  const tokens = await read()
  if (![1,5,10,20].includes(tokens.length) || new Set(tokens).size !== tokens.length)
    throw Error("Unsupported users")
  browser = await chromium.launch({ channel: "chrome", headless: true })
  for (let i=0; i<tokens.length; i+=3)
    await Promise.all(tokens.slice(i,i+3).map((token, j) => open(browser, token, i+j+1)))
  send({ stage:"ready", users:users.length })
  for (const item of cases) {
    const control = await read()
    if (control === "stop") break
    if ((control==="threads" && item.id==="T1") || (control===item.id && item.restart)) {
      const rows = await Promise.all(users.map(turnover))
      send({stage:"threads",rows})
      if (control==="threads" || rows.some(r=>!r.confirmed || r.repeated)) break
    }
    if (control !== item.id || external || broken) throw Error("Stage held")
    await Promise.all(users.map(user => prepare(user, item)))
    send({ stage:"prepared", task:item.id })
    if ((await read()) !== "go") break
    const wave = await observeWave(() => Promise.all(users.map(user => submit(user, item))))
    send({ stage:"observed", task:item.id, external, broken, ...wave })
    if (external || broken || wave.rows.some(row=>row.status!=="succeeded")) break
  }
  await Promise.all(users.map(async ({page},i) => {
    const leaked = await page.evaluate(t => {
      const stored = JSON.stringify([localStorage,sessionStorage,document.cookie])
      return stored.includes(t) || stored.includes("INR ") || stored.includes("400.00")
    }, tokens[i])
    if (leaked) throw Error("Persistent state")
    await btn(page, "Sign out").click()
    await page.getByRole("article").first().waitFor({state:"detached"})
  }))
  send({ stage:"closed", external, broken, errors: users.reduce((s,u)=>s+u.errors,0) })
} catch {
  send({ stage:"held", stopped })
  process.exitCode = 1
} finally {
  if (browser) await browser.close()
  controls.close()
}
