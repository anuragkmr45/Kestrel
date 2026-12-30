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
      const changes={5:"Restrict to Panel.",6:"Find the maximum units by SKU.",7:"Only Valve please.",8:"New analysis. "+query,9:"Exclude Panel please."}
      await at("question").fill(changes[n]||query)
      if(n===2) {
        step="credential rollover"
        await refreshWindow(page,fresh)
        assert.equal(await at("question").inputValue(),query)
        assert.equal(await at("key").inputValue(),"")
        assert.equal(await page.evaluate(()=>localStorage.length+sessionStorage.length),0)
        assert.equal((await page.context().cookies()).length,0)
      }
      await at("send").click()
      const phase=[5,6,9].includes(n)?"rejected":n===7?"clarify":"answered"
      await page.waitForFunction(({n,phase})=>{
        const responses=document.querySelectorAll("#log .response")
        return responses.length===n && responses[n-1].dataset.phase===phase && !document.getElementById("question").disabled
      },{n,phase})
      if(n===7) {
        const hold=at("log").locator(".response").last()
        assert.equal(await hold.locator("table, canvas, [data-testid=statement]").count(),0)
      }
      if(n===8 || n===10) {
        const answer=at("log").locator(".response").last()
        await answer.getByRole("button",{name:"table",exact:true}).click()
        const values=await answer.locator("tbody tr").evaluateAll(rows=>rows.map(r=>Array.from(r.cells,c=>c.textContent)))
        assert.deepEqual(values.sort(),[["Cable","47"],["Panel","35"],["Valve","74"]])
      }
      if(phase==="rejected") {
        const denied=at("log").locator(".response").last()
        assert.match(await denied.innerText(),/unchanged/i)
        assert.equal(await denied.locator("button, table, details").count(),0)
      }
    }
    step="independent edit validation"
    for(const [text,phase] of [["Restrict these results to Cable.","answered"],["Only Panel please.","clarify"]]){
      await at("question").fill(text)
      await at("send").click()
      await page.waitForFunction(({text,phase})=>{
        const item=[...document.querySelectorAll("#log .ask")].at(-1)
        return item?.textContent===text && item.nextElementSibling?.dataset.phase===phase && !document.getElementById("question").disabled
      },{text,phase})
    }
    step="paged history before close"
    await at("log").getByRole("button",{name:"Show older messages"}).click()
    await at("log").locator(".response").nth(12).waitFor({state:"attached"})
    assert.equal(await at("log").locator(".response").count(),13)
  },{first:async()=>initial})
  step="browser reopen"
  await openAnalyst(port,async page=>{
    await page.locator("#threads button").filter({hasText:query}).first().click()
    await page.getByRole("button",{name:"Show older messages"}).click()
    await page.locator("#log .response").nth(12).waitFor({state:"attached"})
    assert.equal(await page.locator("#log article.response[data-phase=rejected]").count(),3)
    assert.equal(await page.locator("#log article.response[data-phase=answered]").count(),8)
    const last=page.locator("#log article.response[data-phase=answered]").last()
    assert.equal(await page.locator("#log article.response[data-phase=clarify]").count(),2)
    await last.locator("summary").click()
    assert((await last.getByTestId("statement").innerText()).split("\n\n")[0].includes(" WHERE "))
    await last.getByRole("button",{name:"table",exact:true}).click()
    assert.equal(await page.locator("#log .response").count(),13)
    assert.deepEqual(await last.locator("tbody tr").evaluateAll(rows=>rows.map(r=>Array.from(r.cells,c=>c.textContent))),[["Cable","47"]])
    await page.locator("#logout").click()
  },{first:async()=>fresh})
  console.log("PASS controlled proposals, eight SQL results, three settled rejections, stale follow-up held and fresh request accepted, withheld wrong measure, private sign-in rotation, draft, close and reopen")
}catch(err){
  console.error("Isolated browser held at "+step+" ("+err.name+")")
  process.exitCode=1
}
