"""Private aggregate output, local threshold edges and bounded eviction."""

import asyncio
import json
import os
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic_ns
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx

from apps.monitor import CAP, lookup, observe, receive, workload_report
from src.kestrel.http.contract import encode
from src.kestrel.http.routes import Problem, create_api
from src.kestrel.observations import WINDOW, Observations, summarize
from src.kestrel.telemetry import MAX_DURATION_MS


class Window(unittest.TestCase):
    def test_bound_identity_and_remove_unknown_tags(self):
        events = Observations()
        ident = uuid4()
        events.http(ident, "getThread", "ok", 200, monotonic_ns())
        events.http(uuid4(), "do-not-export", "denied", 403, monotonic_ns())
        events.http(ident, "getTurn", "untrusted", 666, monotonic_ns())
        events.queued(ident, 450)
        events.queued(ident, True)
        with events.worker(ident, "retrieve"):
            pass
        with self.assertRaises(PermissionError), events.worker(ident, "verify"):
            raise PermissionError("do-not-export")
        report = events.report(ident)
        self.assertEqual(report["outcomes"], {"ok": 3, "denied": 1})
        self.assertEqual(report["timings"]["queue"], dict(samples=1, p95_ms=450, max_ms=450))
        self.assertEqual(report["http"], {"getThread.2xx": 1})
        self.assertEqual(report["dropped"], 2)
        self.assertEqual(events.report(uuid4())["selected"], 0)
        all_events = events.report()
        self.assertEqual(all_events["http"]["other.4xx"], 1)
        safe = encode(all_events, CAP)
        for forbidden in [str(ident), "do-not-export", "untrusted", "correlation_id"]:
            self.assertNotIn(forbidden.encode(), safe)

    def test_concurrent_writers_and_explicit_eviction(self):
        events = Observations()
        events.queued(uuid4(), 10)
        with ThreadPoolExecutor(max_workers=8) as executor:
            list(executor.map(lambda _: events.queued(uuid4(), MAX_DURATION_MS + 10), range(3 * WINDOW)))
        summary = events.report()
        self.assertEqual(
            (summary["retained"], summary["evicted"], summary["dropped"]), (WINDOW, 2 * WINDOW + 1, 0)
        )
        self.assertEqual(summary["timings"]["queue"]["max_ms"], MAX_DURATION_MS)
        self.assertEqual(summarize(list(range(1, 21))), dict(samples=20, p95_ms=19, max_ms=20))

    def test_no_untrusted_trace_or_lookup(self):
        x = uuid4()
        self.assertEqual(lookup((str(x) + "\n").encode()), x)
        self.assertIsNone(lookup(b"summary\n"))
        for raw in (
            b"",
            b"summary",
            b"summary\nmore",
            (str(UUID(int=0)) + "\n").encode(),
            (str(x).upper() + "\n").encode(),
            b"x" * 400,
        ):
            with self.assertRaises(ValueError):
                lookup(raw)
        events = Observations()
        with self.assertRaises(ValueError):
            events.report(UUID(int=0))
        for forged in (dict(stage="secret"), dict(text="secret"), dict(outcome="secret")):
            msg = dict(correlation_id=str(x), stage="verify", outcome="ok", duration_ms=10)
            with self.assertRaises((TypeError, ValueError)):
                events.sink(json.dumps(msg | forged, separators=(",", ":")))
        self.assertEqual(events.report()["selected"], 0)

    def test_age_and_concurrency_thresholds(self):
        for counts, ages, alerts in (
            (dict(queued=15), dict(queued=4999), []),
            (dict(queued=16), {}, ["queue_pressure"]),
            (dict(queued=1), dict(queued=5000), ["queue_pressure"]),
            (dict(needs_input=1), dict(needs_input=200000), []),
            ({"running": 1, "model_issued": 1}, {"model_issued": 9000}, []),
            ({"reconciling": 1}, {}, ["reconcile"]),
            ({"reconciling": 1, "model_issued": 1}, {"model_issued": 9000}, ["reconcile"]),
            ({"reconciling": 1, "unknown": 1, "model_unknown": 1}, {}, ["reconcile"]),
            (
                {"reconciling": 1, "model_issued": 1},
                {"model_issued": 120000},
                ["reconcile", "operator_required"],
            ),
            (dict(unknown=1), dict(unknown=119999), ["reconcile"]),
            (dict(model_unknown=1), dict(model_unknown=120000), ["reconcile", "operator_required"]),
            (dict(dispatching=1), dict(dispatching=200000), ["operator_required"]),
            (dict(stale_lease=1), {}, ["lease_expired"]),
            (dict(inaccessible=1), {}, ["partial_scope"]),
        ):
            self.assertEqual(workload_report(Counter(counts), Counter(ages))["alerts"], alerts)


