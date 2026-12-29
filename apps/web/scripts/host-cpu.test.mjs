import test from "node:test"
import assert from "node:assert/strict"
import { observeWave } from "./host-cpu.mjs"

test("measure just the submission and keep initial CPU values out of evidence", async () => {
  let phase = 0
  const result = await observeWave(
    async () => {
      phase = 1
      return [1, 2]
    },
    () => ({ busy: 7000 + phase * 150, total: 84000 + phase * 500, count: 2 }),
  )
  assert.deepEqual(result.rows, [1, 2])
  assert.equal(result.host_cpu.missing, false)
  assert.deepEqual(
    result.host_cpu.points.map((p) => p.slice(2)),
    [
      [0, 0],
      [150, 500],
    ],
  )
  assert.ok(result.host_cpu.points[1][1] <= result.host_cpu.span_us)
})
test("an unavailable reading or CPU change keeps real rows without replay", async () => {
  for (const mode of ["unavailable", "changed"]) {
    let submits = 0,
      samples = 0
    const result = await observeWave(
      async () => [++submits],
      () => {
        if (mode === "unavailable") throw Error("held")
        return { count: ++samples, busy: 12, total: 100 }
      },
    )
    assert.equal(result.host_cpu.missing, true)
    assert.equal(submits, 1)
    assert.deepEqual(result.rows, [1])
  }
})
test("an interrupted submission propagates exactly once", async () => {
  let submits = 0
  await assert.rejects(
    observeWave(async () => {
      submits++
      throw Error("interrupted")
    }),
    /interrupted/,
  )
  assert.equal(submits, 1)
})
