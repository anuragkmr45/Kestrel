import { expect } from "@playwright/test"
import { readFileSync } from "node:fs"

const data = JSON.parse(readFileSync("../../eval/sales/v1/critical.json","utf8"))
const [first, monthly, rank, fixed, board, compare] = data.turns
const fresh = data.paired[0]
const role = (section, name) => section.getByRole("button",{name, exact:true})

export async function journey({page, button, regional, viewer}) {
  const article = text => page.getByRole("article").filter({has: page.getByRole("heading",{name:text,exact:true})})
  const ask = async (text,status = "succeeded") => {
    const input = page.getByLabel("Question",{exact:true})
    await expect(input).toBeEnabled()
    await input.fill(text)
    await button("Ask").click()
    const card = article(text)
    await expect(card.getByRole("status")).toHaveText(status,{timeout:10000})
    return card
  }
  const table = async (box, expected) => {
    const rows=box.locator("tbody tr")
    await expect(rows).toHaveCount(expected.length)
    for(let i=0;i<expected.length;i++) {
      await expect(rows.nth(i).locator("td,th")).toHaveText(expected[i].map(v=>v ?? "Unavailable"))
    }
  }
  const verify = async item => {
    const card=await ask(item.input)
    if(item.expected.total) await expect(card.locator(".answer")).toContainText("INR "+item.expected.total)
    await role(card,"View results").click()
    await table(page.locator(".results"),item.expected.rows)
    await button("Close results").click()
  }
  const fork = async item => {
    await role(article(item.input),"Fork here").click()
    const restored=page.getByRole("region",{name:"Restored state"})
    await expect(restored).toBeVisible()
    return restored
  }
  const preview = async (text,horizontal) => {
    await role(article(text),"Open private preview").click()
    const panel=page.getByRole("region",{name:"Private comparison"})
    await expect(panel.getByRole("img",{name:horizontal ? "Horizontal revenue comparison" : "Revenue comparison",exact:true})).toBeVisible()
    await table(panel,rank.expected.rows.map(([code,net],i)=>[code,net,fixed.expected.rows[i][1]]))
    await expect(panel.locator("rect")).toHaveCount(10)
    await expect(panel.getByText(/PRIVATE TEST DASHBOARD/)).toContainText("REVISION "+(horizontal?2:1))
    if (process.env.KESTREL_K18_CAPTURE === "1") {
      const layout = horizontal ? "horizontal" : "grouped"
      await panel.screenshot({path:"../../.private/k18-"+layout+".png"})
      await page.setViewportSize({width:390,height:844})
      await expect(panel).toBeVisible()
      expect(await panel.evaluate(e => e.scrollWidth <= e.clientWidth)).toBe(true)
      await panel.screenshot({path:"../../.private/k18-"+layout+"-mobile.png"})
      await page.setViewportSize({width:1280,height:720})
    }
    await button("Close preview").click()
  }
  await button("Close results").click()
  await verify(monthly)
  await verify(rank)
  await verify(fixed)
  await ask(board.input)
  await preview(board.input,false)
  const denied=await ask(compare.input,"denied")
  await expect(denied.locator(".answer,table")).toHaveCount(0)
  await expect(denied.locator(".problem")).toHaveText(/current access/)
  await expect(denied).not.toContainText(/INR|[0-9]+\.00/)
  const restored=await fork(monthly)
  await expect(restored).toContainText("2025-01-01 to before 2026-01-01")
  await expect(restored).toContainText("2024-01-01 to before 2025-01-01")
  await button("View restored results").click()
  await table(page.locator(".results"),monthly.expected.rows)
  await button("Original").click()
  await preview(board.input,false)
  await fork(rank)
  await verify(fresh)
  await button("Original").click()
  await fork(board)
  await ask(board.edit)
  await preview(board.edit,true)
  await button("Original").click()
  await preview(board.input,false)

  const login = async token => {
    await button("Sign out").click()
    await page.getByLabel("Test session token").fill(token)
    await button("Open workspace").click()
    await expect(page.getByRole("button",{name:/New thread/})).toBeEnabled()
  }
  await login(viewer)
  await expect(page.getByRole("article")).toHaveCount(0)
  await expect(button("Sales analysis")).toHaveCount(0)
  await login(regional)
  await page.getByRole("button",{name:/New thread/}).click()
  for (const item of [first,monthly,rank,fixed,board]) await ask(item.input)
  const uncertain=await ask(compare.input,"needs_input")
  await expect(uncertain).toContainText(/saved products/)
  await expect(uncertain.locator(".answer,table")).toHaveCount(0)
  await role(uncertain,"Cancel request").click()
  await expect(uncertain.getByRole("status")).toHaveText("cancelled")
}
