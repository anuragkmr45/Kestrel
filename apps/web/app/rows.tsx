import { useState } from "react"
import type { Column, ResultPage, Turn } from "../lib/api/generated/client"
import { ProtocolError } from "../lib/api/transport"

// Ignore JSON object insertion order. Preserve field presence, array order,
// and the exact values of all filters, dates, cohort references and units.
function projection(value: unknown) {
  return JSON.stringify(value, (_, field) =>
    field && typeof field === "object" && !Array.isArray(field)
      ? Object.fromEntries(Object.keys(field).sort().map((key) => [key, field[key]]))
      : field,
  )
}

function date(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const at = new Date(value + "T00:00:00Z")
  return Number.isFinite(at.valueOf()) && at.toISOString().startsWith(value)
}

function scalar(type: Column["type"], value: string | null) {
  if (value === null) return true
  switch (type) {
    case "text":
      return true
    case "decimal":
      return /^-?\d+(?:\.\d+)?$/.test(value)
    case "integer":
      return /^-?\d+$/.test(value)
    case "boolean":
      return value === "true" || value === "false"
    case "date":
      return date(value)
    case "timestamp":
      return (
        date(value.slice(0, 10)) &&
        /^.{10}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/i.test(value) &&
        Number.isFinite(Date.parse(value))
      )
  }
}

// Run after schema, row width and byte checks, before replacing the old page.
// The caller can be a failed turn that preserved a separately verified result.
export function checkRows(expected: Turn | ResultPage, next: ResultPage) {
  if (
    !expected.result_id ||
    next.result_id !== expected.result_id ||
    (expected.analysis && projection(expected.analysis) !== projection(next.analysis)) ||
    (!next.rows.length && next.next_cursor) ||
    next.rows.some((row) => row.some((v, i) => !scalar(next.columns[i].type, v)))
  )
    throw new ProtocolError("unexpected_result")
  if (
    "rows" in expected &&
    (!expected.next_cursor ||
      !next.rows.length ||
      next.next_cursor === expected.next_cursor ||
      next.as_of !== expected.as_of ||
      next.expires_at !== expected.expires_at ||
      next.source !== expected.source ||
      projection(next.columns) !== projection(expected.columns))
  )
    throw new ProtocolError("changed_result_page")
}

export function Rows({ result }: { result: ResultPage }) {
  const [query, search] = useState("")
  const [missing, onlyMissing] = useState(false)
  const needle = query.trim().toLowerCase()
  const filtered = missing || needle.length > 0
  const shown = filtered
    ? result.rows.filter(
        (row) =>
          (!missing || row.includes(null)) &&
          (!needle || row.some((value) => value !== null && value.toLowerCase().includes(needle))),
      )
    : result.rows
  if (!result.rows.length) return <p role="status">No rows matched this analysis.</p>
  return (
    <>
      {(result.rows.length > 1 || result.next_cursor) && (
        <div className="row-controls">
          <label>
            Find in this page
            <input
              type="search"
              autoComplete="off"
              maxLength={96}
              value={query}
              onChange={(event) => search(event.target.value)}
            />
          </label>
          <button type="button" aria-pressed={missing} onClick={() => onlyMissing(!missing)}>
            Rows with missing values
          </button>
          {(missing || query) && (
            <button
              type="button"
              onClick={() => {
                search("")
                onlyMissing(false)
              }}
            >
              Clear filters
            </button>
          )}
          <p aria-live="polite" aria-atomic="true">
            {shown.length
              ? `${shown.length} of ${result.rows.length} rows on this page.`
              : "No matching rows on this page."}
            {result.next_cursor && " More rows are available."}
            {filtered && " The saved analysis is unchanged."}
          </p>
        </div>
      )}
      {!!shown.length && (
        <div className="row-window" role="region" aria-label="Result rows" tabIndex={0}>
          <table aria-label="Authorized results">
            <thead>
              <tr>
                {result.columns.map((column, i) => (
                  <th key={i} scope="col" data-kind={column.type}>
                    {column.name} {column.unit}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((row, i) => (
                <tr key={i}>
                  {row.map((value, j) => (
                    <td
                      key={j}
                      data-missing={value === null}
                      data-kind={result.columns[j].type}
                    >
                      {value ?? "Unavailable"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
