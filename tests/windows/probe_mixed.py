"""Four independent K36 CPU fault controls. No live mode or open network."""
import asyncio
import json
from unittest.mock import patch

from deploy.windows import benchmark, gateway, r08_probe
from deploy.windows.gpu_kit import require


async def one(users, contexts):
    # Withhold approval exactly once after 99 measured good replies. Every tested wave
    # divides 100, so exactly twenty additional planned calls must remain unsent.
    original = gateway.Synthetic.validate
    checked = 0

    def hold(self, payload, value):
        nonlocal checked
        require(original(self, payload, value) is True, "invalid_fixture")
        checked += 1
        if checked == 100:
            return None
        return True

    with patch.object(gateway.Synthetic, "validate", hold):
        result = await benchmark.stage(users, 120, contexts)
    require(result["passed"] is False and result["outcomes"] == {"ok": 99, "unavailable": 1}
            and checked == result["requests"] == result["dispatches"] == result["finished"] == 100
            and result["gateway_idle"] and result["peak_running"] == 1
            and result["structured_success_pct"] == 99 and result["failure_pct"] == 1
            and result["receipts"]["matched"] == 100 and not result["resources"]["fault"]
            and not result["resources"].get("pressure"), "unexpected_run")
    all_calls = result["attempts"]
    require(all_calls["covered"] and not all_calls["reconciliation_required"]
            and all_calls["omitted"] == 20 and all_calls["failed_dispatch"] == 1
            and all_calls["refused_before_queue"] == all_calls["failed_wait"] == 0, "missing_receipt")
    for name in ("client_ms", "service_ms", "queue_ms", "settlement_ms"):
        require(all_calls[name]["n"] == 100 and "p99" in all_calls[name], "missing_interval")
    require(result["end_to_end_ms"]["n"] == result["service_ms"]["n"] == 99
            and "p99" not in result["end_to_end_ms"] and result["failed_ms"]["n"] == 1
            and result["admission"]["failed_service_ms"]["n"] == 1, "outcome_denominator")
    return dict(users=users, omitted=all_calls["omitted"], answered=result["outcomes"]["ok"],
                held=all_calls["failed_dispatch"], all_p95_ms=all_calls["client_ms"]["p95"],
                all_p99_ms=all_calls["client_ms"]["p99"], service_p95_ms=all_calls["service_ms"]["p95"],
                wait_p95_ms=all_calls["queue_ms"]["p95"], peak_waiting=result["peak_waiting"])


async def run():
    contexts = r08_probe.credentials()
    async with asyncio.timeout(90):
        return [await one(users, contexts) for users in benchmark.LOADS]


if __name__ == "__main__":
    try:
        print(json.dumps(dict(synthetic=True, stages=asyncio.run(run())), sort_keys=True, allow_nan=False))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Mixed CPU check held. Review local timings, TLS and workload boundaries.") from None
