import { useEffect, useRef, useState } from "react"
import { AnalysisView, Dashboard, KestrelClient, ResultPage, Turn } from "../lib/api/generated/client"
import { ApiError, dashboardSource, ProtocolError } from "../lib/api/transport"

export type Preview = {
  board: Dashboard
  ranked: ResultPage
  fixed: ResultPage
  source: Turn
  origin: string
  orientation: "vertical" | "horizontal"
  fixture: boolean
}

const title = "India · Retained products (INR)"

function approvedScope(view: AnalysisView | undefined, year: number) {
  if (!view) return false
  const [country] = view.filters
  return (
    view.period.start === year + "-01-01" &&
    view.period.end_exclusive === year + 1 + "-01-01" &&
    view.metric === "net_revenue" &&
    view.metric_revision === 5 &&
    view.currency === "INR" &&
    view.reporting_timezone === "Asia/Kolkata" &&
    view.calendar === "gregorian" &&
    !view.comparison_period &&
    view.dimensions.length === 1 &&
    view.dimensions[0] === "product_id" &&
    view.filters.length === 1 &&
    country.field === "country" &&
    country.operator === "eq" &&
    country.values.length === 1 &&
    country.values[0] === "India" &&
    (year === 2025
      ? view.population === "rank" && view.top_n === 5 && !view.cohort
      : view.population === "fixed" && !view.top_n && view.cohort?.mode === "fixed")
  )
}
export const pathPattern = /^\/bi\/dashboard\/([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})\/$/

export function sameBoard(current: Dashboard, before: Dashboard) {
  const a = dashboardSource(current),
    b = dashboardSource(before)
  return (
    current.dashboard_id === before.dashboard_id &&
    current.title === before.title &&
    current.revision === before.revision &&
    current.updated_at === before.updated_at &&
    current.url_path === before.url_path &&
    a?.turn === b?.turn &&
    a?.orientation === b?.orientation
  )
}

export async function loadPreview(
  api: KestrelClient,
  ref: Turn | string,
  signal: AbortSignal,
): Promise<Preview> {
  const prior = typeof ref === "string" ? undefined : ref
  const id = typeof ref === "string" ? ref : ref.dashboard_id
  if (!id) throw new ProtocolError("missing_dashboard")
  const check = () => api.getDashboard({ dashboard_id: id }, signal)
  const board = await check()
  const view = dashboardSource(board)
  const fixture =
    board.title === "Synthetic product comparison" &&
    !view &&
    !!prior &&
    [1, 2].includes(board.revision)
  if (
    board.dashboard_id !== id ||
    board.url_path !== "/bi/dashboard/" + id + "/" ||
    (!fixture && (board.title !== title || !view))
  )
    throw new ProtocolError("unknown_preview")
  // A logical link can outlive the original turn. Resolve today's authorized
  // source and orientation from the verified response, never from free text.
  const t = view ? await api.getTurn({ turn_id: view.turn }, signal) : prior
  if (
    !t ||
    t.status !== "succeeded" ||
    t.dashboard_id !== id ||
    t.dashboard_revision !== board.revision ||
    (view && t.turn_id !== view.turn) ||
    (prior && (prior.thread_id !== t.thread_id || prior.result_id !== t.result_id))
  )
    throw new ProtocolError("stale_source")
  const cohort = t.analysis?.cohort?.result_id
  if (
    !cohort ||
    !t.result_id ||
    t.result_id === cohort ||
    !approvedScope(t.analysis, 2024) ||
    (prior && prior.analysis?.cohort?.result_id !== cohort)
  )
    throw new ProtocolError("missing_series")
  const ranked = await api.getResult({ result_id: cohort, limit: 100 }, signal)
  const fixed = await api.getResult({ result_id: t.result_id, limit: 100 }, signal)
  const invalid = (p: ResultPage, year: number) =>
    p.next_cursor ||
    !approvedScope(p.analysis, year) ||
    p.columns.length !== 2 ||
    p.columns[0].name !== "product_id" ||
    p.columns[0].type !== "text" ||
    p.columns[1].name !== "net_revenue" ||
    p.columns[1].type !== "decimal" ||
    p.columns[1].unit !== "INR" ||
    p.rows.length !== 5 ||
    p.rows.some(
      (row) =>
        row.length !== 2 ||
        !row[0] ||
        !/^[A-F]$/.test(row[0]) ||
        (row[1] !== null && !/^\d{1,12}\.\d{2}$/.test(row[1])),
    )
  if (
    ranked.result_id !== cohort ||
    fixed.result_id !== t.result_id ||
    ranked.as_of !== fixed.as_of ||
    fixed.analysis.cohort?.result_id !== cohort ||
    invalid(ranked, 2025) ||
    invalid(fixed, 2024) ||
    ranked.source !== fixed.source ||
    new Set(ranked.rows.map((row) => row[0])).size !== 5 ||
    !inRankOrder(ranked) ||
    ranked.rows.some((row, i) => row[0] !== fixed.rows[i][0])
  )
    throw new ProtocolError("unmatched_series")
  if (
    !sameBoard(await check(), board) ||
    !(Date.parse(ranked.expires_at) > Date.now() && Date.parse(fixed.expires_at) > Date.now())
  )
    throw new ProtocolError("stale_preview")
  signal.throwIfAborted()
  return {
    board,
    ranked,
    fixed,
    source: t,
    origin: prior?.turn_id ?? t.turn_id,
    fixture,
    orientation: view?.orientation ?? (board.revision === 2 ? "horizontal" : "vertical"),
  }
}

