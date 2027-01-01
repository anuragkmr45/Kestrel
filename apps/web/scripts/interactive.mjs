// Local interactive launcher. Session material stays in a pipe and in one isolated Chrome context.
import { chromium } from "@playwright/test"
import { readFileSync } from "node:fs"
import { createInterface } from "node:readline"
import assert from "node:assert/strict"
import { pathToFileURL } from "node:url"

export async function openAnalyst(port, exercise, { headless = true, first = null } = {}) {
  assert(Number.isInteger(port) && (port === 3080 || (headless && port >= 3100 && port <= 65535 && port !== 3180)))
  const origin = "http://127.0.0.1:" + port
  let token = first ? await first() : readFileSync(0,"ascii")
  assert(token.length <= 4096 && /^[\w-]+\.[\w-]+\.[\w-]+$/.test(token))
  const { exp, iat } = JSON.parse(Buffer.from(token.split(".")[1],"base64url"))
  assert(Number.isSafeInteger(exp) && Number.isSafeInteger(iat) && exp>iat && exp-iat<=900)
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

export async function refreshWindow(page,fresh) {
  const origin=new URL(page.url()).origin
  assert(new URL(origin).hostname==="127.0.0.1" && page.url()===origin+"/")
  const signed=await page.locator("#workspace").getAttribute("data-signed")
  assert(signed && await page.locator("#workspace").isVisible())
  // Reuse the sign-in path in the same isolated browser. The page verifies the
  // candidate in memory, then swaps it without reloading a draft or a pending result.
  await page.evaluate(({secret,origin,signed})=>{
    if(location.href!==origin+"/"||document.getElementById("workspace").dataset.signed!==signed)throw new Error("session changed")
    const field=document.getElementById("key")
    field.value=secret
    try{document.getElementById("login").requestSubmit()}finally{field.value=""}
  },{secret:fresh,origin,signed})
  await page.waitForFunction(old=>Number(document.getElementById("workspace").dataset.signed)>old,Number(signed),{timeout:10000})
}

export async function superviseWindow(page,requestToken) {
  const wall=Date.now()+21600000+30000
  const url=page.url()
  try {
    while(!page.isClosed() && Date.now()<wall && page.url()===url) {
      const box=page.locator("#workspace")
      if(!await box.isVisible())break
      const end=Number(await box.getAttribute("data-signed"))
      if(!end || Date.now()>=end*1000)break
      if(end*1000-Date.now()<120000 && await box.getAttribute("data-renew")==="yes"){
        const fresh=await requestToken()
        if(page.isClosed()||page.url()!==url)break
        await refreshWindow(page,fresh)
      }
      await page.waitForTimeout(1500)
    }
  } catch(error) {
    if(!page.isClosed())throw error
  }
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  try {
    if(process.argv[2]==="--supervised") {
      const input=createInterface({input:process.stdin,crlfDelay:Infinity})
      const it=input[Symbol.asyncIterator]()
      const read=async()=>{
        const {value,done}=await it.next()
        assert(!done&&value.length<=4096&&/^[\w-]+\.[\w-]+\.[\w-]+$/.test(value))
        return value
      }
      try {
        await openAnalyst(3080,async page=>{
          assert((await page.locator("#mode").innerText()).startsWith("LIVE AI"))
          await superviseWindow(page,async()=>{process.stdout.write("renew\n");return read()})
        },{headless:false,first:read})
      } finally { input.close();process.stdin.destroy() }
    } else await openAnalyst(3080,async(page,end)=>{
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
