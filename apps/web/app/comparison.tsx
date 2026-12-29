import { Dashboard, KestrelClient, ResultPage, Turn } from "../lib/api/generated/client"
import { ProtocolError } from "../lib/api/transport"

export type Preview = { board: Dashboard; ranked: ResultPage; fixed: ResultPage }

// Only the explicitly enabled local K18 fixture supplies this preview.
// Never follow a BI URL supplied by a model or use a cached result from another branch.
export async function loadPreview(api: KestrelClient, t: Turn, signal: AbortSignal): Promise<Preview> {
  const id = t.dashboard_id, cohort = t.analysis?.cohort?.result_id
  if (!id || !cohort || !t.result_id || t.status !== "succeeded") throw new ProtocolError("missing_series")
  const check = async () => {
    const board = await api.getDashboard({dashboard_id: id}, signal)
    if (board.dashboard_id !== id || board.revision !== t.dashboard_revision ||
        ![1,2].includes(board.revision) || board.title !== "Synthetic product comparison" ||
        board.url_path !== "/bi/dashboard/" + id + "/")
      throw new ProtocolError("unknown_preview")
    return board
  }
  const board = await check()
  const ranked = await api.getResult({result_id: cohort,limit: 100},signal)
  const fixed = await api.getResult({result_id: t.result_id,limit: 100},signal)
  const invalid = (p: ResultPage, year: number) =>
    p.next_cursor || p.analysis.period.start !== year+"-01-01" ||
    p.analysis.period.end_exclusive !== (year+1)+"-01-01" || p.analysis.metric !== "net_revenue" ||
    p.analysis.metric_revision !== 5 || p.analysis.currency !== "INR" || p.columns.length !== 2 ||
    p.columns[0].name !== "product_id" || p.columns[1].name !== "net_revenue" ||
    p.rows.length < 1 || p.rows.length > 5 || p.rows.some(row => row.length !== 2 ||
      !row[0] || (row[1] !== null && !/^\d{1,12}\.\d{2}$/.test(row[1])))
  if (ranked.result_id !== cohort || fixed.result_id !== t.result_id || ranked.as_of !== fixed.as_of ||
      ranked.analysis.population !== "rank" || ranked.analysis.top_n !== 5 ||
      fixed.analysis.population !== "fixed" || fixed.analysis.cohort?.result_id !== cohort ||
      invalid(ranked,2025) || invalid(fixed,2024) || ranked.rows.length !== fixed.rows.length ||
      JSON.stringify(ranked.analysis.filters) !== JSON.stringify(fixed.analysis.filters) ||
      new Set(ranked.rows.map(row => row[0])).size !== ranked.rows.length ||
      ranked.rows.some((row,i) => row[0] !== fixed.rows[i][0]))
    throw new ProtocolError("unmatched_series")
  if ((await check()).updated_at !== board.updated_at) throw new ProtocolError("stale_preview")
  signal.throwIfAborted()
  return { board, ranked, fixed }
}

export function Comparison({ preview, close }: { preview: Preview; close: () => void }) {
  const { board, ranked, fixed } = preview
  const horizontal = board.revision === 2
  const rows = ranked.rows.map(([product, current], i) => [product, current, fixed.rows[i][1]])
  const high = Math.max(1, ...rows.flatMap(r => r.slice(1).map(Number)))
  const cap = Math.ceil(high / 20) * 20
  const step = (horizontal ? 220 : 540) / rows.length
  return (
    <section className="results comparison" aria-label="Private comparison">
      <small>PRIVATE TEST DASHBOARD · REVISION {board.revision}</small>
      <h2>India net revenue by product</h2>
      <p>Same products in 2025 rank order. Amounts in INR.</p>
      <div className="legend"><span>2025</span><span>2024</span></div>
      <svg viewBox="0 0 620 280" role="img" aria-label={horizontal ? "Horizontal revenue comparison" : "Revenue comparison"}>
        {Array.from({length: 6}, (_, i) => {
          const x = horizontal ? 54 + i * 108 : 54, y = horizontal ? 240 : 240 - i * 44
          return <g key={i}>
            <line stroke="#dce5e0" x1={x} x2={horizontal ? x : 594} y1={y} y2={horizontal ? 20 : y} />
            <text x={horizontal ? x : 40} y={horizontal ? 262 : y + 5} textAnchor={horizontal ? "middle" : "end"}>{cap*i/5}</text>
          </g>
        })}
        {rows.map(([product,...values],i) =>
          <g key={i}>
            <text x={horizontal ? 40 : 54+step*(i+.5)} y={horizontal ? 25+step*(i+.5) : 262}
              textAnchor={horizontal ? "end" : "middle"}>{product}</text>
            {values.map((value, j) => {
              if (value === null) return null
              const length = Number(value) / cap * (horizontal ? 540 : 220)
              const start = step*(i+.5)+(j ? 2 : -step*.27-2)
              return <rect key={j} x={horizontal ? 54 : 54+start} y={horizontal ? 20+start : 240-length}
                width={horizontal ? length : step*.27} height={horizontal ? step*.27 : length}
                rx={3} fill={j ? "#d89549" : "#136158"}><title>{product} · {j ? 2024 : 2025} · INR {value}</title></rect>
            })}
          </g>)}
      </svg>
      <table aria-label="Ordered product totals">
        <thead><tr><th>Product</th><th>2025 · INR</th><th>2024 · INR</th></tr></thead>
        <tbody>{rows.map(([product,a,b],i) =>
          <tr key={i}><th scope="row">{product}</th><td>{a ?? "Unavailable"}</td><td>{b ?? "Unavailable"}</td></tr>)}</tbody>
      </table>
      <button onClick={close}>Close preview</button>
    </section>
  )
}