class Reader(unittest.IsolatedAsyncioTestCase):
    async def test_authorization_denied_cancelled_or_offline_stays_private(self):
        events = Observations()
        api = create_api(None, {}, tracer=events)
        async with httpx.AsyncClient(
            base_url="http://localhost", transport=httpx.ASGITransport(app=api)
        ) as http:
            response = await http.get("/v1/threads")
        self.assertEqual(response.status_code, 401)
        request = UUID(response.headers["x-request-id"])
        report = events.report(request)
        self.assertEqual(report["outcomes"], {"denied": 2})
        self.assertEqual(report["http"], {"listThreads.4xx": 1})
        self.assertEqual(set(report["timings"]), {"authorize", "accepted"})
        for error, label in [
            (asyncio.CancelledError(), "cancelled"),
            (Problem(503, "dependency_offline"), "error"),
        ]:
            ident = uuid4()
            with self.assertRaises(type(error)), events.authorizing(ident):
                raise error
            self.assertEqual(events.report(ident)["outcomes"], {label: 1})

    async def test_fragmentation_end_of_request_and_size_limit(self):
        x = uuid4()
        raw = str(x).encode() + b"\n"
        for content, more, expected in [
            (raw[:14], raw[14:], x),
            (b"summary", b"\n", None),
            (raw, b"\n", ValueError),
            (b"summary\n", raw, ValueError),
            (b"", b"x" * 128, ValueError),
        ]:
            reader = asyncio.StreamReader(limit=64)
            reader.feed_data(content)
            request = asyncio.create_task(receive(reader))
            await asyncio.sleep(0)
            self.assertFalse(request.done())
            reader.feed_data(more)
            reader.feed_eof()
            if expected is ValueError:
                with self.assertRaises(ValueError):
                    await request
            else:
                self.assertEqual(await request, expected)

    async def test_off_by_default_and_unknown_mode_rejected(self):
        for flag in ("off", "network"):
            with patch.dict(os.environ, KESTREL_OBSERVE=flag):
                if flag == "off":
                    async with observe("api", None, (), "mock") as sink:
                        self.assertIsNone(sink)
                else:
                    with self.assertRaises(ValueError):
                        async with observe("api", None, (), "mock"):
                            self.fail("unknown mode")

    async def test_snapshot_failure_is_redacted_and_readable_again(self):
        with (
            tempfile.TemporaryDirectory(dir="/tmp") as folder,
            patch.dict(os.environ, KESTREL_OBSERVE="local"),
            patch("apps.monitor.SOCKET", Path(folder) / "observer") as address,
            patch("apps.monitor.require_runtime"),
            patch("apps.monitor.same_user") as same_user,
            patch(
                "apps.monitor.workload", side_effect=[RuntimeError("forbidden"), {"alerts": []}]
            ) as snapshot,
        ):
            async with observe("worker", None, (), "mock") as events:
                self.assertEqual(address.stat().st_mode & 0o777, 0o600)
                events.queued(uuid4(), 100)

                async def query():
                    reader, writer = await asyncio.open_unix_connection(address)
                    writer.write(b"summary\n")
                    writer.write_eof()
                    try:
                        async with asyncio.timeout(2):
                            return await reader.read(CAP + 1)
                    except ConnectionResetError:
                        return b""
                    finally:
                        writer.close()

                same_user.side_effect = PermissionError
                self.assertEqual(await query(), b"")
                snapshot.assert_not_called()
                same_user.side_effect = None
                failed = await query()
                self.assertNotIn(b"forbidden", failed)
                self.assertEqual(json.loads(failed)["work"], {"alerts": ["snapshot_unavailable"]})
                later = json.loads(await query())
                self.assertEqual(later["work"], {"alerts": []})
                self.assertEqual(later["events"]["selected"], 1)