// Use the decimal strings checked by loadPreview for all displayed arithmetic.
// Number is used only to lay out the SVG.
const paise = (value: string) => BigInt(value.replace(".", ""))
const money = (value: bigint) => String(value / 100n) + "." + String(value % 100n).padStart(2, "0")

function inRankOrder(page: ResultPage) {
  // Both series could share an incorrect permutation. Reject it rather than
  // sorting the retained members or deriving a rank from the comparison year.
  return page.rows.every(([id, value], i, rows) => {
    if (value === null) return false
    if (!i) return true
    const [previous, higher] = rows[i - 1]
    const difference = paise(higher!) - paise(value)
    return difference > 0n || (difference === 0n && previous! < id!)
  })
}

function amount(page: ResultPage) {
  if (page.rows.some((row) => row[1] === null)) return "Unavailable"
  return money(page.rows.reduce((sum, row) => sum + paise(row[1]!), 0n))
}

function change(current: string | null, previous: string | null) {
  if (current === null || previous === null) return "Change unavailable"
  const diff = paise(current) - paise(previous)
  if (diff === 0n) return "No change"
  return diff > 0n ? "Up INR " + money(diff) : "Down INR " + money(-diff)
}

type Panel = {
  preview: Preview
  close: () => void
  revise?: () => void
  busy?: boolean
  checking?: boolean
  open?: (id: string) => void
}

