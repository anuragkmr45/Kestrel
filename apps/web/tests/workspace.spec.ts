import { expect, test } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { frames, follow } from "../lib/replay"
import { KestrelClient } from "../lib/api/generated/client"

const wire = JSON.parse(readFileSync("../../examples/api/cohort.json", "utf8"))
const ticket = wire[0].response.payload
const done = wire[3].response.payload
const result = { ...wire[4].response.payload, expires_at: new Date(Date.now() + 86400000).toISOString() }
const { thread_id, branch_id, turn_id, created_at } = done
const running = {
  thread_id,
  branch_id,
  turn_id,
  created_at,
  text: "Show the top five for 2024 too.",
  expected_version: 3,
  status: "running" as const,
  last_event_id: 1,
}
const frame = (n: number, id = turn_id) =>
  "id: " +
  n +
  "\r\nevent: turn\r\ndata: " +
  JSON.stringify({
    turn_id: id,
    event_id: n,
    status: n === 6 ? "succeeded" : "running",
    stage: "resolve",
    occurred_at: created_at,
  }) +
  "\r\n\r\n"

test("replay, fork, results, feedback and cancellation remain branch scoped", async ({ page }) => {
  const token = randomUUID(),
    fork = randomUUID()
  const cursors: string[] = []
  let complete = false,
    cancelled = false,
    forked = false
  const messages: string[] = []
  page.on("pageerror", (err) => messages.push(err.name))
  await page.route("**/v1/**", async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const headers = req.headers()
    expect(headers.authorization).toBe("Bearer " + token)
    expect(url.href).not.toContain(token)
    const send = (json: unknown, status = 200) => route.fulfill({ json, status })
    const branch = {
      thread_id,
      branch_id,
      version: complete ? 4 : 3,
      created_at,
      ...(complete ? {} : { active_turn_id: turn_id }),
    }
    const child = { thread_id, branch_id: fork, version: 0, created_at, from_turn_id: turn_id }
    if (req.method() === "POST") {
      expect(headers["idempotency-key"]).toBeTruthy()
      if (url.pathname.endsWith("/feedback")) {
        expect(req.postDataJSON()).toEqual({ category: "wrong_value" })
        return send({ feedback_id: randomUUID(), turn_id }, 201)
      }
      if (url.pathname.endsWith("/branches")) {
        expect(req.postDataJSON()).toEqual({ from_turn_id: turn_id })
        forked = true
        return send(child, 201)
      }
      if (url.pathname.endsWith("/cancel")) {
        cancelled = true
        return send(ticket, 202)
      }
    }
    if (url.pathname.endsWith("/threads"))
      return send({
        items: [{ thread_id, title: "Retail review", root_branch_id: branch_id, created_at }],
      })
    if (url.pathname === "/v1/threads/" + thread_id)
      return send({ thread_id, title: "Retail review", root_branch_id: branch_id, created_at })
    if (url.pathname.endsWith("/branches")) return send({ items: forked ? [branch, child] : [branch] })
    if (url.pathname.endsWith("/turns"))
      return send({
        items: url.searchParams.get("branch_id") === fork ? [] : [complete ? done : running],
      })
    if (url.pathname.includes("/results/"))
      return send(
        url.searchParams.get("cursor") === "more"
          ? { ...result, rows: [["F", "80.00"]] }
          : { ...result, next_cursor: "more" },
      )
    if (url.pathname.endsWith("/events")) {
      if (forked) return route.fulfill({ contentType: "text/event-stream", body: ": pending\n\n" })
      cursors.push(headers["last-event-id"])
      if (cursors.length === 1)
        return route.fulfill({
          contentType: "text/event-stream",
          body: ": heartbeat\r\n\r\n" + frame(2) + "id: 3",
        })
      complete = true
      return route.fulfill({
        contentType: "text/event-stream",
        body: [2, 3, 4, 5, 6].map((n) => frame(n)).join(""),
      })
    }
    if (url.pathname.endsWith(turn_id))
      return send(
        cancelled ? { ...running, last_event_id: 7, status: "cancelled" } : complete ? done : running,
      )
    throw new Error("Unexpected route")
  })
  await page.goto("/")
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click({ timeout: 5000 })
  await page.getByLabel("Test session token").fill(token)
  await click("Open workspace")
  await click("Retail review")
  await expect(page.getByText(done.answer)).toHaveCount(1)
  expect(cursors).toEqual(["1", "2"])
  await expect(page.getByText(done.text)).toHaveCount(1)
  await click("View results")
  await expect(page.getByText("50.00")).toBeVisible()
  await click("Next rows")
  await expect(page.getByText("80.00")).toBeVisible()
  await click("Report incorrect value")
  await expect(page.getByText("Incorrect value reported")).toBeVisible()
  await click("Fork here")
  await expect(page.getByRole("button", { name: "Branch " + fork.slice(0, 8) })).toHaveAttribute(
    "aria-pressed",
    "true",
  )
  await expect(page.getByText(done.answer)).toHaveCount(0)
  await expect(page.getByText("80.00")).toHaveCount(0)
  complete = false
  await click("Original")
  await click("Cancel request")
  await expect(page.getByText("cancelled", { exact: true })).toBeVisible()
  await click("Sign out")
  await expect(page.getByText(done.text)).toHaveCount(0)
  expect(messages).toEqual([])
})

