"use client"

import { useEffect, useRef, useState } from "react"
import {
  AnalysisView,
  Branch,
  KestrelClient,
  ResultPage,
  Thread,
  Turn,
} from "../lib/api/generated/client"
import { ApiError, ProtocolError, LostReceipt, admissionMs } from "../lib/api/transport"
import { finished, follow, scoped } from "../lib/replay"
import { applyTurn, readWindow, TurnWindow } from "../lib/turn-window"
import { checkRows, Rows } from "./rows"
import {
  Comparison,
  loadPreview,
  pathPattern,
  Preview,
  useViewerChecks,
  Viewer,
  watchView,
} from "./comparison"
import "./workspace.css"

const key = () => ({ idempotency_key: crypto.randomUUID() })
type Run = (work: (signal: AbortSignal) => Promise<void>) => void

type Admission = (signal: AbortSignal, id: ReturnType<typeof key>) => Promise<void>
type Pending = {
  action: Admission
  id: ReturnType<typeof key>
  start: number
  wall: number
  wait: number
}
// Reserve an entire second attempt within the loopback proxy window.
const retryMs = 45000 - admissionMs
function replayDelay(error: unknown) {
  if (error instanceof LostReceipt) return 0
  if (
    !(error instanceof ApiError) ||
    !error.command ||
    !error.retryAfter ||
    !/^[1-9][0-9]?$/.test(error.retryAfter)
  )
    return
  if (
    (error.status === 429 && error.problem.code === "admission_limited") ||
    (error.status === 503 && error.problem.code === "dependency_offline")
  )
    return Number(error.retryAfter) * 1000
}
function eligible(request: Pending) {
  const elapsed = performance.now() - request.start
  const wall = Date.now() - request.wall
  return performance.now() >= request.wait && wall >= 0 && Math.max(elapsed, wall) < retryMs
}

function Provenance({ analysis: a, page }: { analysis: AnalysisView; page?: ResultPage }) {
  const period = (p: AnalysisView["period"]) => p.start + " to before " + p.end_exclusive
  const filters = a.filters.map((f) =>
    [f.field, f.operator === "eq" ? "=" : f.operator, f.values.join(", ")].join(" "),
  )
  const group =
    a.cohort || a.population === "fixed"
      ? "Fixed membership"
      : a.population === "rank"
        ? a.top_n
          ? "Ranked top " + a.top_n
          : "Ranked"
        : a.population === "all_permitted"
          ? "All permitted records"
          : "Unspecified"
  const fields = [
    ["Measure", [a.metric, "revision " + a.metric_revision, a.currency].filter(Boolean).join(" · ")],
    ["Scope", ["Authorized rows", ...filters].join(" · ")],
    ["Cohort", group],
    ["Group by", a.dimensions.join(", ") || "Total"],
    ["Period", period(a.period)],
    ["Comparison", a.comparison_period && period(a.comparison_period)],
    ["Calendar", [a.calendar, a.reporting_timezone].filter(Boolean).join(" · ")],
    ["Snapshot", page?.as_of],
    ["Expires", page?.expires_at],
  ]
  return (
    <dl className="provenance">
      {fields.map(
        ([label, value]) =>
          value && (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ),
      )}
    </dl>
  )
}

