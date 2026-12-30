"""K36/R14. Account for every offered position and cross-check independent observers."""

from dataclasses import dataclass, field
from hashlib import sha256
from hmac import digest
from secrets import token_bytes

from scripts.validation.compose_core import require
from scripts.validation.load_browser import CASES, uid
from src.kestrel.observations import summarize

TARGETS = {"simple": 5000, "standard": 15000}
KINDS = {
    "T1": "simple",
    "T2": "standard",
    "T3": "standard",
    "T4": "standard",
    "exclude": "simple",
    "simulation": "standard",
}
CLOCKS = (
    "issued_ms",
    "admission_ms",
    "first_ms",
    "response_ms",
    "complete_ms",
    "render_ms",
    "awaited_ms",
)
API = {"accepted", "authorize"}
WORKER = {
    "queue",
    "graph.resolve",
    "checkpoint.retrieve",
    "graph.retrieve",
    "checkpoint.plan",
    "graph.plan",
    "checkpoint.validate",
    "graph.validate",
    "checkpoint.preflight",
    "graph.preflight",
    "warehouse.execute",
    "graph.execute",
    "graph.verify",
    "checkpoint.compose",
    "graph.compose",
    "graph.complete",
}
MOCK = {"simulation.resolve", "simulation.execute"}
PAIRED = {"inference.resolve", "inference.execute"}
OUTCOMES = {
    "succeeded",
    "failed",
    "denied",
    "cancelled",
    "needs_input",
    "reconciling",
    "unexpected",
    "timeout",
    "interrupted",
    "refused",
    "unconfirmed",
    "page_error",
}
PHASES = {"submit", "answer", "answer_value", "result", "table_value"}


def integer(value, limit=150000):
    return type(value) is int and 0 <= value <= limit


def measure(value):
    return value if integer(value) else None


def within_wave(row, wall_ms):
    # All clocks start with the individual submit. The browser wraps the
    # entire group. A successful caller cannot outlast that observation.
    return (
        integer(wall_ms)
        and all(integer(row[k]) for k in CLOCKS)
        and row["issued_ms"]
        <= row["admission_ms"]
        <= row["first_ms"]
        <= row["response_ms"]
        <= row["complete_ms"]
        <= row["awaited_ms"]
        <= wall_ms
        and row["render_ms"] == row["complete_ms"] - row["response_ms"]
    )


def spans(data, expected):
    require(
        data["selected"] == len(expected)
        and data["outcomes"] == {"ok": len(expected)}
        and data["http"] == ({"createTurn.2xx": 1} if expected == API else {})
        and data["dropped"] == 0
        and set(data["timings"]) == expected,
        "complete stage evidence",
    )
    result = {}
    for stage, obs in data["timings"].items():
        require(
            obs["samples"] == 1 and integer(obs["max_ms"]) and obs["max_ms"] == obs["p95_ms"], "one span"
        )
        result[stage] = obs["max_ms"]
    return result


def distribution(records):
    values = [r for r in records if r.get("verified")]
    stats = {}
    for key in (*CLOCKS, "queue_ms", "service_ms", "warehouse_ms", "generation_ms"):
        data = [r[key] for r in values if r.get(key) is not None]
        if data:
            stats[key] = summarize(data)
    return stats


def summary(users, waves, *, healthy=True):
    results = {}
    for kind, target in TARGETS.items():
        expected = [c for c in CASES if KINDS[c] == kind]
        n = users * len(expected)
        selected = [w for w in waves if KINDS[w["case"]] == kind]
        rows = [r for w in selected for r in w["positions"]]
        verified = sum(bool(r.get("verified")) for r in rows)
        stats = distribution(rows)
        complete = (
            healthy
            and verified == len(rows) == n
            and [w["case"] for w in selected] == expected
            and all(within_wave(r, w["wall_ms"]) for w in selected for r in w["positions"])
            and all(
                [r["position"] for r in w["positions"]] == list(range(1, users + 1)) for w in selected
            )
        )
        waited = [
            r["awaited_ms"] for r in rows if not r.get("verified") and r.get("awaited_ms") is not None
        ]
        results[kind] = {
            "planned": n,
            "omitted": n
            - len(
                {
                    (w["case"], r["position"])
                    for w in selected
                    for r in w["positions"]
                    if 1 <= r["position"] <= users
                }
            ),
            "unsent": sum(r["issued"] == 0 for r in rows),
            "issued": sum(r["issued"] for r in rows),
            "acknowledged": sum(r["acknowledged"] for r in rows),
            "admitted": sum(bool(r.get("admitted")) for r in rows),
            "dispatched": sum(bool(r.get("dispatched")) for r in rows),
            "warehouse_matches": sum(bool(r.get("witness")) for r in rows),
            "settled": sum(bool(r.get("settled")) for r in rows),
            "verified": verified,
            "timeouts": sum(r["status"] == "timeout" for r in rows),
            "errors": len(rows) - verified,
            "unsuccessful_wait_ms": summarize(waited) if waited else None,
            "covered": sum(r.get("admitted") is not None for r in rows),
            "target_ms": target,
            "timings": stats,
            "decision": ("below" if stats["complete_ms"]["p95_ms"] < target else "breach")
            if complete
            else "hold",
        }
    return results


