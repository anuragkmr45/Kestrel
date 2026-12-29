import { expect, test, Page } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import type { Turn } from "../lib/api/generated/client"

const wire = JSON.parse(readFileSync("../../examples/api/cohort.json", "utf8"))
const base: Turn = wire[3].response.payload
const { thread_id, branch_id, created_at } = base
const another = randomUUID()
const target = { thread_id, root_branch_id: branch_id, created_at, title: "Previous analysis" }
const away = { ...target, thread_id: another, title: "Empty analysis" }
const rows = Array.from(
  { length: 100 },
  (_, i): Turn => ({
    ...base,
    turn_id: randomUUID(),
    text: "Question " + (i + 1),
    expected_version: i,
    committed_version: i + 1,
    created_at: new Date(Date.parse(created_at) + i * 1000).toISOString(),
  }),
)
const role = (page: Page, name: string) => page.getByRole("button", { name, exact: true })
const ready = (page: Page) => page.getByLabel("Question", { exact: true })
type Fail =
  | "invalid_cursor"
  | "unknown_parameter"
  | "forbidden"
  | "delay"
  | "cross_branch"
  | "version"
  | "repeated"
  | "oversize"
  | "auth"
type Options = {
  legacy?: boolean
  failure?: Fail
  initial?: number
  active?: boolean
  changed?: "version" | "active" | "stable"
}
async function setup(page: Page, options: Options = {}) {
  const all = rows.slice(0, options.initial ?? rows.length)
  const steps: string[] = []
  const writes: number[] = []
  let release!: () => void
  const wait = new Promise<void>((resolve) => {
    release = resolve
  })
  let entered!: () => void
  const started = new Promise<void>((resolve) => {
    entered = resolve
  })
  let completed!: () => void
  const ended = new Promise<void>((resolve) => {
    completed = resolve
  })
  let version = all.length - Number(!!options.active)
  const pending = options.active && all.at(-1)
  let pendingId = pending ? pending.turn_id : undefined
  const ticket = wire[0].response.payload
  await page.route("**/v1/**", async (route) => {
    const req = route.request(),
      url = new URL(req.url()),
      path = url.pathname
    const send = (json: unknown, status = 200) => route.fulfill({ json, status })
    const error = (code: string, status = 400) =>
      send({ code, request_id: randomUUID(), detail: "Private message" }, status)
    if (req.method() === "POST") {
      if (!path.endsWith("/turns")) return error("forbidden", 403)
      const body = req.postDataJSON()
      writes.push(body.expected_version)
      const next = {
        ...base,
        turn_id: randomUUID(),
        expected_version: version,
        committed_version: ++version,
        text: body.text,
      }
      all.push(next)
      const status_url = "/v1/turns/" + next.turn_id
      return send(
        { ...ticket, turn_id: next.turn_id, status_url, events_url: status_url + "/events" },
        202,
      )
    }
    if (path === "/v1/threads") return send({ items: [target, away] })
    const isAway = path.includes(another)
    if (path.endsWith("/branches")) {
      if (!isAway) steps.push("branch")
      return send({
        items: [
          {
            thread_id: isAway ? another : thread_id,
            branch_id,
            created_at,
            version: isAway ? 0 : version,
            ...(pendingId && !isAway ? { active_turn_id: pendingId } : {}),
          },
        ],
      })
    }
    if (path.endsWith("/turns")) {
      if (isAway) return send({ items: [] })
      const order = url.searchParams.get("order")
      const start = Number(url.searchParams.get("cursor") ?? "0")
      steps.push((order ?? "default") + "-" + start)
      if (order && options.legacy) return error("unknown_parameter")
      if (options.failure === "auth") return error("unauthenticated", 401)
      const items = (order ? [...all].reverse() : all).slice(start, start + 25)
      if (pending && pendingId && start === 0) {
        const { turn_id, expected_version, text, created_at } = pending
        items[0] = {
          thread_id,
          branch_id,
          turn_id,
          expected_version,
          text,
          created_at,
          status: "running",
          last_event_id: 1,
        }
      }
      if (options.legacy && !order && !start) {
        if (options.changed === "version") version++
        if (options.changed === "active") pendingId = randomUUID()
      }
      if (start && options.failure) {
        if (options.failure === "delay") {
          entered()
          await wait
          try {
            await send({ items })
          } catch {
          } finally {
            completed()
          }
          return
        }
        if (options.failure === "cross_branch") items[0] = { ...items[0], branch_id: randomUUID() }
        else if (options.failure === "version") version++
        else if (options.failure === "repeated") items[1] = items[0]
        else if (options.failure === "oversize") items.push(rows[0])
        else return error(options.failure, options.failure === "forbidden" ? 403 : 400)
      }
      return send({ items, ...(start + 25 < all.length ? { next_cursor: String(start + 25) } : {}) })
    }
    if (path.includes("/turns/")) {
      const turn = all.find((t) => path.endsWith(t.turn_id))
      if (turn && turn.turn_id === pendingId) {
        steps.push("active")
        version = turn.committed_version!
        pendingId = undefined
      }
      if (turn) return send(turn)
    }
    if (path.includes("/results/"))
      return send({
        ...wire[4].response.payload,
        expires_at: new Date(Date.now() + 86400000).toISOString(),
      })
    if (path.endsWith(thread_id) || path.endsWith(another)) return send(isAway ? away : target)
    throw new Error("Unexpected route")
  })
  await page.goto("/")
  await page.getByLabel("Test session token").fill(randomUUID())
  await role(page, "Open workspace").click()
  await role(page, target.title).click()
  return { steps, writes, release, started, ended }
}