export default function Home() {
  const [api, connect] = useState<KestrelClient>()
  const [dashboard, view] = useState<string>()
  const [ready, setReady] = useState(false)
  const session = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const resolve = () => view(pathPattern.exec(window.location.pathname)?.[1])
    resolve()
    setReady(true)
    window.addEventListener("popstate", resolve)
    return () => window.removeEventListener("popstate", resolve)
  }, [])
  function open(id?: string) {
    const path = id ? "/bi/dashboard/" + id + "/" : "/"
    if (id && !pathPattern.test(path)) return
    window.history.pushState(null, "", path)
    view(id)
    window.scrollTo(0, 0)
  }
  function logout() {
    connect(undefined)
    try {
      for (const k of Object.keys(sessionStorage))
        if (k.startsWith("kestrel.")) sessionStorage.removeItem(k)
    } catch {
      /* Storage may be disabled. */
    }
  }
  return (
    <main>
      <header>
        <strong>◩ &nbsp; Kestrel</strong>
        <span>Synthetic sales · Deterministic analysis</span>
        {api && <button onClick={logout}>Sign out</button>}
      </header>
      {api ? (
        dashboard ? (
          <Viewer key={dashboard} id={dashboard} api={api} back={() => open()} logout={logout} />
        ) : (
          <Workspace api={api} logout={logout} openDashboard={open} />
        )
      ) : (
        <form
          className="entry"
          method="post"
          aria-busy={!ready}
          onSubmit={(e) => {
            e.preventDefault()
            const field = session.current
            if (!ready || !field) return
            const token = field.value.trim()
            field.value = ""
            if (token) connect(new KestrelClient(() => token))
          }}
        >
          <small>DEVELOPMENT WORKSPACE</small>
          <h1>{dashboard ? "Open a private dashboard" : "Explore synthetic sales"}</h1>
          <p>
            Use a temporary test session for this tab. Model behavior is simulated. Calculations run on
            synthetic sales in PostgreSQL.
          </p>
          <details>
            <summary>Get a local Docker session</summary>
            <p>
              Run this command in your private development terminal. Paste the result below and keep it
              out of logs and shared files.
            </p>
            <code>docker compose --profile core exec -T api python -B -m apps.session analyst</code>
          </details>
          <label>
            Test session token
            {/* Never include a session in a native form submission, including before hydration. */}
            <input ref={session} disabled={!ready} type="password" required autoComplete="off" />
          </label>
          <button className="primary" disabled={!ready}>
            Open workspace
          </button>
          <noscript>Enable JavaScript to open a private workspace.</noscript>
        </form>
      )}
    </main>
  )
}

function Workspace({
  api,
  logout,
  openDashboard,
}: {
  api: KestrelClient
  logout: () => void
  openDashboard: (id: string) => void
}) {
  const [threads, setThreads] = useState<Thread[]>([])
  const [title, setTitle] = useState("")
  const creation = useRef<{ title: string; idempotency_key: string } | undefined>(undefined)
  const [next, setNext] = useState<string>()
  const [thread, select] = useState<Thread>()
  const [error, warn] = useState("")
  const [busy, setBusy] = useState(false)
  const life = useRef(new AbortController())
  const run: Run = async (work) => {
    const signal = life.current.signal
    if (signal.aborted || busy) return
    setBusy(true)
    warn("")
    try {
      await work(signal)
    } catch (err) {
      if (signal.aborted) return
      if (err instanceof ApiError && [401, 403, 404].includes(err.status)) return logout()
      warn("Could not confirm the request. Refresh before trying again.")
    } finally {
      if (!signal.aborted) setBusy(false)
    }
  }
  function list(cursor?: string) {
    run(async (signal) => {
      const page = await api.listThreads(cursor ? { cursor } : {}, signal)
      if (!signal.aborted) {
        setThreads(page.items)
        setNext(page.next_cursor)
      }
    })
  }
  useEffect(() => {
    const controller = (life.current = new AbortController())
    list()
    return () => controller.abort()
  }, [])
  return (
    <div className="shell">
      <aside>
        <small>THREADS</small>
        <form
          className="new-thread"
          onSubmit={(event) => {
            event.preventDefault()
            run(async (signal) => {
              // Stop accepting questions in the previous thread while creation is pending.
              select(undefined)
              const name = title.trim() || "Sales analysis"
              if (creation.current?.title !== name) creation.current = { title: name, ...key() }
              const t = await api.createThread(
                {
                  idempotency_key: creation.current.idempotency_key,
                  body: { title: name },
                },
                signal,
              )
              signal.throwIfAborted()
              creation.current = undefined
              setTitle("")
              // Creation is final even if refreshing the bounded first page is interrupted.
              setThreads([t])
              setNext(undefined)
              try {
                const first = await api.listThreads({}, signal)
                signal.throwIfAborted()
                setThreads(first.items)
                setNext(first.next_cursor)
              } catch (err) {
                if (signal.aborted || (err instanceof ApiError && [401, 403, 404].includes(err.status)))
                  throw err
                warn("Thread created. Refresh threads to see your other conversations.")
              }
              // Mounting the conversation starts its own authorized branch read.
              // Keep this switch to one active request per signed-in user.
              signal.throwIfAborted()
              select(t)
            })
          }}
        >
          <label>
            Thread name
            <input
              type="text"
              autoComplete="off"
              placeholder="Sales analysis"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={200}
              disabled={busy}
            />
          </label>
          <button className="primary" disabled={busy}>
            ＋ New thread
          </button>
        </form>
        {threads.map((t) => (
          <button
            key={t.thread_id}
            aria-pressed={thread?.thread_id === t.thread_id}
            disabled={busy}
            onClick={() =>
              run(async (signal) => {
                select(undefined)
                const current = await api.getThread({ thread_id: t.thread_id }, signal)
                signal.throwIfAborted()
                if (current.thread_id !== t.thread_id || current.root_branch_id !== t.root_branch_id)
                  throw new ProtocolError("wrong_thread")
                select(current)
              })
            }
          >
            {t.title}
          </button>
        ))}
        {next && (
          <button disabled={busy} onClick={() => list(next)}>
            Next threads
          </button>
        )}
        <button disabled={busy} onClick={() => list()}>
          Refresh threads
        </button>
      </aside>
      <section aria-busy={busy}>
        {error && <p role="alert">{error}</p>}
        {thread ? (
          <Conversation key={thread.thread_id} {...{ thread, api, logout, openDashboard }} />
        ) : busy ? (
          <p role="status">Opening workspace…</p>
        ) : (
          <h1>Choose a thread or start a new analysis</h1>
        )}
      </section>
    </div>
  )
}