@dataclass(repr=False)
class Audit:
    users: int
    paired: bool = field(default=False, kw_only=True)
    # Only a run-scoped opaque join handle leaves the process. Never persist the blinding value.
    salt: bytes = field(default_factory=lambda: token_bytes(32))
    ids: set = field(default_factory=set)
    threads: dict = field(default_factory=dict)
    cohorts: dict = field(default_factory=dict)
    runtime: str | None = None

    def tag(self, value):
        return digest(self.salt, value.encode(), sha256).hex()[:32] if uid(value) else None

    def offered(self, case, rows, elapsed):
        require(case in CASES and len(rows) == self.users and integer(elapsed), "offered positions")
        positions = []
        for n, r in enumerate(rows, 1):
            require(
                r["ordinal"] == n and integer(r["issued"], 50) and integer(r["streams"], 50),
                "bounded requests",
            )
            positions.append(
                {
                    "position": n,
                    "status": r["status"] if r["status"] in OUTCOMES else "unexpected",
                    "failed_at": r.get("failed_at") if r.get("failed_at") in PHASES else None,
                    "http": r["http"] if integer(r["http"], 599) else None,
                    "streams": r["streams"],
                    "issued": r["issued"],
                    "acknowledged": r["admitted"] is True,
                    "submission_ref": self.tag(r["request"]),
                    **{k: measure(r[k]) for k in CLOCKS},
                }
            )
        return {"case": case, "class": KINDS[case], "wall_ms": elapsed, "positions": positions}

    def attach(self, wave, rows, ledger):
        # The request key is available even on a lost 202 response. A server
        # receipt must still match its principal, thread and original operation.
        by_key = {v["request"]: v for v in ledger.values()}
        require(len(by_key) == len(ledger) and None not in by_key, "unique admissions")
        matched = {}
        for p, r in zip(wave["positions"], rows, strict=True):
            record = by_key.get(r["request"])
            p["admitted"] = record is not None
            if record is None:
                continue
            p.update(
                admitted_ref=self.tag(record["ticket"]),
                correlation_ref=self.tag(record["correlation"]),
                receipt_ref=self.tag(record["op"]),
                result_ref=self.tag(record["result"]),
                queue_ms=measure(record["queue_ms"]),
                service_ms=measure(record["service_ms"]),
                settled=record["terminal"] == 1,
                dispatched=record["dispatch_seen"] is True,
                witness=record["witness"] is True,
                answered=sum(v["status"] == "answered" for v in record["transports"]),
                transports=len(record["transports"]),
            )
            matched[r["ordinal"]] = record
        require(len(matched) == len(ledger), "no foreign admissions")
        return matched

    def verify_wave(self, wave, rows, matches, api, worker):
        # A failed position holds the entire stage without discarding good
        # sibling observations or replacing an observed failure cost with zero.
        errors = []
        for row, target in zip(rows, wave["positions"], strict=True):
            try:
                n = row["ordinal"]
                require(n in matches, "missing control receipt")
                cid = matches[n]["correlation"]
                require(cid in api and cid in worker, "missing correlated observations")
                self.verify(
                    wave["case"], row, target, matches[n], api[cid], worker[cid], wall_ms=wave["wall_ms"]
                )
            except RuntimeError as exc:
                errors.append(exc)
        if errors:
            raise errors[0]

    def verify(self, case, row, target, control, api, worker, *, wall_ms):
        n = row["ordinal"]
        require(
            row["issued"] == 1
            and row["sameRequest"] is True
            and row["http"] == 202
            and row["admitted"] is True
            and row["status"] == "succeeded"
            and row["streams"] <= 1,
            "exact browser success",
        )
        require(
            within_wave(row, wall_ms) and all(row[k] == target[k] for k in CLOCKS),
            "browser clocks",
        )
        require(
            all(row[k] == control[k] for k in ("ticket", "result", "correlation", "thread", "request"))
            and control["owner"] == f"40000000-0000-4000-8000-{n:012d}",
            "browser receipt identity",
        )
        for name in ("request", "ticket", "correlation", "op", "result"):
            ident = control[name]
            require(uid(ident) and ident not in self.ids, "unique lifecycle")
            self.ids.add(ident)
        version = (1, 2, 3, 4, 1, 2)[CASES.index(case)]
        if version == 1:
            require(uid(control["thread"]) and control["thread"] not in self.ids, "new thread")
            self.ids.add(control["thread"])
            self.threads[n] = control["thread"]
        require(
            self.threads[n] == control["thread"]
            and control["version"] == version
            and control["expected"] == version - 1
            and control["attempt"] == 1
            and control["terminal"] == 1
            and control["effect"] == control["status"] == "succeeded"
            and all(control[k] is True for k in ("scoped", "dispatch_seen", "witness", "idempotent"))
            and all(integer(control[k]) for k in ("queue_ms", "service_ms")),
            "durable success",
        )
        if case == "T3":
            self.cohorts[n] = control["result"]
        require(
            control["cohort"] == (self.cohorts[n] if case == "T4" else None), "frozen cohort identity"
        )
        calls = control["transports"]
        if case == "simulation":
            require(
                [(v["n"], v["call"], v["status"], v["bound"]) for v in calls]
                == [(1, "health", "probe", True), (2, "analysis", "answered", True)],
                "single period request",
            )
            if self.runtime is None:
                self.runtime = calls[0]["runtime"]
            require(
                uid(self.runtime)
                and all(v["runtime"] == self.runtime for v in calls)
                and integer(calls[1]["elapsed_ms"]),
                "period runtime continuity",
            )
            target["generation_ms"] = calls[1]["elapsed_ms"]
        else:
            require(not calls, "deterministic route")
        route = PAIRED if self.paired else MOCK
        observed = spans(api, API) | spans(worker, WORKER | route if calls else WORKER)
        target.update(stages_ms=observed, warehouse_ms=observed["warehouse.execute"], verified=True)
