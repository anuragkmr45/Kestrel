import { expect, test } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { checkRows } from "../app/rows"
import { ProtocolError } from "../lib/api/transport"
import type { ResultPage, Turn } from "../lib/api/generated/client"

const wire = JSON.parse(readFileSync("../../examples/api/cohort.json", "utf8"))
const turn: Turn = wire[3].response.payload
const first: ResultPage = { ...wire[4].response.payload, next_cursor: "second" }

test("row pages preserve ordered manifest, filters, source, cohort, calendar and snapshot", () => {
  checkRows(turn, first)
  const next = { ...first, next_cursor: undefined }
  checkRows(first, next)
  const reordered = Object.fromEntries(Object.entries(next.analysis).reverse())
  checkRows(first, { ...next, analysis: reordered as ResultPage["analysis"] })
  for (const mutate of [
    (p: ResultPage) => (p.result_id = randomUUID()),
    (p: ResultPage) => (p.analysis.cohort!.result_id = randomUUID()),
    (p: ResultPage) => (p.analysis.filters[0].values = ["Germany"]),
    (p: ResultPage) => (p.analysis.calendar = "other"),
    (p: ResultPage) => (p.analysis.metric_revision += 1),
    (p: ResultPage) => (p.analysis.period.start = "2023-01-01"),
    (p: ResultPage) => (p.source = "replacement"),
    (p: ResultPage) => (p.as_of = new Date(0).toISOString()),
    (p: ResultPage) => (p.expires_at = new Date(0).toISOString()),
    (p: ResultPage) => (p.columns[1].unit = "USD"),
    (p: ResultPage) => p.columns.reverse(),
    (p: ResultPage) => (p.next_cursor = "second"),
  ]) {
    const changed = structuredClone(next)
    mutate(changed)
    expect(() => checkRows(first, changed)).toThrow(ProtocolError)
  }
  expect(() => checkRows(turn, { ...first, rows: [] })).toThrow(ProtocolError)
  checkRows(turn, { ...next, rows: [] })
  expect(() => checkRows(first, { ...next, rows: [] })).toThrow(ProtocolError)
  expect(() => checkRows(next, next)).toThrow(ProtocolError)
})

test("exact values remain strings and missing values remain distinct", () => {
  for (const [type, valid, invalid] of [
    ["integer", "-9007199254740993", ["3.0", "+", "100%", "1\n"]],
    ["decimal", "-0.010", ["1e3", "NaN", " 45", "1,20", "1..2"]],
    ["boolean", "false", ["False", "yes", "0"]],
    ["date", "2024-02-29", ["2025-02-29", "2024-02-30", "2024/01/02"]],
    ["timestamp", "2024-03-01T10:30:20.120+05:30", ["2024-03-01T10:30:20", "2024-03-01T24:00:00Z"]],
  ] as const) {
    const row = (value: string | null) => ({
      ...first,
      columns: [{ type, name: "value" }],
      rows: [[value]],
    })
    for (const v of [null, valid]) checkRows(turn, row(v))
    for (const v of invalid) expect(() => checkRows(turn, row(v))).toThrow(ProtocolError)
  }
})