const headings = (page: Page) => page.getByRole("article").getByRole("heading", { level: 2 })
const range = (start: number) => Array.from({ length: 25 }, (_, i) => "Question " + (i + start))
test("100 turns, newest window first, chronological display and fresh authority after paging", async ({
  page,
}) => {
  const log = await setup(page)
  await expect(headings(page)).toHaveText(range(76))
  await expect(ready(page)).toBeEnabled()
  expect(log.steps).toEqual(["branch", "newest-0"])
  await role(page, "View results").last().click()
  await expect(page.getByRole("region", { name: "Query results" })).toHaveCount(1)
  for (const start of [51, 26, 1]) {
    await role(page, "Older messages").click()
    await expect(headings(page)).toHaveText(range(start))
    await expect(page.getByRole("group", { name: "Message history" })).toBeFocused()
    await expect(page.getByRole("region", { name: "Query results" })).toHaveCount(0)
    await expect(ready(page)).toBeDisabled()
    for (const action of ["Fork here", "Report incorrect value", "Reset analysis", "Ask"])
      await expect(role(page, action).first()).toBeDisabled()
  }
  await expect(role(page, "Older messages")).toHaveCount(0)
  await role(page, "Latest messages").click()
  await expect(headings(page)).toHaveText(range(76))
  await expect(ready(page)).toBeEnabled()
  expect(log.steps).toEqual([
    "branch",
    "newest-0",
    "newest-25",
    "newest-50",
    "newest-75",
    "branch",
    "newest-0",
  ])
  expect(log.writes).toEqual([])
})

test("active turn is refreshed once and appears exactly once", async ({ page }) => {
  const log = await setup(page, { active: true })
  await expect(headings(page)).toHaveText(range(76))
  await expect(ready(page)).toBeEnabled()
  expect(log.steps).toEqual(["branch", "newest-0", "active"])
  await ready(page).fill("Save this question")
  await expect(role(page, "Older messages")).toBeDisabled()
  await role(page, "Ask").click()
  await expect(headings(page)).toHaveText([...range(77).slice(0, 24), "Save this question"])
  expect(log.writes).toEqual([100])
  await expect(role(page, "Older messages")).toHaveCount(0)
  await role(page, "Refresh history").click()
  await role(page, "Older messages").click()
  await expect(headings(page)).toHaveText(range(52))
})