test("a foreign event cannot update a visible turn", async () => {
  const api = new KestrelClient(
    () => randomUUID(),
    async () =>
      new Response(frame(2, randomUUID()), { headers: { "Content-Type": "text/event-stream" } }),
  )
  const seen: number[] = []
  await expect(
    follow(api, running, new AbortController().signal, (t) => seen.push(t.last_event_id)),
  ).rejects.toThrow("wrong_turn")
  expect(seen).toEqual([1])
})

test("a stream cannot accumulate an unlimited frame", async () => {
  await expect(frames(new Response("x".repeat(17000))).next()).rejects.toThrow("frame_too_large")
})

for (const outcome of ["expired", "hidden", "reset", "elapsed"]) {
  test("authorized result followed by " + outcome, async ({ page }, testInfo) => {
    if (outcome === "elapsed") await page.clock.install({time: new Date(Date.now())})
    const root = { thread_id, branch_id, version: 4, created_at }
    const clean = { thread_id, branch_id: randomUUID(), version: 0, created_at }
    let read = false
    await page.route("**/v1/**", async route => {
      const req = route.request()
      const url = new URL(req.url())
      const send = (json: unknown, status = 200) => route.fulfill({status, json})
      if (url.pathname.endsWith("/threads"))
        return send({ items: [{ thread_id, root_branch_id: branch_id, title: "Retail review", created_at }] })
      if (url.pathname === "/v1/threads/" + thread_id)
        return send({ thread_id, title: "Retail review", root_branch_id: branch_id, created_at })
      if (url.pathname.endsWith("/branches")) {
        if (req.method() === "GET") return send({items: [root]})
        expect(req.postDataJSON()).toEqual({})
        expect(req.headers()["idempotency-key"]).toBeTruthy()
        return send(clean, 201)
      }
      if (url.pathname.endsWith("/turns"))
        return send({items: url.searchParams.get("branch_id") === branch_id ? [done] : []})
      if (!url.pathname.endsWith(result.result_id)) throw Error("unexpected route")
      if (!read) {
        read = true
        return send(result)
      }
      const expired = outcome === "expired"
      return send({ code: expired ? "result_expired" : "not_found",
        request_id: randomUUID(), detail: "Private label" }, expired ? 410 : 404)
    })
    const click = (name: string) => page.getByRole("button", {name, exact: true}).click({timeout: 5000})
    await page.goto("/")
    await page.getByLabel("Test session token").fill(randomUUID())
    await click("Open workspace")
    await click("Retail review")
    await click("View results")
    const panel = page.locator(".results")
    for (const item of [result.source, "net_revenue · revision 5 · INR", "country = India",
      "Fixed membership", "2024-01-01 to before 2025-01-01", result.as_of, result.expires_at])
      await expect(panel).toContainText(item)
    const amounts = await panel.locator("tbody td:last-child").allTextContents()
    expect(amounts.reduce((sum, x) => sum + Number(x), 0)).toBe(180)
    if (outcome === "reset") {
      await page.screenshot({path: testInfo.outputPath("fixed.png"), fullPage: true})
      await page.getByLabel("Question").fill("unused draft")
      await click("Reset analysis")
      await expect(page.getByRole("button", {name: "Branch " + clean.branch_id.slice(0,8)}))
        .toHaveAttribute("aria-pressed", "true")
      await expect(page.getByLabel("Question")).toHaveValue("")
      await expect(page.getByText(done.answer)).toHaveCount(0)
      await click("Original")
      await expect(page.getByText(done.answer)).toBeVisible()
    } else {
      if (outcome === "elapsed") await page.clock.fastForward(86400001)
      else await click("View results")
      if (outcome === "expired" || outcome === "elapsed") {
        await expect(page.getByText(/This result expired/)).toBeVisible()
        await expect(page.getByText(done.answer)).toHaveCount(0)
        await expect(page.getByText("Analysis details")).toHaveCount(0)
        await expect(page.getByLabel("Question")).toBeDisabled()
      }
      else {
        await expect(page.getByLabel("Test session token")).toBeVisible()
        await expect(page.locator("body")).not.toContainText(/expired|India|Retail review/)
      }
      await expect(page.locator("body")).not.toContainText("Private label")
      await page.screenshot({path: testInfo.outputPath(outcome + ".png"), fullPage: true})
    }
    await expect(panel).toHaveCount(0)
  })
}

