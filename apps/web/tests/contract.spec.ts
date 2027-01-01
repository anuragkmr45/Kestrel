import { expect, test } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { KestrelClient } from "../lib/api/generated/client"
import { ApiError, ProtocolError, LostReceipt, validate } from "../lib/api/transport"

const wire = JSON.parse(readFileSync("../../examples/api/cohort.json", "utf8"))
const ticket = wire[0].response.payload
const args = { thread_id: ticket.thread_id, idempotency_key: wire[0].key, body: wire[0].request.payload }

test("OpenAPI fixtures pass locally and undocumented fields fail", () => {
  for (const exchange of wire) {
    for (const message of [exchange.request, exchange.response]) {
      if (message) validate(message.schema, message.payload)
    }
  }
  validate("CreateBranch", {})
  expect(() => validate("TurnTicket", { ...ticket, turn_id: randomUUID() })).toThrow(ProtocolError)
  expect(() => validate("Turn", { ...wire[1].response.payload, clarification: undefined })).toThrow(ProtocolError)
  expect(() => validate("ResultPage", { ...wire[4].response.payload, rows: [["A"]] })).toThrow(ProtocolError)
})

test("invalid turn is rejected before transport", async () => {
  let calls = 0
  const api = new KestrelClient(() => randomUUID(), async () => { calls++; return new Response() })
  for (const bad of [{ text: " " }, { text: "\u0000" }, { text: "\ud800" }, { expected_version: -1 },
    { expected_version: 2 ** 53 }, { tenant_id: randomUUID() }, { sql: "invalid" }]) {
    await expect(api.createTurn({ ...args, body: { ...args.body, ...bad } })).rejects.toThrow(ProtocolError)
  }
  await expect(api.createTurn({ ...args, idempotency_key: "invalid" })).rejects.toThrow(ProtocolError)
  expect(calls).toBe(0)
})

test("command uses the local origin and keeps the original command key", async () => {
  const token = randomUUID()
  let attempts = 0
  const api = new KestrelClient(() => token, async (path, init) => {
    const headers = new Headers(init?.headers)
    expect(path).toBe("/v1/threads/" + ticket.thread_id + "/turns")
    expect(init?.redirect).toBe("error")
    expect(init?.mode).toBe("same-origin")
    expect(headers.get("authorization")).toBe("Bearer " + token)
    expect(headers.get("idempotency-key")).toBe(wire[0].key)
    expect(JSON.parse(String(init?.body))).toEqual(args.body)
    if (++attempts === 1) return Response.json(ticket, { status: 202 })
    return Response.json(wire[5].response.payload, { status: 409 })
  })
  expect(await api.createTurn(args)).toEqual(ticket)
  await expect(api.createTurn(args)).rejects.toThrow(ApiError)
  expect(attempts).toBe(2)
})

test("turn listing preserves the default wire request and opts in only on demand", async () => {
  const urls: string[] = []
  const api = new KestrelClient(() => randomUUID(), async path => {
    urls.push(String(path))
    return Response.json({ items: [] })
  })
  const target = { thread_id: ticket.thread_id, branch_id: ticket.branch_id }
  await api.listTurns(target)
  await api.listTurns({ ...target, order: "newest" })
  await api.listTurns({ ...target, order: "oldest" })
  const base = `/v1/threads/${ticket.thread_id}/turns?branch_id=${ticket.branch_id}`
  expect(urls).toEqual([base, base + "&order=newest", base + "&order=oldest"])
})

test("page bytes are bounded and streams carry an authenticated cursor", async () => {
  const api = new KestrelClient(() => randomUUID(), async (path, init) => {
    if (String(path).endsWith("/events")) {
      const headers = new Headers(init?.headers)
      expect(headers.get("last-event-id")).toBe("6")
      expect(headers.get("accept")).toBe("text/event-stream")
      return new Response(null, { status: 204 })
    }
    return Response.json("₹".repeat(350000))
  })
  await expect(api.listThreads()).rejects.toThrow("payload_too_large")
  expect((await api.getTurnEvents({ turn_id: ticket.turn_id, last_event_id: 6 })).status).toBe(204)
})

test("an interrupted 202 body holds the original command and never replays in transport", async () => {
  const controller = new AbortController()
  let sends = 0
  const api = new KestrelClient(() => randomUUID(), async (_, init) => {
    sends++
    expect(init?.signal).toBeTruthy()
    expect(init?.signal).not.toBe(controller.signal)
    const stream = new ReadableStream({
      start(out) {
        out.enqueue(new TextEncoder().encode('{"turn_id":'))
      },
      pull(out) {
        out.error(new TypeError("interrupted"))
      },
    })
    return new Response(stream, { status: 202, headers: { "Content-Type": "application/json" } })
  })
  await expect(api.createTurn(args, controller.signal)).rejects.toThrow(LostReceipt)
  expect(sends).toBe(1)
  expect(controller.signal.aborted).toBe(false)
})

test("caller cancellation, interrupted denial and broken reads do not authorize command replay", async () => {
  const controller = new AbortController()
  const aborted = new KestrelClient(() => randomUUID(), async (_, init) => {
    controller.abort()
    expect(init?.signal?.aborted).toBe(true)
    throw new TypeError("closed")
  })
  await expect(aborted.createTurn(args, controller.signal)).rejects.toThrow(TypeError)
  const denied = new KestrelClient(() => randomUUID(), async () =>
    new Response(new ReadableStream({ start(out) { out.error(new TypeError("closed")) } }), {
      status: 403, headers: { "Content-Type": "application/json" },
    }),
  )
  await expect(denied.createTurn(args)).rejects.toThrow(ProtocolError)
  const closed = new KestrelClient(() => randomUUID(), async () => {
    throw new DOMException("closed", "TimeoutError")
  })
  await expect(closed.createTurn(args)).rejects.toThrow(LostReceipt)
  await expect(closed.getTurn({ turn_id: ticket.turn_id })).rejects.toMatchObject({ name: "TimeoutError" })
})
