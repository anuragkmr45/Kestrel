import { KestrelClient, Turn, TurnEvent, TurnStatus } from "./api/generated/client"
import { ApiError, ProtocolError, validate } from "./api/transport"

export const finished = (status: TurnStatus) =>
  ["succeeded", "failed", "denied", "expired", "cancelled"].includes(status)

export async function* frames(response: Response): AsyncGenerator<TurnEvent> {
  const reader = response.body?.getReader()
  if (!reader) throw new ProtocolError("empty_stream")
  const decoder = new TextDecoder("utf-8", { fatal: true })
  let line = "",
    size = 0,
    cr = false,
    data: string[] = [],
    id = "",
    name = ""
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) return // Discard any incomplete frame on disconnect.
      for (const char of decoder.decode(value, { stream: true })) {
        const skip = cr && char === "\n"
        cr = char === "\r"
        if (skip) continue
        if (++size > 16384) throw new ProtocolError("frame_too_large")
        if (!cr && char !== "\n") {
          line += char
          continue
        }
        if (!line) {
          if (data.length) {
            const item: TurnEvent = JSON.parse(data.join("\n"))
            validate("TurnEvent", item)
            if (name !== "turn" || id !== String(item.event_id) || !Number.isSafeInteger(item.event_id))
              throw new ProtocolError("bad_sequence")
            yield item
          }
          data = []
          name = id = ""
          size = 0
        } else {
          const index = line.indexOf(":")
          const field = index < 0 ? line : line.slice(0, index)
          const val = index < 0 ? "" : line.slice(index + 1).replace(/^ /, "")
          if (field === "data") data.push(val)
          if (field === "id") id = val
          if (field === "event") name = val
          line = ""
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export function scoped(turn: Turn, thread: string, branch: string, id: string) {
  if (
    turn.thread_id !== thread ||
    turn.branch_id !== branch ||
    turn.turn_id !== id ||
    !Number.isSafeInteger(turn.last_event_id)
  )
    throw new ProtocolError("scope_mismatch")
  return turn
}

// A freshly authorized snapshot supersedes any old browser cursor, even after reload.
export async function follow(
  api: KestrelClient,
  initial: Turn,
  signal: AbortSignal,
  apply: (turn: Turn) => void,
) {
  const { thread_id, branch_id, turn_id } = initial
  const key = ["kestrel", thread_id, branch_id, turn_id].join(".")
  let turn = initial
  function commit(next: Turn) {
    signal.throwIfAborted()
    scoped(next, thread_id, branch_id, turn_id)
    if (next.last_event_id < turn.last_event_id) throw new ProtocolError("stale_snapshot")
    apply(next)
    turn = next
    try {
      if (finished(next.status)) sessionStorage.removeItem(key)
      else sessionStorage.setItem(key, String(next.last_event_id))
    } catch {
      /* Storage disabled. The current in-memory snapshot remains authoritative. */
    }
  }
  async function refresh(minimum = turn.last_event_id, terminal = false) {
    const snapshot = await api.getTurn({ turn_id }, signal)
    if (snapshot.last_event_id < minimum || (terminal && !finished(snapshot.status)))
      throw new ProtocolError("missing_snapshot")
    commit(snapshot)
  }
  // Stored positions never authorize replay past the freshly verified snapshot.
  let stored: string | null = null
  try {
    stored = sessionStorage.getItem(key)
  } catch {
    /* In-memory only. */
  }
  if (stored && Number(stored) > initial.last_event_id) {
    await refresh(Number(stored))
  } else commit(initial)
  for (let attempt = 0; attempt < 5; attempt++) {
    if (finished(turn.status)) return
    if (turn.cancel_requested_at) {
      await new Promise((resolve) => setTimeout(resolve, 500 * 2 ** attempt))
      signal.throwIfAborted()
      await refresh()
      continue
    }
    if (turn.status === "needs_input") return
    try {
      const response = await api.getTurnEvents({ turn_id, last_event_id: turn.last_event_id }, signal)
      if (response.status === 204) {
        await refresh(turn.last_event_id, true)
        return
      }
      for await (const event of frames(response)) {
        if (event.turn_id !== turn_id) throw new ProtocolError("wrong_turn")
        if (event.event_id <= turn.last_event_id) continue
        if (event.event_id !== turn.last_event_id + 1) break
        if (finished(event.status) || event.status === "needs_input") {
          await refresh(event.event_id, finished(event.status))
          if (finished(turn.status) || String(turn.status) === "needs_input") return
          break
        }
        commit({ ...turn, status: event.status, stage: event.stage, last_event_id: event.event_id })
      }
    } catch (err) {
      signal.throwIfAborted()
      if (err instanceof ApiError && err.status === 410 && err.problem.code === "event_window_expired") {
        await refresh()
      } else if (!(err instanceof TypeError)) throw err
    }
    await new Promise((resolve) => setTimeout(resolve, 200 * 2 ** attempt))
  }
  await refresh()
  if (!finished(turn.status) && turn.status !== "needs_input") throw new ProtocolError("resume_required")
}