test("retry a lost thread receipt, then deny a mismatched thread before reading its history", async ({
  page,
}) => {
  const created = { thread_id, root_branch_id: branch_id, title: "Winter review", created_at }
  const admissions: string[] = []
  let lists = 0,
    reads = 0,
    branches = 0
  await page.route("**/v1/**", async (route) => {
    const req = route.request(),
      path = new URL(req.url()).pathname
    if (path === "/v1/threads" && req.method() === "POST") {
      expect(req.postDataJSON()).toEqual({ title: created.title })
      admissions.push(req.headers()["idempotency-key"])
      if (admissions.length === 1) return route.abort()
      return route.fulfill({ status: 201, json: created })
    }
    if (path === "/v1/threads") {
      lists++
      return route.fulfill({ json: { items: lists === 1 ? [] : [created] } })
    }
    if (path.endsWith("/branches")) {
      branches++
      return route.fulfill({ json: { items: [{ thread_id, branch_id, version: 0, created_at }] } })
    }
    if (path.endsWith("/turns")) return route.fulfill({ json: { items: [] } })
    if (path === "/v1/threads/" + thread_id) {
      reads++
      if (reads === 1)
        return route.fulfill({ json: { ...created, title: "Foreign thread", thread_id: randomUUID() } })
      return route.fulfill({
        status: 404,
        json: { code: "not_found", detail: "Private", request_id: randomUUID() },
      })
    }
    throw Error("unexpected request")
  })
  await page.goto("/")
  await page.getByLabel("Test session token").fill(randomUUID())
  await page.getByRole("button", { name: "Open workspace" }).click()
  const title = page.getByLabel("Thread name")
  await title.fill("  Winter review  ")
  await title.press("Enter")
  const alert = page.getByRole("main").getByRole("alert")
  await expect(alert).toContainText("Refresh before trying")
  await page.getByRole("button", { name: /New thread/ }).click()
  await expect(page.getByLabel("Question")).toBeEnabled()
  expect(admissions).toHaveLength(2)
  expect(admissions[0]).toBeTruthy()
  expect(admissions[0]).toBe(admissions[1])
  await expect(title).toHaveValue("")
  const thread = page.getByRole("button", { name: created.title })
  await thread.click()
  await expect(alert).toBeVisible()
  await expect(page.getByRole("heading", { name: "Foreign thread" })).toHaveCount(0)
  await expect(page.getByLabel("Question")).toHaveCount(0)
  expect(branches).toBe(1)
  await thread.click()
  await expect(page.getByLabel("Test session token")).toBeVisible()
  await expect(page.locator("body")).not.toContainText(created.title)
  expect(branches).toBe(1)
})

test("pending thread creation removes the previous composer before admission", async ({ page }) => {
  const first = { thread_id, root_branch_id: branch_id, title: "Prior", created_at }
  const next = {
    ...first,
    thread_id: randomUUID(),
    root_branch_id: randomUUID(),
    title: "New analysis",
  }
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route("**/v1/**", async (route) => {
    const req = route.request(),
      path = new URL(req.url()).pathname
    const send = (json: unknown, status = 200) => route.fulfill({ json, status })
    if (path === "/v1/threads" && req.method() === "POST") {
      await gate
      return send(next, 201)
    }
    if (path === "/v1/threads") return send({ items: [first] })
    if (path.endsWith(first.thread_id)) return send(first)
    if (path.endsWith("/branches")) {
      const t = path.includes(first.thread_id) ? first : next
      return send({
        items: [{ thread_id: t.thread_id, branch_id: t.root_branch_id, version: 0, created_at }],
      })
    }
    if (path.endsWith("/turns") && req.method() === "GET") return send({ items: [] })
    throw Error("unexpected request")
  })
  await page.goto("/")
  await page.getByLabel("Test session token").fill(randomUUID())
  await page.getByRole("button", { name: "Open workspace" }).click()
  await page.getByRole("button", { name: "Prior" }).click()
  const input = page.getByLabel("Question")
  await input.fill("Do not copy")
  await page.getByLabel("Thread name").fill(next.title)
  await page.getByRole("button", { name: /New thread/ }).click()
  try {
    await expect(page.getByText("Opening workspace…")).toBeVisible()
    await expect(input).toHaveCount(0)
    await expect(page.getByRole("button", { name: "Ask", exact: true })).toHaveCount(0)
  } finally {
    release()
  }
  await expect(page.getByRole("heading", { name: next.title })).toBeVisible()
  await expect(input).toBeEnabled()
  await expect(input).toHaveValue("")
})

