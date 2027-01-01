import { Branch, KestrelClient, Turn, TurnPage } from "./api/generated/client"
import { ApiError, ProtocolError } from "./api/transport"
import { finished, scoped } from "./replay"

// Keep at most one bounded page. An appended turn can evict the cursor's
// last emitted row, so a continuation then requires a fresh server window.
export const pageSize = 25
export type TurnWindow = {
  items: Turn[]
  legacy: boolean
  historical: boolean
  cursor?: string
  shifted?: boolean
}

export function applyTurn(current: TurnWindow, turn: Turn): TurnWindow {
  const index = current.items.findIndex((old) => old.turn_id === turn.turn_id)
  if (index >= 0) {
    const items = current.items.slice()
    items[index] = turn
    return { ...current, items }
  }
  const items = [...current.items, turn]
  if (items.length <= pageSize) return { ...current, items }
  return { ...current, items: items.slice(-pageSize), shifted: true, cursor: undefined }
}

export async function readWindow(
  api: KestrelClient,
  b: Branch,
  signal: AbortSignal,
  previous?: TurnWindow,
): Promise<TurnWindow> {
  const { thread_id, branch_id } = b
  const target = { thread_id, branch_id }
  if (previous && !previous.cursor) throw new ProtocolError("missing_cursor")
  let legacy = previous?.legacy ?? false
  let page: TurnPage
  try {
    page = await api.listTurns(
      {
        ...target,
        ...(legacy ? {} : { order: "newest" as const }),
        ...(previous ? { cursor: previous.cursor } : {}),
      },
      signal,
    )
  } catch (error) {
    signal.throwIfAborted()
    // The previous release rejects this one optional query parameter.
    // Do not try a different read on scope, network or continuation errors.
    if (
      previous ||
      !(error instanceof ApiError) ||
      error.status !== 400 ||
      error.problem.code !== "unknown_parameter"
    )
      throw error
    legacy = true
    page = await api.listTurns(target, signal)
  }
  signal.throwIfAborted()
  const items = page.items.map((t) => scoped(t, thread_id, branch_id, t.turn_id))
  const ids = new Set(items.map((item) => item.turn_id))
  if (
    items.length > pageSize ||
    ids.size !== items.length ||
    (page.next_cursor && (!items.length || page.next_cursor === previous?.cursor)) ||
    previous?.items.some((t) => ids.has(t.turn_id))
  )
    throw new ProtocolError("invalid_turn_page")
  if (!legacy) items.reverse()
  const historical = legacy ? !!page.next_cursor : !!previous
  // Refuse to display an unfinished turn as another branch's active question.
  if (
    items.some((t) => !finished(t.status) && (historical || t.turn_id !== b.active_turn_id)) ||
    items.some(
      (t) =>
        t.turn_id !== b.active_turn_id &&
        ((t.committed_version ?? 0) > b.version || t.expected_version > b.version),
    )
  )
    throw new ProtocolError("stale_branch")
  return { items, legacy, historical, cursor: page.next_cursor }
}
