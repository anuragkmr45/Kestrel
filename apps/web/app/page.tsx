"use client"

import { useEffect, useRef, useState } from "react"
import { AnalysisView, Branch, KestrelClient, ResultPage, Thread, Turn } from "../lib/api/generated/client"
import { ApiError, ProtocolError } from "../lib/api/transport"
import { finished, follow, scoped } from "../lib/replay"
import { Comparison, loadPreview, Preview } from "./comparison"
import "./workspace.css"

const key = () => ({ idempotency_key: crypto.randomUUID() })
type Run = (work: (signal: AbortSignal) => Promise<void>) => void

function Provenance({ analysis: a, page }: { analysis: AnalysisView; page?: ResultPage }) {
  const period = (p: AnalysisView["period"]) => p.start + " to before " + p.end_exclusive
  const filters = a.filters.map(f => [f.field, f.operator === "eq" ? "=" : f.operator, f.values.join(", ")].join(" "))
  const group = a.cohort || a.population === "fixed" ? "Fixed membership"
    : a.population === "rank" ? (a.top_n ? "Ranked top " + a.top_n : "Ranked")
    : a.population === "all_permitted" ? "All permitted records" : "Unspecified"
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
      {fields.map(([label, value]) => value && (
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  )
}

export default function Home() {
  const [api, connect] = useState<KestrelClient>()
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
        <Workspace api={api} logout={logout} />
      ) : (
        <form
          className="entry"
          onSubmit={(e) => {
            e.preventDefault()
            const field = e.currentTarget.elements.namedItem("session") as HTMLInputElement
            const token = field.value.trim()
            field.value = ""
            if (token) connect(new KestrelClient(() => token))
          }}
        >
          <small>DEVELOPMENT WORKSPACE</small>
          <h1>Explore synthetic sales</h1>
          <p>Use a temporary test session for this tab. Model behavior is simulated. Calculations run on synthetic sales in PostgreSQL.</p>
          <details>
            <summary>Get a local Docker session</summary>
            <p>Run this command in your private development terminal. Paste the result below and keep it out of logs and shared files.</p>
            <code>docker compose --profile core exec -T api python -B -m apps.session analyst</code>
          </details>
          <label>
            Test session token
            <input name="session" type="password" required autoComplete="off" />
          </label>
          <button className="primary">Open workspace</button>
        </form>
      )}
    </main>
  )
}

