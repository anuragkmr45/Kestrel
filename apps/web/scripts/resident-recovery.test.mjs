// Exercise the shipped UI against an isolated API. Never issue a real model request.
import { test } from "node:test"
import assert from "node:assert/strict"
import { readFile } from "node:fs/promises"
import { chromium } from "@playwright/test"

test("a settled rejection allows a new question, an unknown dispatch cannot be replayed", async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true })
  try {
    const page = await browser.newPage({ serviceWorkers: "block" })
    page.setDefaultTimeout(4500)
    const origin = "http://127.0.0.1:39999"
    const assets = new Map([["/", "text/html"], ...["workspace.js","view.js","workspace.css"]
      .map(name => ["/_next/static/"+name, name.endsWith(".js") ? "text/javascript" : "text/css"])])
    const errors = [], calls = [], rows = []
    let polling = false
    const thread = { thread_id: crypto.randomUUID(), title: "Recovery check" }
    const now = Math.floor(Date.now()/1000)
    page.on("pageerror", error => errors.push(error.message))
    await page.route("**/*", async route => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.origin !== origin) return route.abort()
      const path = url.pathname
      if (assets.has(path)) {
        const file = path === "/" ? "/index.html" : path
        return route.fulfill({contentType: assets.get(path), body: await readFile(new URL("../interactive"+file, import.meta.url))})
      }
      const send = json => route.fulfill({json})
      if (path === "/v1/interactive/status") return send({
        mode: "live", ready: true, service_state: "connected", service_start: now,
        service_until: now+21600, expires: now+600, domains: ["Inventory"], revision: 1
      })
      if (path === "/v1/threads") return send(request.method()==="POST" ? thread : {items:[thread]})
      if (path === "/v1/interactive/browse") return send({items:[]})
      if (path === "/v1/interactive/history") {
        const items = rows.slice()
        if (polling) {
          polling = false
          items[items.length-1] = {...items.at(-1), phase:"generating", message:null, result:null}
        }
        return send({version:rows.length, items, before:0})
      }
      if (path !== "/v1/interactive/ask") return route.abort()
      const data = request.postDataJSON()
      calls.push(data)
      polling = true
      const phase = ["answered","rejected","rejected","answered","rejected","answered","unknown"][rows.length]
      rows.push({position:calls.length, question:data.question, command:data.command, phase,
        mode:"live", message:phase==="rejected" ? null : phase})
      return send({position:calls.length})
    })
    await page.goto(origin)
    const at = name => page.locator("#"+name)
    await at("key").fill("isolated.browser.fixture")
    await page.locator("#login button").click()
    await at("workspace").waitFor()
    const questions = ["Total units", "Group by item", "Break down by depot", "Count inventory rows",
      "Count by category", "Minimum quantity", "Maximum quantity"]
    for (const [index, question] of questions.entries()) {
      await at("question").fill(question)
      await at("send").click()
      const card = page.locator('#log article[data-position="'+(index+1)+'"]')
      await card.waitFor()
      await page.waitForFunction(i => document.querySelectorAll("#log article")[i]?.dataset.phase !== "generating",index)
      if ([1,2,4].includes(index)) {
        assert.equal(await at("question").isEnabled(),true,"confirmed rejection must release the composer")
        assert.equal(await at("cancel").isVisible(),false)
        assert.match(await card.innerText(), /ask another question/i)
        assert.equal(await page.locator("#log article").last().locator("button").count(),0)
      }
    }
    assert.equal(await at("question").isDisabled(),true)
    await page.locator("#threads button").first().click()
    await page.locator('#log article[data-phase="unknown"]').waitFor()
    assert.equal(await at("question").isDisabled(),true)
    assert.equal(await at("send").isDisabled(),true)
    assert.deepEqual(calls.map(row=>row.question), questions)
    assert.deepEqual(calls.map(row=>row.version), questions.map((_,index)=>index))
    assert.equal(new Set(calls.map(row=>row.command)).size,questions.length)
    assert.ok(calls.every(row=>row.thread===thread.thread_id))
    assert.deepEqual(errors,[])
  } finally {
    await browser.close()
  }
})