test("the static sign-in shell cannot submit a session before hydration", async ({ browser, baseURL }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL })
  try {
    const page = await context.newPage()
    const response = await page.goto("/")
    expect(response?.headers()["content-security-policy"]).toContain("form-action 'none'")
    const field = page.getByLabel("Test session token")
    await expect(field).toBeDisabled()
    await expect(page.getByRole("button", { name: "Open workspace" })).toBeDisabled()
    await expect(page.locator("form.entry")).toHaveAttribute("method", "post")
    expect(await field.evaluate((el: HTMLInputElement) => {
      el.disabled = false
      el.value = "inert-browser-control"
      return [...new FormData(el.form!).entries()].length
    })).toBe(0)
  } finally {
    await context.close()
  }
})

test("session field stays out of native serialization when active", async ({ page }) => {
  await page.goto("/")
  const input = page.getByLabel("Test session token")
  await expect(input).toBeEnabled()
  await input.fill("inert-browser-control")
  expect(await page.locator("form.entry").evaluate((el: HTMLFormElement) =>
    [...new FormData(el).entries()].length)).toBe(0)
  await expect(page.locator("form.entry")).toHaveAttribute("aria-busy", "false")
})

for (const outcome of [200, 503, 403]) {
  test("thread receipt refresh finishes before branch reads, HTTP " + outcome, async ({ page }) => {
    const thread = { thread_id, title: "New comparison", root_branch_id: branch_id, created_at }
    let unblock!: () => void
    const gate = new Promise<void>((resolve) => { unblock = resolve })
    let requests = 0, posts = 0, reads = 0
    const seen: string[] = []
    await page.route("**/v1/**", async (route) => {
      const req = route.request()
      const path = new URL(req.url()).pathname
      if (req.method() === "POST" && path === "/v1/threads") {
        posts++
        seen.push("create")
        return route.fulfill({status:201, json:thread})
      }
      if (path === "/v1/threads") {
        if (++requests === 1) return route.fulfill({json:{items:[]}})
        seen.push("refresh")
        await gate
        seen.push("settled")
        return route.fulfill({status:outcome,json:outcome === 200 ? {items:[thread]} : {
          code:outcome===403 ? "action_denied" : "service_busy", detail:"Unavailable", request_id:randomUUID(),
        }})
      }
      if (path.endsWith("/branches")) {
        reads++
        seen.push("branch")
        return route.fulfill({json:{items:[{thread_id,branch_id,version:0,created_at}]}})
      }
      if (path.endsWith("/turns")) {
        seen.push("turns")
        return route.fulfill({json:{items:[]}})
      }
      throw Error("Unexpected read")
    })
    await page.goto("/")
    await page.getByLabel("Test session token").fill(randomUUID())
    await page.getByRole("button",{name:"Open workspace"}).click()
    await page.getByLabel("Thread name").fill(thread.title)
    await page.getByRole("button",{name:/New thread/}).click()
    try {
      await expect.poll(()=>requests).toBe(2)
      await expect(page.getByText("Opening workspace…")).toBeVisible()
      expect(reads).toBe(0)
    } finally {
      unblock()
    }
    if (outcome === 403) {
      await expect(page.getByLabel("Test session token")).toBeVisible()
      await expect(page.locator("body")).not.toContainText(thread.title)
      expect(seen).toEqual(["create","refresh","settled"])
    } else {
      await expect(page.getByLabel("Question",{exact:true})).toBeEnabled()
      expect(seen).toEqual(["create","refresh","settled","branch","turns"])
      if(outcome===503) await expect(page.getByText(/Thread created\. Refresh/)).toBeVisible()
    }
    expect(posts).toBe(1)
  })
}