function Workspace({ api, logout }: { api: KestrelClient; logout: () => void }) {
  const [threads, setThreads] = useState<Thread[]>([])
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
        <button
          disabled={busy}
          onClick={() =>
            run(async (signal) => {
              const t = await api.createThread({ ...key(), body: { title: "Sales analysis" } }, signal)
              setThreads((items) => [t, ...items])
              select(t)
            })
          }
        >
          ＋ New thread
        </button>
        {threads.map((t) => (
          <button
            key={t.thread_id}
            aria-pressed={thread?.thread_id === t.thread_id}
            disabled={busy}
            onClick={() => select(t)}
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
      <section>
        {error && <p role="alert">{error}</p>}
        {thread ? (
          <Conversation key={thread.thread_id} {...{ thread, api, logout }} />
        ) : (
          <h1>Choose a thread or start a new analysis</h1>
        )}
      </section>
    </div>
  )
}

function Conversation({
  thread,
  api,
  logout,
}: {
  thread: Thread
  api: KestrelClient
  logout: () => void
}) {
  const { thread_id } = thread
  const [branches, setBranches] = useState<Branch[]>([])
  const [branch, select] = useState<Branch>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [result, setResult] = useState<ResultPage>()
  const [preview, showPreview] = useState<Preview>()
  const [restored, restore] = useState<Turn>()
  const [cursor, more] = useState<string>()
  const [draft, edit] = useState("")
  const [error, warn] = useState("")
  const [notice, notify] = useState("")
  const [busy, lock] = useState(false)
  const [watch, monitor] = useState<Turn>()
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
    setResult(undefined)
    showPreview(undefined)
    restore(undefined)
    setTurns([])
    more(undefined)
    select(undefined)
    edit("")
    notify("This result expired. Reopen the branch to check available messages.")
  }
  useEffect(() => {
    if (!result && !preview) return
    let timer: ReturnType<typeof setTimeout>
    const check = () => {
      clearTimeout(timer)
      const left = (preview ? Math.min(Date.parse(preview.ranked.expires_at), Date.parse(preview.fixed.expires_at))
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
    if (err instanceof ApiError && err.status === 410 && err.problem.code === "result_expired")
      return expireResult()
    warn("Request interrupted. Refresh the branch to confirm its state.")
  }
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
  function apply(t: Turn) {
    setTurns((prev) => [...prev.filter((old) => old.turn_id !== t.turn_id), t])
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
  async function load(b: Branch, signal: AbortSignal, after?: string) {
    const { branch_id } = b
    const page = await api.listTurns(
      { thread_id, branch_id, ...(after ? { cursor: after } : {}) },
      signal,
    )
    signal.throwIfAborted()
    const items = page.items.map((t) => scoped(t, thread_id, branch_id, t.turn_id))
    setTurns(items)
    more(page.next_cursor)
    if (b.active_turn_id) {
      const t = await api.getTurn({ turn_id: b.active_turn_id }, signal)
      signal.throwIfAborted()
      track(scoped(t, thread_id, branch_id, b.active_turn_id))
    }
  }
  function open(id: string, fresh?: Branch) {
    scope.current.abort()
    stream.current.abort()
    scope.current = new AbortController()
    pending.current = false
    setTurns([])
    setResult(undefined)
    showPreview(undefined)
    restore(undefined)
    monitor(undefined)
    edit("")
    more(undefined)
    select(undefined)
    run(async (signal) => {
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
      setBranches(all)
      const b = all.find((x) => x.branch_id === id)
      if (!b) throw new ProtocolError("missing_branch")
      if (b.version === 0 && b.from_turn_id) {
        const prior = await api.getTurn({ turn_id: b.from_turn_id },signal)
        signal.throwIfAborted()
        if (prior.thread_id !== thread_id || prior.turn_id !== b.from_turn_id || prior.status !== "succeeded")
          throw new ProtocolError("invalid_parent")
        restore(prior)
      }
      select(b)
      await load(b, signal)
    })
  }
  useEffect(() => {
    open(thread.root_branch_id)
    return () => {
      scope.current.abort()
      stream.current.abort()
    }
  }, [])
  function results(result_id: string, cursor?: string) {
    run(async (signal) => {
      const page = await api.getResult({ result_id, ...(cursor ? { cursor } : {}) }, signal)
      signal.throwIfAborted()
      if (page.result_id !== result_id) throw new ProtocolError("wrong_result")
      if (!(Date.parse(page.expires_at) > Date.now())) return expireResult()
      showPreview(undefined)
      setResult(page)
    })
  }
  const active = turns.find((t) => !finished(t.status))
  const question = active?.status === "needs_input" ? active.clarification : undefined
  const blocked = busy || !!active?.cancel_requested_at || !!error || !branch || (!!watch && !question)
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
          onClick={() => run(async signal => {
            const b = await api.createBranch({ thread_id, ...key(), body: {} }, signal)
            signal.throwIfAborted()
            if (b.thread_id !== thread_id || b.version !== 0 || b.from_turn_id || b.active_turn_id ||
                branches.some(old => old.branch_id === b.branch_id))
              throw new ProtocolError("invalid_reset")
            open(b.branch_id, b)
          })}
        >
          Reset analysis
        </button>
      </nav>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {restored?.analysis && branch?.version === 0 && <section aria-label="Restored state">
        <h2>Restored analysis</h2>
        <Provenance analysis={restored.analysis} />
        {restored.result_id && <button disabled={busy} onClick={() => results(restored.result_id!)}>View restored results</button>}
      </section>}
      {turns.map((t) => (
        <article key={t.turn_id}>
          <h2>{t.text}</h2>
          <p role="status">
            {t.cancel_requested_at && !finished(t.status) ? "Cancellation pending" : t.status}
          </p>
          {t.status === "succeeded" && t.analysis && (
            <details><summary>Analysis details</summary><Provenance analysis={t.analysis} /></details>
          )}
          {t.answer && <p className="answer">{t.answer}</p>}
          {t.problem && <p className="problem">{t.problem.detail}</p>}
          {t.status === "succeeded" && t.dashboard_id && t.analysis?.cohort && (
            <button className="primary" disabled={busy} onClick={() => run(async signal => {
              const data = await loadPreview(api,t,signal)
              setResult(undefined)
              showPreview(data)
            })}>Open private preview</button>
          )}
          {preview && preview.board.dashboard_id === t.dashboard_id &&
            <Comparison preview={preview} close={() => showPreview(undefined)} />}
          {t.clarification && t.status === "needs_input" && <p>{t.clarification.question}</p>}
          {t.result_id && (
            <button disabled={busy} onClick={() => results(t.result_id!)}>
              View results
            </button>
          )}
          {t.status === "succeeded" && (
            <button
              disabled={busy}
              onClick={() =>
                run(async (signal) => {
                  const b = await api.createBranch(
                    { thread_id, ...key(), body: { from_turn_id: t.turn_id } },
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
              disabled={busy}
              onClick={() =>
                run(async (signal) => {
                  const receipt = await api.submitFeedback(
                    { turn_id: t.turn_id, ...key(), body: { category: "wrong_value" } },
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
              disabled={busy || !!t.cancel_requested_at}
              onClick={() =>
                run(async (signal) => {
                  stream.current.abort()
                  try {
                    await api.cancelTurn({ ...key(), turn_id: t.turn_id }, signal)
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
      {cursor && branch && (
        <button disabled={busy} onClick={() => run((signal) => load(branch, signal, cursor))}>
          Next messages
        </button>
      )}
      {result && (
        <div className="results">
          <small>RESULT SOURCE</small>
          <h2>{result.source}</h2>
          <Provenance analysis={result.analysis} page={result} />
          <table>
            <thead>
              <tr>
                {result.columns.map((c, i) => (
                  <th key={i}>
                    {c.name} {c.unit}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {result.rows.map((row, i) => (
                <tr key={i}>
                  {row.map((v, j) => (
                    <td key={j}>{v ?? "Unavailable"}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {result.next_cursor && (
            <button disabled={busy} onClick={() => results(result.result_id, result.next_cursor)}>
              Next rows
            </button>
          )}
          <button onClick={() => setResult(undefined)}>Close results</button>
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (blocked || !branch || !draft.trim()) return
          run(async (signal) => {
            const ticket =
              question && active
                ? await api.clarifyTurn(
                    {
                      ...key(),
                      turn_id: active.turn_id,
                      body: { clarification_id: question.clarification_id, text: draft },
                    },
                    signal,
                  )
                : await api.createTurn(
                    {
                      ...key(),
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
