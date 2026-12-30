// Local interactive launcher. Session material stays in a pipe and in one isolated Chrome context.
import { chromium } from "@playwright/test"
import { readFileSync } from "node:fs"
import assert from "node:assert/strict"
import { pathToFileURL } from "node:url"

export async function openAnalyst(port, exercise, { headless = true } = {}) {
  assert(Number.isInteger(port) && (port === 3080 || (headless && port >= 3100 && port <= 65535 && port !== 3180)))
  const origin = "http://127.0.0.1:" + port
  let token = readFileSync(0,"ascii")
  assert(token.length <= 4096 && /^[\w-]+\.[\w-]+\.[\w-]+$/.test(token))
  const { exp, iat } = JSON.parse(Buffer.from(token.split(".")[1],"base64url"))
  assert(Number.isSafeInteger(exp) && Number.isSafeInteger(iat) && exp - iat === 900)
  const end = Math.min(exp*1000, Date.now()+900000)
  assert(end>Date.now()+20000)
  const browser = await chromium.launch({ channel: "chrome", headless })
  try {
    const context = await browser.newContext({
      viewport:headless ? {width:1366,height:850} : null,
      serviceWorkers:"block",acceptDownloads:false,
    })
    await context.route("**/*",route=>new URL(route.request().url()).origin===origin?route.continue():route.abort())
    const page=await context.newPage()
    page.setDefaultTimeout(12000)
    const response=await page.goto(origin+"/")
    assert(response.status()===200 && /no-store/.test(response.headers()["cache-control"]))
    assert(page.url()===origin+"/")
    const field=page.getByLabel("Test session token")
    await field.fill(token)
    token=""
    await page.locator("#login button").click()
    await page.locator("#workspace").waitFor({state:"visible"})
    assert(await field.inputValue()==="")
    await exercise(page,end)
  } finally {
    await browser.close()
  }
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  try {
    await openAnalyst(3080,async(page,end)=>{
      assert((await page.locator("#mode").innerText()).startsWith("LIVE AI"))
      try {
        await page.getByLabel("Test session token").waitFor({state:"visible",timeout:Math.max(1,end-Date.now())})
      }catch(error){
        if(!page.isClosed() && error.name!=="TimeoutError")throw error
      }
    },{headless:false})
  } catch {
    process.exitCode=1
  }
}
