// R14. Machine-wide CPU, separate from container counters. Only relative
// elapsed time and deltas leave this process. No host names or model strings.
import { cpus } from "node:os"

const period = 250
const limit = 480

function snapshot() {
  const list = cpus()
  if (!list.length || list.length > 1024) throw Error("Unavailable host counters")
  let busy = 0
  let total = 0
  for (const {
    times: { user, nice, sys, idle, irq },
  } of list) {
    if ([user, nice, sys, idle, irq].some((v) => !Number.isSafeInteger(v) || v < 0))
      throw Error("Missing CPU counter")
    busy += user + nice + sys + irq
    total += user + nice + sys + irq + idle
  }
  return { busy, total, count: list.length }
}

export async function observeWave(submit, read = snapshot) {
  const start = performance.now()
  const now = () => Math.floor(1000 * (performance.now() - start))
  const points = []
  let base,
    missing = false
  function sample() {
    // Retain a missing observation as a hold. Finish accounting for work
    // already admitted and never replay it just to obtain more measurements.
    if (missing) return
    if (points.length >= limit) {
      missing = true
      return
    }
    const before = now()
    try {
      const next = read()
      const after = now()
      if (!base) base = next
      if (next.count !== base.count) throw Error("CPU count changed")
      points.push([before, after, next.busy - base.busy, next.total - base.total])
    } catch {
      missing = true
    }
  }
  sample()
  const timer = setInterval(sample, period)
  let rows
  try {
    rows = await submit()
  } finally {
    clearInterval(timer)
  }
  sample()
  const span_us = now()
  // A timer may have fired just before completion. Combine a sub-tick tail
  // with its predecessor, keeping the original first and last readings.
  if (points.length > 2 && points.at(-1)[0] - points.at(-2)[1] < 125000) points.splice(-2, 1)
  const host_cpu = { count: base?.count ?? 0, span_us, points, missing }
  return { rows, elapsed_ms: Math.round(span_us / 1000), host_cpu }
}
