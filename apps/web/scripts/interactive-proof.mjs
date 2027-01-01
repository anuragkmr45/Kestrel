// Operator-only browser evidence. Read an independent synthetic casebook from a private pipe.
// The UI, API and gateway never receive the casebook or reference results.
import {readFileSync} from "node:fs"
import assert from "node:assert/strict"
import {openAnalyst} from "./interactive.mjs"

const report = (row) => process.stdout.write(JSON.stringify(row)+"\n")
let stage = "signin"
try {
  assert([4,5].includes(process.argv.length) && process.argv[2]==="3195")
  const mode=process.argv[4]
  const fd=Number(process.argv[3])
  assert(Number.isInteger(fd) && fd>=3)
  const frames = JSON.parse(readFileSync(fd,"utf8"))
  assert(Array.isArray(frames) && frames.length<=10)
  await openAnalyst(3195,async(page)=>{
    const at=(id)=>page.locator("#"+id)
    await page.locator('button[data-screen="catalogue"]').click()
    await page.locator(".object").first().waitFor()
    const objects=await page.locator(".object h3").allTextContents()
    assert(objects.length>0)
    await at("new").click()
    if(mode==="reopen"){
      assert(frames.length===2 && frames[1].follow)
      await at("threads").locator("button").filter({hasText:frames[0].question.slice(0,110)}).first().click()
      const log=at("log")
      await log.locator(".response[data-phase=answered]").nth(1).waitFor()
      assert.deepEqual(await log.locator(".ask").allTextContents(),frames.map(f=>f.question))
      const answer=log.locator("article.response").nth(1)
      await answer.getByRole("button",{name:"table",exact:true}).click()
      assert.deepEqual(await answer.locator("tbody tr").evaluateAll(rs=>rs.map(r=>Array.from(r.cells,c=>c.textContent))),frames[1].rows)
      assert((await answer.locator(".tag").innerText())==="LIVE AI")
      assert(await answer.getByTestId("usage").isVisible())
      report({reopened:true})
      return
    }
    if(!frames.length) {
      assert((await at("mode").innerText()).includes("OFFLINE") && await at("send").isDisabled())
      report({offline:true,sources:objects.length})
      return
    }
    stage="live"
    await page.waitForFunction(()=>document.getElementById("mode").textContent==="LIVE AI")
    assert((await at("model").innerText()).includes("Qwen3.5-4B BF16"))
    let prior, index=0, confirmed=false
    for(const item of frames) {
      index++
      assert(item.question.length>0 && item.question.length<=500)
      if(!item.follow) {
        await at("new").click()
        prior=null
        confirmed=false
      } else if(!confirmed) {
        report({position:index,omitted:true})
        continue
      }
      assert(objects.includes(item.source))
      if(item.select) await at("focus").selectOption({label:item.source})
      stage="input"
      await at("question").fill(item.question)
      await at("send").click()
      stage="waiting"
      // Await the exact question and its associated terminal event. An older answer is never sufficient.
      await page.waitForFunction((q)=>{
        const line=[...document.querySelectorAll("#log .ask")].at(-1)
        return line?.textContent===q && ["answered","unsupported","clarify","cancelled","unknown","failed"]
          .includes(line.nextElementSibling?.dataset?.phase)
      },item.question,{timeout:49000})
      const panel=page.locator("#log article.response").last()
      const phase=await panel.getAttribute("data-phase")
      if(!["answered","unsupported","clarify"].includes(phase)) {
        report({position:index,phase,held:true})
        throw Error("unsettled")
      }
      assert((await panel.locator(".tag").innerText())==="LIVE AI")
      const counters=(await panel.getByTestId("usage").innerText()).match(/\d+/g).map(Number)
      assert(counters.length===3 && counters[0]>0 && counters[1]>0)
      stage="verify"
      const event={position:index,phase,input:counters[0],output:counters[1],latency:counters[2],
        correct:false,source:false,sql:false,filter:false,chart:false,table:false,dashboard:false}
      if(phase==="answered"){
        const table=panel.getByRole("button",{name:"table",exact:true})
        if(await table.count())await table.click()
        const grid=panel.locator("table")
        if(await grid.count()) {
          event.table=await grid.isVisible()
          const rows=await grid.locator("tbody tr").evaluateAll(items=>items.map(r=>Array.from(r.cells,c=>c.textContent)))
          const header=await grid.locator("thead th").allTextContents()
          event.rows=rows.length
          const shape=item.fields.every((s,i)=>header[i]?.toLowerCase().includes(s.toLowerCase()))
          event.correct=item.kind==="query" && shape && JSON.stringify(rows)===JSON.stringify(item.rows)
        }
        const statement=panel.getByTestId("statement")
        if(await statement.count()){
          if(!await statement.isVisible())await panel.locator("summary").click()
          const sql=(await statement.innerText()).split("\n\n")[0]
          const name=item.source.split(".").map(s=>'"'+s+'"').join(".")
          event.source=sql.includes("FROM "+name+" AS ")
          event.sql=sql.startsWith("WITH grouped AS (SELECT ") && sql.includes(" LIMIT %(")
          event.filter=Boolean(item.follow && prior && sql!==prior && sql.includes(" WHERE "))
          prior=sql
          if(await panel.locator("summary").isVisible())await panel.locator("summary").click()
        }
        const bar=panel.getByRole("button",{name:"bar",exact:true})
        if(await bar.count()){
          await bar.click()
          event.chart=await panel.locator("svg.plot").isVisible()
        }
        event.correct=event.correct && event.sql && event.source && event.table && (!item.requireFilter||event.filter)
        confirmed=event.correct
        if(item.save && confirmed) {
          stage="dashboard"
          await panel.getByRole("button",{name:"Save to dashboard"}).click()
          await at("board").fill("Private evaluation")
          await at("save").locator("button.primary").click()
          await at("cards").locator("article.response").first().waitFor()
          event.dashboard=await at("cards").getByText("Private evaluation",{exact:true}).first().isVisible()
          await page.locator('button[data-screen="chat"]').click()
        }
      }else{
        event.correct=item.kind==="unavailable" && !await panel.locator("table").count()
        confirmed=false
      }
      report(event)
      if(index===1 && mode){
        const fd=Number(mode)
        assert(confirmed && Number.isInteger(fd) && fd>=3 && frames.length===2)
        assert(readFileSync(fd,"ascii")==="resumed")
        await page.waitForFunction(()=>document.getElementById("mode").textContent==="LIVE AI")
      }
    }
    stage="finish"
    await at("logout").click()
    await at("signin").waitFor()
    report({complete:true,positions:index})
  })
}catch{
  report({held:true,stage})
  process.exitCode=1
}
