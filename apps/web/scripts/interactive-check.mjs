// Desktop Chrome contract exercise. Never target a personal workspace or the GPU proof.
import assert from "node:assert/strict"
import {openAnalyst} from "./interactive.mjs"

let stage="opening"
try {
  const port=Number(process.argv[2])
  assert(port!==3080 && port!==3180)
  await openAnalyst(port,async(page)=>{
    const at = (id)=>page.locator("#"+id)
    assert((await at("mode").innerText()).startsWith("SIMULATION"))
    const log=at("log")
    const result=log.locator("article.response").last()
    const ask=async(question,phase)=>{
      const label=stage
      stage=label+" input"
      await at("question").fill(question)
      await at("send").click()
      stage=label+" echo"
      await log.locator(".ask").filter({hasText:question}).last().waitFor()
      stage=label+" settle"
      await page.waitForFunction(({question,phase})=>{
        const target=[...document.querySelectorAll("#log .ask")].at(-1)
        return target?.textContent===question && target.nextElementSibling?.dataset.phase===phase &&
          !document.getElementById("question").disabled
      },{question,phase})
      stage=label+" usage"
      assert(await result.getByTestId("usage").isVisible())
      stage=label+" result"
    }
    stage="authorized metric discovery"
    let admissions=0
    const countAdmission=req=>{if(new URL(req.url()).pathname==="/v1/interactive/ask")admissions++}
    page.on("request",countAdmission)
    for(const [question,expected] of [
      ["Which certified measures are available?",["accepted_units","delivery_time","retained_sales","spend"]],
      ["What is the business definition of delivery time?",["delivery_time"]],
      ["Define unregistered_measure",[]]
    ]){
      await at("question").fill(question)
      assert.equal(await at("send").textContent(),"Explore")
      await at("send").click()
      await page.waitForFunction(()=>document.querySelector("#objects")?.children.length>0)
      assert.equal(await at("catalogue-kind").inputValue(),"metric")
      const matches=await page.locator(".object h3").allTextContents()
      if(expected.length>1){
        // Approved sources may have been added after the original seed.
        assert(expected.every(name=>matches.includes(name)))
      }else assert.deepEqual(matches,expected)
      if(expected.length===1){
        const text=await at("objects").textContent()
        assert(text.includes("fulfilled orders") && text.includes("Asia/Tokyo") && text.includes("lead_days"))
        await page.getByRole("button",{name:"Reviewed notes"}).click()
        const search=page.getByRole("searchbox",{name:"Search reviewed notes"})
        await search.fill("absentverificationterm")
        await search.press("Enter")
        await page.getByText("No matching notes for this source.").waitFor()
        await page.getByRole("button",{name:"Metrics",exact:true}).click()
        await page.getByText("Calculation and inputs").waitFor()
      }
      await at("new").click()
      await at("question").waitFor()
    }
    assert.equal(admissions,0)
    page.off("request",countAdmission)
    stage="comparison geometry"
    const comparison=await page.evaluate(async()=>{
      const {visual}=await import("/_next/static/view.js")
      const plan={measures:["hours"],tables:["activity"],group:["Team"],dates:"This month",
        filters:[],rank:"none",comparison:"prior_period",calculation:"none",definitions:[],snapshot:"r1"}
      const data={dimensions:1,columns:["Team","Hours","Prior · Hours","Change % · Hours"],
        units:["","h","h","%"],types:["text","number","number","number"],
        rows:[["A","4","8","-50"],["B","-1",null,null]],charts:["bar","table"],plan}
      const node=visual(data,"bar",()=>{})
      const rects=Array.from(node.querySelectorAll("rect"))
      const widths=rects.map(r=>Number(r.getAttribute("width")))
      const labels=rects.map(r=>r.querySelector("title").textContent)
      return {bars:rects.length,sameStart:rects[0].getAttribute("x")===rects[1].getAttribute("x"),
        distinctY:rects[0].getAttribute("y")!==rects[1].getAttribute("y"),
        scale:Math.round(widths[1]/widths[0]),prior:labels[1].includes("Prior")}
    })
    assert.deepEqual(comparison,{bars:3,sameStart:true,distinctY:true,scale:2,prior:true})
    stage="grouped"
    await ask("Total the units across inventory movements for each SKU.","answered")
    const asRows=async()=>{
      await result.getByRole("button",{name:"table",exact:true}).click()
      return result.locator("tbody tr").evaluateAll(rows=>rows.map(r=>Array.from(r.cells,c=>c.textContent)))
    }
    assert.deepEqual(await asRows(),[["Cable","47"],["Panel","35"],["Valve","74"]])
    stage="private feedback"
    let reports=0
    const issue=result.getByRole("button",{name:"Report an issue"})
    const countReports=req=>{if(new URL(req.url()).pathname==="/v1/interactive/feedback")reports++}
    page.on("request",countReports)
    await issue.click()
    await at("send-report").click()
    assert((await at("report-error").textContent()).includes("Select"))
    await page.getByLabel("Wrong grouping").check()
    await page.getByLabel("Missing filter").check()
    await at("expectation").fill("QA feedback note")
    await page.evaluate(()=>{const f=document.getElementById("feedback-form");f.requestSubmit();f.requestSubmit()})
    await result.getByText("Reported · Missing filter, Wrong grouping",{exact:true}).waitFor()
    assert.equal(reports,1)
    assert(!(await at("expectation").inputValue()))
    assert(!(await log.innerText()).includes("QA feedback note"))
    stage="lineage"
    await result.locator("summary").click()
    assert((await result.getByTestId("statement").innerText()).includes('FROM "logistics"."movements"'))
    await result.getByRole("button",{name:"bar",exact:true}).click()
    assert(await result.locator(".plot").isVisible())
    stage="dashboard"
    await result.getByText("Save to dashboard").click()
    await at("board").fill("Shipment overview")
    await at("save").locator("button.primary").click()
    await at("cards").locator("h2").filter({hasText:"Shipment overview"}).first().waitFor()
    await at("cards").getByText("Edit card").first().click()
    await at("chart").selectOption("table")
    await at("save").locator("button.primary").click()
    await at("cards").locator("table").first().waitFor()
    stage="follow-up"
    await page.locator('button[data-screen="chat"]').click()
    await ask("Keep only Valve in those totals.","answered")
    assert.deepEqual(await asRows(),[["Valve","74"]])
    stage="follow-up statement"
    await result.locator("summary").click()
    const details=await result.getByTestId("statement").innerText()
    assert(details.includes("WHERE") && details.includes("Valve") && !details.split("\n")[0].includes("Valve"))
    stage="unsupported"
    await ask("Can you estimate the fuel tax from this?","unsupported")
    assert(!await result.locator("table").count())
    stage="uncertain report"
    await issue.click()
    await page.getByLabel("Misunderstood request").check()
    await page.route("**/v1/interactive/feedback",async route=>{
      const reply=await route.fetch()
      assert.equal(reply.status(),200)
      await route.abort()
    },{times:1})
    await at("send-report").click()
    await page.getByText("Reopen the conversation to check the saved report.",{exact:false}).waitFor()
    stage="history"
    await at("new").click()
    await at("threads").locator("button").first().click()
    await log.locator(".response[data-phase=unsupported]").waitFor()
    assert(await log.locator(".response").count()===3)
    await log.getByText("Reported · Missing filter, Wrong grouping",{exact:true}).waitFor()
    await result.getByText("Reported · Misunderstood request",{exact:true}).waitFor()
    assert.equal(reports,2)
    page.off("request",countReports)
    stage="branch"
    await log.getByText("Branch from here").last().click()
    await ask("Count those movements instead.","answered")
    const row=await asRows()
    assert.deepEqual(row,[["Valve","3"]])
    stage="reopen"
    await page.locator('button[data-screen="boards"]').click()
    await at("cards").locator("table").first().waitFor()
    await at("logout").click()
    await at("signin").waitFor()
    assert(!(await at("cards").textContent()))
  })
  console.log("PASS browser, SQL, filter, dashboard, history, branch, sign-out")
} catch (error) {
  console.error("Browser contract held at "+stage+" ("+error.name+")")
  process.exitCode=1
}
