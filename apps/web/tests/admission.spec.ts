import { expect, test, Page } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
const example = JSON.parse(readFileSync("../../examples/api/cohort.json", "utf8"))
const answer = example[3].response.payload
const { thread_id, branch_id, turn_id, created_at } = answer
const thread = { thread_id, root_branch_id: branch_id, created_at, title: "Action review" }
const url = "/v1/turns/" + turn_id
const receipt = { turn_id, thread_id, branch_id, status_url: url, events_url: url + "/events" }
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true })
const retry = (page: Page) => button(page, "Retry same request")
type Mode =
  | "drop"
  | "twice"
  | "denied"
  | "expired"
  | "conflict"
  | "delayed"
  | "malformed"
  | "read"
  | "busy"
  | "offline"
  | "tooLong"
  | "noDelay"
  | "changed"
async function submit(page: Page, mode: Mode, older = false) {
  const input = "Keep the original group."
  const sends: Array<{ id: string; path: string; body: string | null }> = []
  let committed = false
  const effects = new Set<string>()
  await page.route("**/v1/**", async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    const problem = (status: number, code: string, delay?: string) =>
      route.fulfill({
        status,
        headers: delay ? { "Retry-After": delay } : {},
        json: { code, request_id: randomUUID(), detail: "Reserved detail" },
      })
    if (path.includes("/results/"))
      return route.fulfill({
        json: {
          ...example[4].response.payload,
          expires_at: new Date(Date.now() + 86400000).toISOString(),
        },
      })
    if (path === url) {
      if (mode === "read") return route.abort("connectionreset")
      return route.fulfill({ json: { ...answer, text: input } })
    }
    if (req.method() === "POST") {
      const id = req.headers()["idempotency-key"]
      sends.push({ id, path, body: req.postData() })
      if (sends.length === 1) {
        if (mode === "busy") return problem(429, "admission_limited", "1")
        if (mode === "offline") return problem(503, "dependency_offline", "1")
        if (mode === "noDelay") return problem(429, "admission_limited")
        if (mode === "tooLong") return problem(429, "admission_limited", "60")
        if (mode === "denied") return problem(403, "action_denied")
        if (mode === "delayed") {
          // The competing edit can finish after eight seconds. Preserve the
          // definite rejection when it arrives inside the command budget.
          await new Promise((resolve) => setTimeout(resolve, 8400))
          return problem(409, "revision_conflict")
        }
        if (mode === "conflict") return problem(409, "version_conflict")
        if (mode === "malformed")
          return route.fulfill({ status: 202, json: { ...receipt, status_url: "/wrong" } })
      }
      if (mode === "changed" && sends.length === 2) return problem(403, "action_denied")
      committed = true
      effects.add(id)
      if ((mode !== "read" && sends.length === 1) || mode === "twice")
        return route.abort("connectionreset")
      return route.fulfill({ status: 202, json: receipt })
    }
    if (path === "/v1/threads") return route.fulfill({ json: { items: [thread] } })
    if (path.endsWith(thread_id)) return route.fulfill({ json: thread })
    if (path.endsWith("/branches"))
      return route.fulfill({
        json: {
          items: [
            {
              thread_id,
              branch_id,
              created_at,
              version: older ? (committed ? 5 : 4) : committed ? 4 : 3,
            },
          ],
        },
      })
    if (path.endsWith("/turns"))
      return route.fulfill({
        json: {
          items: older
            ? [
                answer,
                ...(committed
                  ? [
                      {
                        ...answer,
                        text: input,
                        turn_id: randomUUID(),
                        expected_version: 4,
                        committed_version: 5,
                      },
                    ]
                  : []),
              ]
            : committed
              ? [{ ...answer, text: input }]
              : [],
        },
      })
    throw Error("Unexpected request")
  })
  await page.goto("/")
  await page.getByLabel("Test session token").fill(randomUUID())
  await button(page, "Open workspace").click()
  await button(page, thread.title).click()
  await page.getByLabel("Question", { exact: true }).fill(input)
  await button(page, "Ask").click()
  return { sends, effects, input }
}
for (const mode of ["drop", "busy", "offline", "twice", "changed"] as const) {
  test("one explicit request replay, " + mode, async ({ page }) => {
    const { sends, effects, input } = await submit(page, mode)
    const panel = page.getByRole("region", { name: "Confirm request" })
    await expect(panel).toBeVisible()
    expect(sends).toHaveLength(1)
    await expect(page.getByText("Reserved detail")).toHaveCount(0)
    if (mode === "busy" || mode === "offline")
      await expect(button(page, "Waiting to retry…")).toBeDisabled()
    await retry(page).click()
    await expect(panel).toHaveCount(0)
    expect(sends).toHaveLength(2)
    expect(sends[0]).toEqual(sends[1])
    expect(sends[0].id).toBeTruthy()
    expect(JSON.parse(sends[0].body!)).toEqual({ text: input, branch_id, expected_version: 3 })
    expect(effects.size).toBe(1)
    if (mode === "changed") {
      await expect(page.getByLabel("Test session token")).toBeVisible()
      await expect(page.getByRole("article")).toHaveCount(0)
    } else if (mode === "twice") {
      await expect(page.getByRole("main").getByRole("alert")).toContainText("Refresh")
      await expect(retry(page)).toHaveCount(0)
      const inputBox = page.getByRole("textbox", { name: "Question", exact: true })
      await expect(inputBox).toBeDisabled()
      await expect(inputBox).toHaveValue(input)
      await expect(button(page, "Ask")).toBeDisabled()
    } else {
      await expect(page.getByRole("article")).toHaveCount(1)
      await expect(page.getByRole("article").getByRole("heading")).toHaveText(input)
      await expect(page.getByLabel("Question", { exact: true })).toBeEnabled()
    }
  })
}
for (const mode of ["conflict", "read", "tooLong", "noDelay", "denied", "malformed"] as const) {
  test("no command retry on " + mode, async ({ page }) => {
    const { sends } = await submit(page, mode)
    if (mode === "denied") await expect(page.getByLabel("Test session token")).toBeVisible()
    else await expect(page.getByRole("main").getByRole("alert")).toBeVisible()
    await expect(retry(page)).toHaveCount(0)
    expect(sends).toHaveLength(1)
  })
}
test("refresh reconciles the saved turn without submitting again", async ({ page }) => {
  const { sends, input } = await submit(page, "drop")
  await expect(retry(page)).toBeEnabled()
  await button(page, "Refresh branch").click()
  await expect(page.getByRole("article").getByRole("heading")).toHaveText(input)
  await expect(retry(page)).toHaveCount(0)
  expect(sends).toHaveLength(1)
})
test("an expired prompt cannot send a stale command", async ({ page }) => {
  await page.clock.install()
  const { sends } = await submit(page, "expired")
  await expect(retry(page)).toBeEnabled()
  await page.clock.fastForward(31000)
  await expect(retry(page)).toHaveCount(0)
  await expect(page.getByRole("main").getByRole("alert")).toContainText("expired")
  expect(sends).toHaveLength(1)
})

test("an unrelated read cannot clear uncertain admission", async ({ page }) => {
  const { sends } = await submit(page, "twice", true)
  await retry(page).click()
  await expect(page.getByRole("main").getByRole("alert")).toContainText("Refresh")
  await button(page, "View results").click()
  await expect(button(page, "Close results")).toBeVisible()
  await button(page, "Close results").click()
  await expect(button(page, "Ask")).toBeDisabled({ timeout: 1200 })
  await expect(button(page, "Reset analysis")).toBeDisabled()
  await expect(page.getByRole("main").getByRole("alert")).toContainText("Refresh")
  await button(page, "Refresh branch").click()
  await expect(page.getByRole("article")).toHaveCount(2)
  await expect(button(page, "Reset analysis")).toBeEnabled()
  expect(sends).toHaveLength(2)
})

test("a delayed revision conflict remains definitive", async ({ page }) => {
  const { sends } = await submit(page, "delayed")
  await expect(page.getByRole("main").getByRole("alert")).toContainText("dashboard changed", {
    timeout: 11500,
  })
  await expect(retry(page)).toHaveCount(0)
  await expect(button(page, "Ask")).toBeDisabled()
  expect(sends).toHaveLength(1)
})
