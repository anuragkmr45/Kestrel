import validators from "./generated/validation.cjs"
import type { Dashboard, Problem, ResultPage, TurnTicket } from "./generated/client"

type Route = [
  string,
  "GET" | "POST",
  string,
  [string, string, "path" | "query" | "header"][],
  number,
  string,
  number[],
]
type Input = Record<string, unknown>
const requestLimit = 65536
const responseLimit = 1048576

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly problem: Problem,
    readonly retryAfter: string | null,
  ) {
    super(problem.code)
  }
}

export class ProtocolError extends Error {}

// A response may carry the presentation context for this exact validated
// document. Concurrent reads must never overwrite one another's turn binding.
type Source = { turn: string; orientation: "horizontal" | "vertical" }
const sources = new WeakMap<object, Source>()
export const dashboardSource = (board: Dashboard) => sources.get(board)

function rememberSource(result: Dashboard, headers: Headers) {
  const via = headers.get("link")
  const orientation = headers.get("kestrel-chart-orientation")
  if (!via && !orientation) return // Legacy v1 representation
  const source = via?.match(/^<\/v1\/turns\/([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})>; rel="via"$/)
  if (!source || (orientation !== "vertical" && orientation !== "horizontal"))
    throw new ProtocolError("invalid_dashboard_source")
  sources.set(result, { turn: source[1], orientation })
}

function safeText(value: unknown): boolean {
  if (typeof value === "string") return !/[\u0000\uD800-\uDFFF]/u.test(value)
  if (typeof value === "object" && value !== null) {
    return Object.entries(value).every(([k, v]) => safeText(k) && safeText(v))
  }
  return true
}

export function validate(schema: string, data: unknown): void {
  if (!validators[schema]?.(data) || !safeText(data)) throw new ProtocolError("invalid_fields")
  if (schema === "ResultPage") {
    const page = data as ResultPage
    if (page.rows.some((row) => row.length !== page.columns.length))
      throw new ProtocolError("row_width")
  }
  if (schema === "TurnTicket") {
    const ticket = data as TurnTicket
    const path = "/v1/turns/" + ticket.turn_id
    if (ticket.status_url !== path || ticket.events_url !== path + "/events") {
      throw new ProtocolError("ticket_mismatch")
    }
  }
}

async function page(response: Response, max: number): Promise<unknown> {
  const reader = response.body?.getReader()
  if (!reader) throw new ProtocolError("empty_body")
  const decoder = new TextDecoder("utf-8", { fatal: true })
  let size = 0
  let text = ""
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      size += value.byteLength
      if (size > max) throw new ProtocolError("payload_too_large")
      text += decoder.decode(value, { stream: true })
    }
    return JSON.parse(text + decoder.decode())
  } catch (err) {
    if (err instanceof ProtocolError) throw err
    throw new ProtocolError("invalid_response")
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

// A fresh token is obtained on every attempt. This layer never retries a mutation.
export abstract class Transport {
  constructor(
    private readonly token: () => string,
    private readonly request: typeof fetch = (url, init) => fetch(url, init),
  ) {}

  protected async send<T>(route: Route, input: Input, signal?: AbortSignal): Promise<T> {
    const [name, method, template, params, success, schema, errors] = route
    validate(name, input)
    const token = this.token()
    if (!/^[\x21-\x7e]+$/.test(token)) throw new ProtocolError("missing_identity")
    const accept = schema === "stream" ? "text/event-stream" : "application/json"
    const headers = new Headers({ Authorization: "Bearer " + token, Accept: accept })
    const query = new URLSearchParams()
    let path = template
    for (const [key, wire, location] of params) {
      if (input[key] === undefined) continue
      const value = String(input[key])
      if (location === "path") path = path.replace("{" + wire + "}", encodeURIComponent(value))
      else if (location === "header") headers.set(wire, value)
      else query.set(wire, value)
    }
    const body = JSON.stringify(input.body)
    if (body !== undefined) {
      if (new TextEncoder().encode(body).byteLength > requestLimit)
        throw new ProtocolError("payload_too_large")
      headers.set("Content-Type", "application/json")
    }
    const target = query.size ? path + "?" + query.toString() : path
    const response = await this.request(target, {
      method,
      headers,
      body,
      signal,
      redirect: "error",
      mode: "same-origin",
      credentials: "omit",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    })
    const media = response.headers.get("content-type")?.split(";")[0].trim().toLowerCase()
    if (errors.includes(response.status) && media === "application/json") {
      const problem = await page(response, requestLimit)
      validate("Problem", problem)
      throw new ApiError(response.status, problem as Problem, response.headers.get("retry-after"))
    }
    if (schema === "stream" && response.status === 204) return response as T
    if (response.status !== success || media !== accept) {
      await response.body?.cancel().catch(() => {})
      throw new ProtocolError("unexpected_response")
    }
    if (schema === "stream") return response as T
    const result = await page(response, responseLimit)
    validate(schema, result)
    if (name === "getDashboard") rememberSource(result as Dashboard, response.headers)
    return result as T
  }
}
