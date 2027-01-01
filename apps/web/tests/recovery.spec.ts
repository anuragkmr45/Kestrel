import { test, expect } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { KestrelClient, Turn } from "../lib/api/generated/client"
import { follow } from "../lib/replay"

const wire = JSON.parse(readFileSync("../../examples/api/cohort.json", "utf8"))
const last: Turn = wire[3].response.payload
const { thread_id, branch_id, turn_id, text, expected_version, created_at } = last
const first: Turn = {
  thread_id,
  branch_id,
  turn_id,
  text,
  expected_version,
  created_at,
  status: "running",
  last_event_id: 1,
}

function stream(...ids: number[]) {
  const body = ids
    .map((event_id) => {
      const event = {
        turn_id,
        event_id,
        occurred_at: created_at,
        stage: "resolve",
        status: event_id === 6 ? "succeeded" : "running",
      }
      return "id: " + event_id + "\nevent: turn\ndata: " + JSON.stringify(event) + "\n\n"
    })
    .join("")
  return new Response(body, { headers: { "Content-Type": "text/event-stream" } })
}

function scenario(...responses: Response[]) {
  const seen: number[] = []
  const sent: (string | null)[] = []
  const api = new KestrelClient(
    () => randomUUID(),
    async (_path, init) => {
      sent.push(new Headers(init?.headers).get("last-event-id"))
      const reply = responses.shift()
      if (!reply) throw new Error("unexpected reconnect")
      return reply
    },
  )
  return {
    seen,
    sent,
    run: () => follow(api, first, new AbortController().signal, (t) => seen.push(t.last_event_id)),
  }
}

test("gap resumes at the last contiguous event, duplicate stays invisible", async () => {
  const probe = scenario(stream(2, 4), stream(2, 3, 4, 5, 6), Response.json(last))
  await probe.run()
  expect(probe.sent).toEqual(["1", "2", null])
  expect(probe.seen).toEqual([1, 2, 3, 4, 5, 6])
})

test("expired replay window refreshes from the authorized snapshot", async () => {
  const expired = Response.json(
    { code: "event_window_expired", detail: "Expired", request_id: randomUUID() },
    { status: 410 },
  )
  const probe = scenario(
    expired,
    Response.json({ ...first, last_event_id: 5 }),
    stream(6),
    Response.json(last),
  )
  await probe.run()
  expect(probe.sent).toEqual(["1", null, "5", null])
  expect(probe.seen).toEqual([1, 5, 6])
})

test("no content ends replay after terminal confirmation", async () => {
  const probe = scenario(new Response(null, { status: 204 }), Response.json(last))
  await probe.run()
  expect(probe.sent).toEqual(["1", null])
  expect(probe.seen).toEqual([1, 6])
})

test("no content with a running snapshot fails closed", async () => {
  const probe = scenario(new Response(null, { status: 204 }), Response.json(first))
  await expect(probe.run()).rejects.toThrow("missing_snapshot")
  expect(probe.seen).toEqual([1])
})

test("never render a stale snapshot behind a terminal event", async () => {
  const probe = scenario(stream(2, 3, 4, 5, 6), Response.json({ ...first, last_event_id: 5 }))
  await expect(probe.run()).rejects.toThrow("missing_snapshot")
  expect(probe.seen).toEqual([1, 2, 3, 4, 5])
})
