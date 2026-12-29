// Open twenty signed-out contexts. No session is issued and no API is running.
import { chromium } from "@playwright/test"
const origin = process.argv[2]
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error("Loopback only")
const browser = await chromium.launch({channel:"chrome",headless:true})
let external = 0, failures = 0, brokenScripts = 0, resets = 0, ready = 0, guarded = 0, errors = 0
async function open() {
  const context = await browser.newContext({serviceWorkers:"block"})
  await context.route("**/*",r => {
    if (new URL(r.request().url()).origin === origin) return r.continue()
    external++
    return r.abort()
  })
  const page = await context.newPage()
  page.on("requestfailed",r=>{
    failures++
    if(r.resourceType()==="script") brokenScripts++
    if (["net::ERR_CONNECTION_RESET","net::ERR_EMPTY_RESPONSE","net::ERR_CONNECTION_CLOSED"]
      .includes(r.failure()?.errorText)) resets++
  })
  page.on("pageerror",()=>{ errors++ })
  page.setDefaultTimeout(5000)
  try {
    const response = await page.goto(origin)
    if (response.status() !== 200 || !response.headers()["content-security-policy"]?.includes("form-action 'none'"))
      return
    const input = page.getByLabel("Test session token")
    if ((await input.getAttribute("name"))!==null) return
    guarded++
    await page.waitForSelector("form.entry input:enabled")
    const hidden = await input.evaluate(el => {
      el.value="inert-browser-control"
      const empty = Array.from(new FormData(el.form)).length === 0
      el.value=""
      return empty
    })
    if (hidden) ready++
  } catch { errors++ }
}
try {
  for (let i=0; i<20; i+=3)
    await Promise.all(Array.from({length:Math.min(3,20-i)},open))
  console.log(JSON.stringify({guarded,ready,external,failures,brokenScripts,resets,errors}))
  if (guarded!==20 || ready!==20 || external || failures || errors) process.exitCode=1
} finally { await browser.close() }