const emptyWindow: TurnWindow = { items: [], historical: false, legacy: false }

function Conversation({
  thread,
  api,
  logout,
  openDashboard,
}: {
  thread: Thread
  api: KestrelClient
  logout: () => void
  openDashboard: (id: string) => void
}) {
  const { thread_id } = thread
  const [branches, setBranches] = useState<Branch[]>([])
  const [branch, select] = useState<Branch>()
  const [timeline, changePage] = useState<TurnWindow>(emptyWindow)
  const { items: turns, historical, cursor, legacy, shifted } = timeline
  const messageNav = useRef<HTMLDivElement>(null)
  const [result, setResult] = useState<ResultPage>()
  const [readingRows, readRows] = useState(false)
  const [preview, showPreview] = useState<Preview>()
  const [conflict, setConflict] = useState<Turn>()
  const [checking, setChecking] = useState<string>()
  const [covered, cover] = useState(false)
  const [restored, restore] = useState<Turn>()
  const [draft, edit] = useState("")
  const [failure, warn] = useState("")
  // Reading another result can clear a transient error, but it cannot
  // settle an earlier write. Keep the fence until a new branch read.
  const [unconfirmed, hold] = useState("")
  const error = failure || unconfirmed
  const [notice, notify] = useState("")
  const [busy, lock] = useState(false)
  const [watch, monitor] = useState<Turn>()
  const [retry, setRetry] = useState<Pending>()
  const [waiting, wait] = useState(false)
  useEffect(() => {
    if (!retry) return
    const wake = window.setTimeout(
      () => wait(false),
      Math.max(0, Math.ceil(retry.wait - performance.now())),
    )
    const expiry = window.setTimeout(
      () => {
        setRetry(undefined)
        if (!pending.current) hold("Request check expired. Refresh this branch to see what was saved.")
      },
      Math.max(0, Math.ceil(retry.start + retryMs - performance.now())),
    )
    return () => {
      window.clearTimeout(wake)
      window.clearTimeout(expiry)
    }
  }, [retry])
  const scope = useRef(new AbortController())
  const stream = useRef(new AbortController())
  const pending = useRef(false)
  function expireResult() {
    // A dependent comparison may also reference the expired result. Reopen through the server.
    scope.current.abort()
    scope.current = new AbortController()
    pending.current = false
    lock(false)
    stream.current.abort()
    monitor(undefined)
    readRows(false)
    setResult(undefined)
    showPreview(undefined)
    setConflict(undefined)
    setChecking(undefined)
    restore(undefined)
    changePage(emptyWindow)
    select(undefined)
    edit("")
    setRetry(undefined)
    notify("This result expired. Reopen the branch to check available messages.")
  }
  useEffect(() => {
    if (!result && !preview) return
    let timer: ReturnType<typeof setTimeout>
    const check = () => {
      clearTimeout(timer)
      const left =
        (preview
          ? Math.min(Date.parse(preview.ranked.expires_at), Date.parse(preview.fixed.expires_at))
          : Date.parse(result!.expires_at)) - Date.now()
      if (!(left > 0)) return expireResult()
      timer = setTimeout(check, Math.min(left, 2147483647))
    }
    check()
    document.addEventListener("visibilitychange", check)
    return () => {
      clearTimeout(timer)
      document.removeEventListener("visibilitychange", check)
    }
  }, [result, preview])
  const fail = (err: unknown) => {
    if (err instanceof ApiError && [401, 403, 404].includes(err.status)) return logout()
    setResult(undefined)
    showPreview(undefined)
    setChecking(undefined)
    if (err instanceof ApiError && err.problem.code === "invalid_cursor") {
      warn("This history page expired. Refresh the branch to see current messages.")
      return
    }
    if (err instanceof ProtocolError && err.message === "stale_branch") {
      warn("This branch changed while you were reading. Refresh the branch to continue.")
      return
    }
    if (err instanceof ApiError && err.problem.code === "revision_conflict") {
      if (err.status === 503) {
        warn(
          "A private chart changed outside this conversation. Both copies are preserved. Ask the BI owner to review them.",
        )
      } else {
        setConflict(preview?.source)
        warn(
          "The dashboard changed. Your edit was not applied. Reload the current revision before editing.",
        )
      }
      return
    }
    if (err instanceof ApiError && err.status === 409) {
      setConflict(preview?.source)
      warn("The branch or dashboard changed. Refresh it to see the latest saved version.")
      return
    }
    if (err instanceof ApiError && err.status === 410 && err.problem.code === "result_expired")
      return expireResult()
    if (
      err instanceof ProtocolError &&
      (err.message === "unexpected_result" || err.message === "changed_result_page")
    ) {
      warn("The result did not match the saved analysis. Refresh this branch before reopening it.")
      return
    }
    warn("Request interrupted. Refresh the branch to confirm its state.")
  }
  const revalidating = useViewerChecks(api, preview, (err) => {
    showPreview(undefined)
    if (err instanceof ApiError) fail(err)
    else if (err instanceof ProtocolError) {
      setConflict(preview?.source)
      warn("A newer dashboard revision is available. Reload to review the change.")
    } else cover(true)
  })
  const run: Run = async (work) => {
    const signal = scope.current.signal
    if (signal.aborted || pending.current) return
    pending.current = true
    lock(true)
    notify("")
    warn("")
    try {
      await work(signal)
    } catch (err) {
      if (!signal.aborted) fail(err)
    } finally {
      if (!signal.aborted) {
        pending.current = false
        lock(false)
      }
    }
  }
  function submit(action: Admission, previous?: Pending) {
    if (!branch || historical || unconfirmed || pending.current || busy) return
    const now = performance.now()
    const clock = Date.now()
    const request = previous ?? { action, id: key(), start: now, wall: clock, wait: 0 }
    if (previous && (previous !== retry || !eligible(request))) {
      setRetry(undefined)
      hold("Request check expired. Refresh this branch to see what was saved.")
      return
    }
    run(async (signal) => {
      try {
        await action(signal, request.id)
        signal.throwIfAborted()
        setRetry(undefined)
        // A prior receipt can refer to an earlier branch version. Refresh
        // after a replay before allowing any more writes on this branch.
        if (previous) open(branch.branch_id)
      } catch (err) {
        if (signal.aborted) return
        setRetry(undefined)
        const delay = replayDelay(err)
        if (delay === undefined) {
          // A broken receipt or unsuccessful read after admission cannot
          // safely be replayed as a new command.
          hold("Refresh this branch to confirm its current state before sending another request.")
          throw err
        }
        if (
          previous ||
          Math.max(performance.now() - request.start, Date.now() - request.wall) + delay >= retryMs
        ) {
          hold("Could not confirm the request. Refresh this branch to see what was saved.")
          return
        }
        setResult(undefined)
        showPreview(undefined)
        setConflict(undefined)
        wait(delay > 0)
        setRetry({ ...request, wait: performance.now() + delay })
      }
    })
  }
  function apply(t: Turn) {
    changePage((previous) => applyTurn(previous, t))
    if (finished(t.status)) {
      monitor(undefined)
      select((b) => b && { ...b, active_turn_id: undefined, version: t.committed_version ?? b.version })
    }
  }
  function track(t: Turn) {
    stream.current.abort()
    const { signal } = (stream.current = new AbortController())
    apply(t)
    if (!finished(t.status)) {
      monitor(t)
      void follow(api, t, signal, apply).catch((err) => {
        if (!signal.aborted) fail(err)
      })
    }
  }
  async function readBranches(signal: AbortSignal, fresh?: Branch) {
    const all: Branch[] = fresh ? [fresh] : []
    let cursor: string | undefined
    let pages = 0
    do {
      const page = await api.listBranches({ thread_id, ...(cursor ? { cursor } : {}) }, signal)
      signal.throwIfAborted()
      for (const b of page.items) {
        if (b.thread_id !== thread_id) throw new ProtocolError("wrong_thread")
        if (!all.some((x) => x.branch_id === b.branch_id)) all.push(b)
      }
      cursor = page.next_cursor
      if (++pages > 40 || all.length > 1000) throw new ProtocolError("too_many_branches")
    } while (cursor)

    return all
  }
  async function load(b: Branch, signal: AbortSignal, previous?: TurnWindow) {
    const page = await readWindow(api, b, signal, previous)
    signal.throwIfAborted()
    if (page.legacy && !page.historical) {
      // Only the final page of a forward-only reader can become writable.
      // Recheck the head after paging, even when every displayed turn is terminal.
      const all = await readBranches(signal)
      signal.throwIfAborted()
      const latest = all.find((item) => item.branch_id === b.branch_id)
      if (!latest || latest.version !== b.version || latest.active_turn_id !== b.active_turn_id)
        throw new ProtocolError("stale_branch")
      setBranches(all)
    }
    if (!page.historical && b.active_turn_id) {
      const t = await api.getTurn({ turn_id: b.active_turn_id }, signal)
      signal.throwIfAborted()
      const snapshot = scoped(t, thread_id, b.branch_id, b.active_turn_id)
      const prior = page.items.find((item) => item.turn_id === snapshot.turn_id)
      if (
        prior &&
        (prior.last_event_id > snapshot.last_event_id ||
          (finished(prior.status) && !finished(snapshot.status)))
      )
        throw new ProtocolError("stale_branch")
      changePage(page)
      track(snapshot)
    } else changePage(page)
    return page
  }
  function continueHistory() {
    if (!branch || !cursor || busy || watch || error || draft) return
    run(async (signal) => {
      // Do not retain private rows, previews or a previous page across a read.
      setResult(undefined)
      showPreview(undefined)
      setConflict(undefined)
      restore(undefined)
      changePage({ ...emptyWindow, historical: true })
      await load(branch, signal, timeline)
      signal.throwIfAborted()
      messageNav.current?.focus()
    })
  }
  function open(id: string, fresh?: Branch, reload?: Turn) {
    hold("")
    cover(false)
    setRetry(undefined)
    scope.current.abort()
    stream.current.abort()
    scope.current = new AbortController()
    pending.current = false
    changePage(emptyWindow)
    readRows(false)
    setResult(undefined)
    showPreview(undefined)
    setConflict(undefined)
    setChecking(undefined)
    restore(undefined)
    monitor(undefined)
    edit("")
    select(undefined)
    run(async (signal) => {
      const all = await readBranches(signal, fresh)
      setBranches(all)
      const b = all.find((x) => x.branch_id === id)
      if (!b) throw new ProtocolError("missing_branch")
      if (b.version === 0 && b.from_turn_id) {
        const prior = await api.getTurn({ turn_id: b.from_turn_id }, signal)
        signal.throwIfAborted()
        if (
          prior.thread_id !== thread_id ||
          prior.turn_id !== b.from_turn_id ||
          prior.status !== "succeeded"
        )
          throw new ProtocolError("invalid_parent")
        restore(prior)
      }
      select(b)
      const page = await load(b, signal)
      signal.throwIfAborted()
      if (reload && !b.active_turn_id && !page.historical) await inspect(reload, signal)
    })
  }
  useEffect(() => {
    open(thread.root_branch_id)
    // Also cover previously returned answers when leaving a private preview.
    // An in-flight mutation keeps its original admission and recovery scope.
    const conceal = () => {
      if (document.hidden) cover(true)
    }
    const leave = () => cover(true)
    document.addEventListener("visibilitychange", conceal)
    window.addEventListener("pagehide", leave)
    return () => {
      document.removeEventListener("visibilitychange", conceal)
      window.removeEventListener("pagehide", leave)
      scope.current.abort()
      stream.current.abort()
    }
  }, [])
  function results(expected: Turn | ResultPage) {
    run(async (signal) => {
      const { result_id } = expected
      if (!result_id) throw new ProtocolError("missing_result")
      const cursor = "rows" in expected ? expected.next_cursor : undefined
      showPreview(undefined)
      setResult(undefined)
      readRows(true)
      const pendingRead = AbortSignal.any([signal, AbortSignal.timeout(30000)])
      try {
        const page = await api.getResult({ result_id, ...(cursor ? { cursor } : {}) }, pendingRead)
        pendingRead.throwIfAborted()
        checkRows(expected, page)
        if (!(Date.parse(page.expires_at) > Date.now())) return expireResult()
        if (!document.hidden) setResult(page)
      } finally {
        if (!signal.aborted) readRows(false)
      }
    })
  }
  async function inspect(t: Turn, signal: AbortSignal) {
    if (document.hidden) return
    const viewer = new AbortController()
    const pendingView = AbortSignal.any([signal, viewer.signal, AbortSignal.timeout(30000)])
    const unwatch = watchView(() => {
      cover(true)
      viewer.abort()
    })
    setChecking(t.turn_id)
    setResult(undefined)
    showPreview(undefined)
    try {
      const data = await loadPreview(api, t, pendingView)
      pendingView.throwIfAborted()
      if (!document.hidden) showPreview(data)
    } catch (err) {
      if (!viewer.signal.aborted) throw err
      if (!signal.aborted) notify("Reopen the private preview to check access.")
    } finally {
      unwatch()
      if (!signal.aborted) setChecking(undefined)
    }
  }
  function createBoard(t: Turn) {
    if (historical || !branch || !t.result_id || t.committed_version !== branch.version) return
    submit(async (signal, id) => {
      const ticket = await api.createTurn(
        {
          ...id,
          thread_id,
          body: {
            text: "Make that a dashboard.",
            branch_id: branch.branch_id,
            expected_version: branch.version,
            referenced_result_id: t.result_id,
          },
        },
        signal,
      )
      if (ticket.thread_id !== thread_id || ticket.branch_id !== branch.branch_id)
        throw new ProtocolError("wrong_ticket")
      const turn = await api.getTurn({ turn_id: ticket.turn_id }, signal)
      signal.throwIfAborted()
      setResult(undefined)
      showPreview(undefined)
      track(scoped(turn, thread_id, branch.branch_id, ticket.turn_id))
    })
  }
  function revise() {
    if (historical || !preview || !branch || preview.fixture || preview.source.thread_id !== thread_id)
      return
    const { board, orientation } = preview
    const next = orientation === "horizontal" ? "vertical" : "horizontal"
    submit(async (signal, id) => {
      const ticket = await api.reviseDashboard(
        {
          ...id,
          dashboard_id: board.dashboard_id,
          body: {
            thread_id,
            branch_id: branch.branch_id,
            expected_version: branch.version,
            base_revision: board.revision,
            text: "Change the product chart to a " + next + " bar chart.",
          },
        },
        signal,
      )
      if (ticket.thread_id !== thread_id || ticket.branch_id !== branch.branch_id)
        throw new ProtocolError("wrong_ticket")
      const turn = await api.getTurn({ turn_id: ticket.turn_id }, signal)
      signal.throwIfAborted()
      setResult(undefined)
      showPreview(undefined)
      setConflict(undefined)
      track(scoped(turn, thread_id, branch.branch_id, ticket.turn_id))
    })
  }
  const active = turns.find((t) => !finished(t.status))
  const question = active?.status === "needs_input" ? active.clarification : undefined
  const blocked =
    historical || busy || !!active?.cancel_requested_at || !!error || !branch || (!!watch && !question)
  if (covered)
    return (
      <section aria-label="Private conversation">
        <p role="status">Refresh this branch to check access before showing your conversation.</p>
        <button disabled={busy} onClick={() => open(branch?.branch_id ?? thread.root_branch_id)}>
          Refresh branch
        </button>
      </section>
    )
  if (retry && branch)
    return (
      <section aria-label="Confirm request" aria-busy={busy}>
        <h1>{thread.title}</h1>
        <p role="alert">
          The request may have been saved. Retry once with the same details or refresh to see what was
          saved.
        </p>
        <button
          className="primary"
          disabled={busy || waiting}
          onClick={() => submit(retry.action, retry)}
        >
          {waiting ? "Waiting to retry…" : "Retry same request"}
        </button>
        <button disabled={busy} onClick={() => open(branch.branch_id)}>
          Refresh branch
        </button>
      </section>
    )
  return (
    <>
      <small>SYNTHETIC SALES</small>
      <h1>{thread.title}</h1>
      <nav>
        {branches.map((b) => (
          <button
            key={b.branch_id}
            aria-pressed={branch?.branch_id === b.branch_id}
            disabled={busy}
            onClick={() => open(b.branch_id)}
          >
            {b.branch_id === thread.root_branch_id ? "Original" : "Branch " + b.branch_id.slice(0, 8)}
          </button>
        ))}
        <button onClick={() => open(branch?.branch_id ?? thread.root_branch_id)} disabled={busy}>
          Refresh branch
        </button>
        <button
          disabled={blocked || !!active}
          onClick={() =>
            submit(async (signal, id) => {
              const b = await api.createBranch({ thread_id, ...id, body: {} }, signal)
              signal.throwIfAborted()
              if (
                b.thread_id !== thread_id ||
                b.version !== 0 ||
                b.from_turn_id ||
                b.active_turn_id ||
                branches.some((old) => old.branch_id === b.branch_id)
              )
                throw new ProtocolError("invalid_reset")
              open(b.branch_id, b)
            })
          }
        >
          Reset analysis
        </button>
      </nav>
      {error && <p role="alert">{error}</p>}
      {conflict && branch && (
        <button disabled={busy} onClick={() => open(branch.branch_id, undefined, conflict)}>
          Reload dashboard
        </button>
      )}
      {notice && <p role="status">{notice}</p>}
      {restored?.analysis && branch?.version === 0 && (
        <section aria-label="Restored state">
          <h2>Restored analysis</h2>
          <Provenance analysis={restored.analysis} />
          {restored.result_id && (
            <button disabled={busy} onClick={() => results(restored)}>
              View restored results
            </button>
          )}
        </section>
      )}
      {branch && (cursor || historical || shifted || legacy) && (
        <div ref={messageNav} role="group" tabIndex={-1} aria-label="Message history">
          <p role="status">
            {historical
              ? legacy
                ? "Earlier messages are read-only. Continue to the last page to reply."
                : "Earlier messages are read-only. Return to the latest messages to reply."
              : shifted
                ? "Refresh history to include earlier messages."
                : legacy
                  ? "This server shows messages oldest first."
                  : `Showing the latest ${turns.length} messages.`}
          </p>
          {cursor && (
            <button
              disabled={busy || !!watch || !!active || !!draft || !!error}
              onClick={continueHistory}
            >
              {legacy ? "Next messages" : "Older messages"}
            </button>
          )}
          {((historical && !legacy) || shifted || (legacy && !historical)) && (
            <button
              disabled={busy || !!watch || !!active || !!draft}
              onClick={() => open(branch.branch_id)}
            >
              {historical ? "Latest messages" : "Refresh history"}
            </button>
          )}
          {draft && <p>Send or clear your draft before browsing history.</p>}
        </div>
      )}
      {turns.map((t) => (
        <article key={t.turn_id}>
          <h2>{t.text}</h2>
          <p role="status">
            {t.cancel_requested_at && !finished(t.status) ? "Cancellation pending" : t.status}
          </p>
          {t.status === "succeeded" && t.analysis && (
            <details>
              <summary>Analysis details</summary>
              <Provenance analysis={t.analysis} />
            </details>
          )}
          {t.answer && !revalidating && <p className="answer">{t.answer}</p>}
          {t.problem && <p className="problem">{t.problem.detail}</p>}
          {t.status === "reconciling" && (
            <p>
              Checking the existing operation. Keep this request open or return to this thread for its
              outcome.
            </p>
          )}
          {t.status === "succeeded" &&
            t.analysis?.cohort &&
            t.analysis.population === "fixed" &&
            !t.dashboard_id &&
            t.committed_version === branch?.version &&
            t.result_id && (
              <button disabled={blocked || !!active} className="primary" onClick={() => createBoard(t)}>
                Create private dashboard
              </button>
            )}
          {t.status === "succeeded" && t.dashboard_id && t.analysis?.cohort && (
            <button
              className="primary"
              disabled={busy}
              onClick={() => run((signal) => inspect(t, signal))}
            >
              {checking === t.turn_id ? "Checking private access…" : "Open private preview"}
            </button>
          )}
          {t.problem?.code === "revision_required" && (
            <button
              disabled={busy}
              onClick={() => {
                const last = turns.findLast(
                  (candidate) => candidate.dashboard_id && candidate.status === "succeeded",
                )
                if (last) run((signal) => inspect(last, signal))
                else notify("Open a saved dashboard in the conversation to edit its current revision.")
              }}
            >
              Review dashboard edit
            </button>
          )}
          {preview && preview.origin === t.turn_id && (
            <Comparison
              key={preview.board.revision}
              preview={preview}
              checking={revalidating}
              open={openDashboard}
              busy={blocked || !!active}
              revise={revise}
              close={() => showPreview(undefined)}
            />
          )}
          {t.clarification && t.status === "needs_input" && <p>{t.clarification.question}</p>}
          {t.result_id && (
            <button disabled={busy} onClick={() => results(t)}>
              View results
            </button>
          )}
          {t.status === "succeeded" && (
            <button
              disabled={busy || historical || !!error}
              onClick={() =>
                submit(async (signal, id) => {
                  const b = await api.createBranch(
                    { thread_id, ...id, body: { from_turn_id: t.turn_id } },
                    signal,
                  )
                  signal.throwIfAborted()
                  if (b.thread_id !== thread_id || b.from_turn_id !== t.turn_id)
                    throw new ProtocolError("wrong_fork")
                  open(b.branch_id, b)
                })
              }
            >
              Fork here
            </button>
          )}
          {finished(t.status) ? (
            <button
              disabled={busy || historical || !!error}
              onClick={() =>
                submit(async (signal, id) => {
                  const receipt = await api.submitFeedback(
                    { turn_id: t.turn_id, ...id, body: { category: "wrong_value" } },
                    signal,
                  )
                  if (receipt.turn_id !== t.turn_id) throw new ProtocolError("wrong_feedback")
                  notify("Incorrect value reported")
                })
              }
            >
              Report incorrect value
            </button>
          ) : (
            <button
              disabled={busy || historical || !!error || !!t.cancel_requested_at}
              onClick={() =>
                submit(async (signal, id) => {
                  stream.current.abort()
                  try {
                    await api.cancelTurn({ ...id, turn_id: t.turn_id }, signal)
                  } catch (err) {
                    if (
                      !(
                        err instanceof ApiError &&
                        err.status === 409 &&
                        err.problem.code === "already_terminal"
                      )
                    )
                      throw err
                  }
                  const updated = await api.getTurn({ turn_id: t.turn_id }, signal)
                  signal.throwIfAborted()
                  track(scoped(updated, thread_id, t.branch_id, t.turn_id))
                })
              }
            >
              Cancel request
            </button>
          )}
        </article>
      ))}
      {readingRows && <p role="status">Checking access and loading results…</p>}
      {result && (
        <section className="results" aria-label="Query results">
          <small>RESULT SOURCE</small>
          <h2>{result.source}</h2>
          <Provenance analysis={result.analysis} page={result} />
          <Rows key={result.result_id + "/" + (result.next_cursor ?? "")} result={result} />
          {result.next_cursor && (
            <button disabled={busy} onClick={() => results(result)}>
              Next rows
            </button>
          )}
          <button onClick={() => setResult(undefined)}>Close results</button>
        </section>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (blocked || !branch || !draft.trim()) return
          submit(async (signal, id) => {
            const ticket =
              question && active
                ? await api.clarifyTurn(
                    {
                      ...id,
                      turn_id: active.turn_id,
                      body: { clarification_id: question.clarification_id, text: draft },
                    },
                    signal,
                  )
                : await api.createTurn(
                    {
                      ...id,
                      thread_id,
                      body: {
                        branch_id: branch.branch_id,
                        expected_version: branch.version,
                        text: draft,
                      },
                    },
                    signal,
                  )
            if (
              ticket.thread_id !== thread_id ||
              ticket.branch_id !== branch.branch_id ||
              (question && ticket.turn_id !== active?.turn_id)
            )
              throw new ProtocolError("wrong_ticket")
            const t = await api.getTurn({ turn_id: ticket.turn_id }, signal)
            signal.throwIfAborted()
            edit("")
            setResult(undefined)
            showPreview(undefined)
            track(scoped(t, thread_id, branch.branch_id, ticket.turn_id))
          })
        }}
      >
        <label>
          {question ? "Clarification" : "Question"}
          <textarea
            disabled={blocked}
            value={draft}
            onChange={(e) => edit(e.target.value)}
            placeholder="Ask about sales…"
          />
        </label>
        <button className="primary" disabled={blocked || !draft.trim()}>
          {question ? "Reply" : "Ask"}
        </button>
      </form>
    </>
  )
}