test("long active conversation stays within one page and can recover its beginning", async ({
  page,
}) => {
  const log = await setup(page, { initial: 0 })
  for (let i = 1; i <= 30; i++) {
    await ready(page).fill("New question " + i)
    await role(page, "Ask").click()
    await expect(headings(page).last()).toHaveText("New question " + i)
    await expect(headings(page)).toHaveCount(Math.min(i, 25))
  }
  await expect(headings(page).first()).toHaveText("New question 6")
  await role(page, "Refresh history").click()
  await role(page, "Older messages").click()
  await expect(headings(page)).toHaveText([1, 2, 3, 4, 5].map((i) => "New question " + i))
  expect(log.writes).toEqual(Array.from({ length: 30 }, (_, i) => i))
})
for (const failure of [
  "invalid_cursor",
  "unknown_parameter",
  "cross_branch",
  "repeated",
  "oversize",
] as const) {
  test("clears the private window on " + failure + " without an older API retry", async ({ page }) => {
    const log = await setup(page, { failure })
    await role(page, "Older messages").click()
    await expect(page.getByRole("main").getByRole("alert")).toBeVisible()
    await expect(page.getByRole("article")).toHaveCount(0)
    await expect(ready(page)).toBeDisabled()
    await expect(page.getByText("Private message")).toHaveCount(0)
    expect(log.steps).toEqual(["branch", "newest-0", "newest-25"])
    await role(page, "Refresh branch").click()
    await expect(headings(page)).toHaveText(range(76))
    await expect(ready(page)).toBeEnabled()
  })
}
for (const failure of ["forbidden", "auth"] as const) {
  test("sign out on history " + failure + " without fallback", async ({ page }) => {
    const log = await setup(page, { failure })
    if (failure === "forbidden") await role(page, "Older messages").click()
    await expect(page.getByLabel("Test session token")).toHaveValue("")
    await expect(page.getByRole("article")).toHaveCount(0)
    expect(log.steps.filter((s) => s.startsWith("default"))).toHaveLength(0)
  })
}

test("switching threads fences a delayed older page", async ({ page }) => {
  const log = await setup(page, { failure: "delay" })
  await role(page, "Older messages").click()
  await log.started
  await expect(page.getByRole("article")).toHaveCount(0)
  await role(page, away.title).click()
  await expect(page.getByRole("heading", { name: away.title })).toBeVisible()
  await expect(ready(page)).toBeEnabled()
  log.release()
  await log.ended
  await expect(page.getByRole("article")).toHaveCount(0)
  await expect(page.getByRole("main").getByRole("alert")).toHaveCount(0)
  expect(log.writes).toEqual([])
})
for (const stale of [false, true]) {
  test("oldest-only reader rechecks final head, stale=" + stale, async ({ page }) => {
    const log = await setup(page, { legacy: true, initial: 50, failure: stale ? "version" : undefined })
    await expect(headings(page)).toHaveText(range(1))
    await expect(ready(page)).toBeDisabled()
    await role(page, "Next messages").click()
    if (stale) {
      await expect(page.getByRole("main").getByRole("alert")).toContainText("branch changed")
      await expect(page.getByRole("article")).toHaveCount(0)
      await expect(ready(page)).toBeDisabled()
    } else {
      await expect(headings(page)).toHaveText(range(26))
      await expect(ready(page)).toBeEnabled()
    }
    expect(log.steps).toEqual(["branch", "newest-0", "default-0", "default-25", "branch"])
    expect(log.writes).toEqual([])
  })
}

for (const initial of [0, 1, 24, 25]) {
  for (const changed of ["version", "active", "stable"] as const) {
    test(`single legacy page of ${initial} rechecks ${changed} before write`, async ({ page }) => {
      const log = await setup(page, { legacy: true, initial, changed })
      if (changed === "stable") {
        await expect(ready(page)).toBeEnabled()
        await expect(headings(page)).toHaveCount(initial)
      } else {
        await expect(page.getByRole("main").getByRole("alert")).toContainText("branch changed", {
          timeout: 2500,
        })
        await expect(page.getByRole("article")).toHaveCount(0)
        await expect(ready(page)).toBeDisabled()
      }
      expect(log.steps).toEqual(["branch", "newest-0", "default-0", "branch"])
      expect(log.writes).toEqual([])
    })
  }
}