export function Comparison({ preview, close, revise, busy, open, checking }: Panel) {
  const { board, ranked, fixed, orientation, fixture } = preview
  const horizontal = orientation === "horizontal"
  const [period, setPeriod] = useState<"both" | "prior">("both")
  const [editing, setEditing] = useState(false)
  // A local index into the authorized five rows. No query, dashboard write,
  // persistent filter or independent copy of the values.
  const [selected, select] = useState<number>()
  const toggle = (index: number) => select((before) => (before === index ? undefined : index))
  if (checking) return <p role="status">Checking private dashboard access…</p>
  const prior = period === "prior"
  const rows = ranked.rows.map(([product, current], i) => [product, current, fixed.rows[i][1]])
  const focus = selected === undefined ? undefined : rows[selected]
  const high = Math.max(1, ...rows.flatMap((r) => r.slice(1).map(Number)))
  const cap = Math.ceil(high / 20) * 20
  const step = (horizontal ? 220 : 540) / rows.length
  const next = horizontal ? "vertical" : "horizontal"
  return (
    <section
      className="results comparison"
      aria-label="Private comparison"
      onKeyDown={(event) => {
        if (event.key === "Escape") select(undefined)
      }}
    >
      <div className="board-heading">
        <small>
          {fixture ? "PRIVATE TEST DASHBOARD" : "PRIVATE DRAFT"} · REVISION {board.revision}
        </small>
        {open && !fixture && (
          <a
            href={board.url_path}
            onClick={(event) => {
              if (!event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
                event.preventDefault()
                open(board.dashboard_id)
              }
            }}
          >
            Open dashboard ↗
          </a>
        )}
      </div>
      <h2>India net revenue by product</h2>
      <p>Same five products in 2025 rank order. Amounts in INR.</p>
      <div className="board-tools">
        <div className="legend">
          {!prior && (
            <span>
              2025 <strong>{amount(ranked)}</strong>
            </span>
          )}
          <span>
            2024 <strong>{amount(fixed)}</strong>
          </span>
        </div>
        <div role="group" aria-label="Comparison period">
          <button aria-pressed={!prior} onClick={() => setPeriod("both")}>
            Both years
          </button>
          <button aria-pressed={prior} onClick={() => setPeriod("prior")}>
            2024 only
          </button>
        </div>
      </div>
      <svg
        viewBox="0 0 620 280"
        role="img"
        aria-label={horizontal ? "Horizontal revenue comparison" : "Revenue comparison"}
      >
        {Array.from({ length: 6 }, (_, i) => {
          const x = horizontal ? 54 + i * 108 : 54,
            y = horizontal ? 240 : 240 - i * 44
          return (
            <g key={i}>
              <line stroke="#dce5e0" x1={x} x2={horizontal ? x : 594} y1={y} y2={horizontal ? 20 : y} />
              <text
                x={horizontal ? x : 40}
                y={horizontal ? 262 : y + 5}
                textAnchor={horizontal ? "middle" : "end"}
              >
                {(cap * i) / 5}
              </text>
            </g>
          )
        })}
        {rows.map(([product, ...values], i) => (
          <g
            key={i}
            className="product-series"
            data-selected={selected === i}
            onClick={() => toggle(i)}
          >
            {/* Extend the hit area to the entire band, including zero and
                missing observations. The row buttons offer keyboard parity. */}
            <path
              d={
                horizontal
                  ? `M20 ${20 + step * i}h574v${step}H20Z`
                  : `M${54 + step * i} 20h${step}v250h-${step}Z`
              }
            />
            <text
              x={horizontal ? 40 : 54 + step * (i + 0.5)}
              y={horizontal ? 25 + step * (i + 0.5) : 262}
              textAnchor={horizontal ? "end" : "middle"}
            >
              {product}
            </text>
            {values.map((value, j) => {
              if (value === null || (prior && !j)) return null
              const length = (Number(value) / cap) * (horizontal ? 540 : 220)
              const start = step * (i + 0.5) + (prior ? -step * 0.135 : j ? 2 : -step * 0.27 - 2)
              return (
                <rect
                  key={j}
                  x={horizontal ? 54 : 54 + start}
                  y={horizontal ? 20 + start : 240 - length}
                  width={horizontal ? length : step * 0.27}
                  height={horizontal ? step * 0.27 : length}
                  rx={3}
                  fill={j ? "#d89549" : "#136158"}
                >
                  <title>
                    {product} · {j ? 2024 : 2025} · INR {value}
                  </title>
                </rect>
              )
            })}
          </g>
        ))}
      </svg>
      <div className="product-focus">
        <div aria-live="polite" aria-atomic="true">
          {focus ? (
            <>
              <strong>Product {focus[0]} · Rank {selected! + 1} of 5</strong>
              <span>
                {!prior && "2025 · " + focus[1] + "   /   "}
                2024 · {focus[2] ?? "Unavailable"}
              </span>
              {!prior && <b>{change(focus[1], focus[2])}</b>}
            </>
          ) : (
            <span>
              Select a bar or product below to inspect {prior ? "its 2024 value" : "the change from 2024"}.
            </span>
          )}
        </div>
        {focus && (
          <button type="button" onClick={() => select(undefined)}>
            Clear selection
          </button>
        )}
      </div>
      <table aria-label="Ordered product totals">
        <thead>
          <tr>
            <th>Product</th>
            {!prior && <th>2025 · INR</th>}
            <th>2024 · INR</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([product, a, b], i) => (
            <tr key={i} data-selected={selected === i}>
              <th scope="row">
                <button
                  type="button"
                  aria-label={"Inspect product " + product}
                  aria-pressed={selected === i}
                  onClick={() => toggle(i)}
                >
                  {product}
                </button>
              </th>
              {!prior && <td>{a ?? "Unavailable"}</td>}
              <td>{b ?? "Unavailable"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {revise &&
        !fixture &&
        (editing ? (
          <div className="edit-chart">
            <strong>Product chart</strong>
            <p>
              Change to {next} bars and keep the original private revision. The table and saved group
              stay the same.
            </p>
            <button disabled={busy} className="primary" onClick={revise}>
              Save {next} copy
            </button>
            <button disabled={busy} onClick={() => setEditing(false)}>
              Cancel edit
            </button>
          </div>
        ) : (
          <button className="primary" disabled={busy} onClick={() => setEditing(true)}>
            Edit product chart
          </button>
        ))}
      <button onClick={close}>{open ? "Close preview" : "Back to conversations"}</button>
    </section>
  )
}

// Install before starting any request. A tab that returns to the foreground
// before the last response arrives has still crossed an access boundary.
export function watchView(clear: () => void) {
  document.addEventListener("visibilitychange", clear)
  window.addEventListener("pagehide", clear)
  window.addEventListener("popstate", clear)
  return () => {
    document.removeEventListener("visibilitychange", clear)
    window.removeEventListener("pagehide", clear)
    window.removeEventListener("popstate", clear)
  }
}

// Erase on hide, on expiry or after a failed fresh grant check. The server
// performs the same checks on every authorized operation, including edits.
export function useViewerChecks(
  api: KestrelClient,
  preview: Preview | undefined,
  clear: (err?: unknown) => void,
) {
  const onClear = useRef(clear)
  const [checking, checkView] = useState<Preview>()
  onClear.current = clear
  useEffect(() => {
    if (!preview || preview.fixture) return
    const controller = new AbortController()
    const { signal } = controller
    const { board } = preview
    const expires = Math.min(
      Date.parse(preview.fixed.expires_at),
      Date.parse(preview.ranked.expires_at),
    )
    let timer: ReturnType<typeof setTimeout>
    const reset = (error?: unknown) => {
      if (signal.aborted) return
      controller.abort()
      clearTimeout(timer)
      onClear.current(error)
    }
    const check = async () => {
      if (signal.aborted) return
      if (document.hidden || Date.now() >= expires) return reset()
      try {
        checkView(preview)
        const checkSignal = AbortSignal.any([signal, AbortSignal.timeout(10000)])
        const current = await api.getDashboard({ dashboard_id: board.dashboard_id }, checkSignal)
        checkSignal.throwIfAborted()
        if (signal.aborted) return
        if (document.hidden || Date.now() >= expires) return reset()
        if (!sameBoard(current, board)) return reset(new ProtocolError("changed_revision"))
        checkView(undefined)
        schedule()
      } catch (e) {
        reset(e)
      }
    }
    const schedule = () => {
      timer = setTimeout(check, Math.min(15000, Math.max(0, expires - Date.now())))
    }
    const hide = () => reset()
    schedule()
    const unwatch = watchView(hide)
    return () => {
      controller.abort()
      checkView(undefined)
      clearTimeout(timer)
      unwatch()
    }
  }, [api, preview])
  return !!preview && checking === preview
}

export function Viewer({
  id,
  api,
  back,
  logout,
}: {
  id: string
  api: KestrelClient
  back: () => void
  logout: () => void
}) {
  const [preview, set] = useState<Preview>()
  const [round, refresh] = useState(0)
  const [notice, show] = useState("")
  function clear(err?: unknown) {
    set(undefined)
    if (err instanceof ApiError && [401, 403, 404].includes(err.status)) return logout()
    show(
      err instanceof ApiError && err.problem.code === "revision_conflict"
        ? "A native chart changed. Your original revision is preserved. Ask the BI owner to review the difference."
        : "This private view needs a fresh access check.",
    )
  }
  const checking = useViewerChecks(api, preview, clear)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    const hide = () => {
      controller.abort()
      clear()
    }
    show("")
    set(undefined)
    const unwatch = watchView(hide)
    if (document.hidden) clear()
    else
      void loadPreview(api, id, signal)
        .then((data) => {
          if (!signal.aborted && !document.hidden) set(data)
        })
        .catch((err) => {
          if (!signal.aborted) clear(err)
        })
    return () => {
      controller.abort()
      unwatch()
    }
  }, [api, id, round])
  return (
    <section className="direct-view" aria-label="Dashboard viewer">
      {preview ? (
        <Comparison preview={preview} close={back} checking={checking} />
      ) : (
        <>
          <p role="status">{notice || "Checking private dashboard access…"}</p>
          {notice && <button onClick={() => refresh((n) => n + 1)}>Reload dashboard</button>}
          <button onClick={back}>Back to conversations</button>
        </>
      )}
    </section>
  )
}
