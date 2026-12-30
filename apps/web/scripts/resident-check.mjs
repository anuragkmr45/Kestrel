// Exercise only the isolated QA application. No model endpoint or personal data.
import { readFileSync } from "node:fs"
import assert from "node:assert/strict"
import { openAnalyst, refreshWindow } from "./interactive.mjs"

let step="opening"
try {
  const port=Number(process.argv[2])
  assert(port>=3100 && ![3180,3195].includes(port))
  const [initial,fresh]=JSON.parse(readFileSync(0,"ascii"))
  const query="Calculate the sum of units for each SKU across inventory movements."
  await openAnalyst(port,async page=>{
    const at=id=>page.locator("#"+id)
    assert((await at("mode").innerText()).startsWith("SIMULATION"))
    assert((await at("service-time").innerText()).includes("left"))
    assert(await at("workspace").getAttribute("data-renew")==="yes")
    for(let n=1;n<=11;n++){
      step="position "+n
      await at("question").fill(query)
      if(n===2) {
        step="credential rollover"
        await refreshWindow(page,fresh)
        assert.equal(await at("question").inputValue(),query)
        assert.equal(await at("key").inputValue(),"")
        assert.equal(await page.evaluate(()=>localStorage.length+sessionStorage.length),0)
        assert.equal((await page.context().cookies()).length,0)
      }
      await at("send").click()
      await page.waitForFunction(i=>document.querySelectorAll("#log .response[data-phase=answered]").length===i&&!document.getElementById("question").disabled,n)
    }
    step="browser close"
    assert.equal(await at("log").locator(".response").count(),11)
  },{first:async()=>initial})
  step="browser reopen"
  await openAnalyst(port,async page=>{
    await page.locator("#threads button").filter({hasText:query}).first().click()
    const last=page.locator("#log article.response").last()
    await last.getByRole("button",{name:"table",exact:true}).click()
    assert.equal(await page.locator("#log .response").count(),11)
    assert.deepEqual(await last.locator("tbody tr").evaluateAll(rows=>rows.map(r=>Array.from(r.cells,c=>c.textContent))),[["Cable","47"],["Panel","35"],["Valve","74"]])
    await page.locator("#logout").click()
  },{first:async()=>fresh})
  console.log("PASS controlled proposals, eleven SQL results, private sign-in rotation, draft, close and reopen")
}catch(err){
  console.error("Isolated browser held at "+step+" ("+err.name+")")
  process.exitCode=1
}
