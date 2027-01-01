import { expect, test } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { KestrelClient } from "../lib/api/generated/client"
import { ApiError, ProtocolError } from "../lib/api/transport"
import { loadPreview } from "../app/comparison"

const wire = JSON.parse(readFileSync("../../examples/api/cohort.json", "utf8"))
const board = { ...wire[8].response.payload, title: "India · Retained products (INR)" }
const turn = wire[7].response.payload
const id = board.dashboard_id
const fixed = { ...wire[4].response.payload, expires_at: new Date(Date.now() + 60000).toISOString() }
const ranked = {
  ...fixed,
  result_id: fixed.analysis.cohort.result_id,
  analysis: {
    ...fixed.analysis,
    cohort: undefined,
    period: { start: "2025-01-01", end_exclusive: "2026-01-01" },
    population: "rank",
    top_n: 5,
  },
  rows: [
    ["A", "90.00"],
    ["B", "80.00"],
    ["C", "70.00"],
    ["D", "60.00"],
    ["E", "50.00"],
  ],
}
const headers = {
  link: "</v1/turns/" + turn.turn_id + '>; rel="via"',
  "kestrel-chart-orientation": "vertical",
}
function controlled(change: (doc: any, index: number) => Response | void) {
  let index = 0
  const replies = [board, turn, ranked, fixed, board]
  const api = new KestrelClient(
    () => randomUUID(),
    async (path, init) => {
      expect(init?.mode).toBe("same-origin")
      expect(init?.cache).toBe("no-store")
      expect(init?.redirect).toBe("error")
      expect(String(path)).toMatch(/^\/v1\/(turns|results|dashboards)\/[0-9a-f-]{36}(\?limit=100)?$/)
      const i = index++
      const value = structuredClone(replies[i])
      return change(value, i) || Response.json(value, { headers: i === 0 || i === 4 ? headers : {} })
    },
  )
  return { read: () => loadPreview(api, id, new AbortController().signal), calls: () => index }
}

test("direct viewer follows only its verified turn and checks again after both result reads", async () => {
  const request = controlled(() => {})
  const got = await request.read()
  expect(got.orientation).toBe("vertical")
  expect(got.source.turn_id).toBe(turn.turn_id)
  expect(request.calls()).toBe(5)
})
test("viewer does not issue a follow-up for arbitrary or duplicate links and missing orientation", async () => {
  for (const bad of [
    {},
    { link: headers.link },
    { ...headers, link: headers.link + ", " + headers.link },
    { ...headers, link: headers.link.replace("</", "<https://invalid.invalid/") },
    { ...headers, link: headers.link.replace(">", "?other=1>") },
    { ...headers, link: headers.link.replace(">", "#other>") },
    { ...headers, "kestrel-chart-orientation": "horizontal, vertical" },
  ]) {
    const testCase = controlled((doc) => Response.json(doc, { headers: bad as HeadersInit }))
    await expect(testCase.read()).rejects.toThrow(ProtocolError)
    expect(testCase.calls()).toBe(1)
  }
})
test("withdrawal and changed evidence never return a private preview", async () => {
  const denied = controlled((_, i) => {
    if (i === 4)
      return Response.json(
        { code: "action_denied", request_id: randomUUID(), detail: "Unavailable" },
        { status: 403 },
      )
  })
  await expect(denied.read()).rejects.toThrow(ApiError)
  for (const [i, change] of [
    [
      1,
      (d: any) => {
        d.dashboard_id = randomUUID()
      },
    ],
    [
      1,
      (d: any) => {
        d.analysis.filters[0].values = ["Other"]
      },
    ],
    [
      2,
      (d: any) => {
        d.rows[1][0] = "A"
      },
    ],
    [
      3,
      (d: any) => {
        d.rows.reverse()
      },
    ],
    [
      3,
      (d: any) => {
        d.expires_at = new Date(0).toISOString()
      },
    ],
    [
      4,
      (d: any) => {
        d.revision++
      },
    ],
    [
      4,
      (d: any) =>
        Response.json(d, { headers: { ...headers, "kestrel-chart-orientation": "horizontal" } }),
    ],
    [
      4,
      (d: any) =>
        Response.json(d, {
          headers: { ...headers, link: "</v1/turns/" + randomUUID() + '>; rel="via"' },
        }),
    ],
  ] as const) {
    await expect(controlled((doc, n) => (n === i ? change(doc) : undefined)).read()).rejects.toThrow(
      ProtocolError,
    )
  }
})

test("reject an internally aligned but reordered cohort and accept ties only in identifier order", async () => {
  const swapped = controlled((doc, i) => {
    if (i === 2 || i === 3) [doc.rows[0], doc.rows[1]] = [doc.rows[1], doc.rows[0]]
  })
  await expect(swapped.read()).rejects.toThrow("unmatched_series")
  for (const reverse of [false, true]) {
    const tie = controlled((doc, i) => {
      if (i === 2) doc.rows[0][1] = doc.rows[1][1]
      if (reverse && (i === 2 || i === 3))
        [doc.rows[0], doc.rows[1]] = [doc.rows[1], doc.rows[0]]
    })
    if (reverse) await expect(tie.read()).rejects.toThrow("unmatched_series")
    else expect((await tie.read()).ranked.rows[0]).toEqual(["A", "80.00"])
  }
  await expect(
    controlled((doc, i) => {
      if (i === 2) doc.rows[0][1] = null
    }).read(),
  ).rejects.toThrow("unmatched_series")
})
