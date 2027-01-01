"""Pair the Windows private fixture handler with an isolated MAC-R08-001 sequence on loopback."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import tempfile
from time import monotonic
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import fixture, gateway, loopback_client, private_endpoint as private, r08_probe


class Smoke(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.client = r08_probe.credentials()

    def setUp(self):
        self.key = str(uuid4())
        self.token = secrets.token_hex(32)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        if self.folder.is_relative_to(fixture.ROOT):
            self.fail("isolated_temp_required")
        for name in private.FILES:
            (self.folder / name).write_bytes(b"synthetic")
        self.settings = private.Settings("127.0.0.1", "127.0.0.1", 0, gateway.ServiceIdentity(self.token),
                                         datetime.now(timezone.utc) + timedelta(minutes=5), self.server)
        self.expected = private.stamp(self.folder)
        self.pair = private.Pairing(self.settings, self.folder, self.expected, monotonic() + 30)

    async def call(self, target, item=None, *, token=None, key=None, ready=False):
        data = None if item is None else fixture.request(item)
        reply = await loopback_client.exchange(target, self.client, token or self.token, data,
                                               key=key or self.key, ready=ready)
        if reply.status == 200:
            self.assertTrue(reply.echoed)
            if data is not None:
                fixture.verify(data, reply.body)
            else:
                self.assertEqual(fixture.decode(reply.body), gateway.Synthetic().health())
        return reply.status

    async def valid(self, target):
        self.assertEqual(await self.call(target), 200)
        for item in fixture.FIXTURES:
            self.assertEqual(await self.call(target, item), 200)

    async def test_authenticated_smoke_one_turn_and_denial_no_secret_or_ids(self):
        async with self.pair.loopback(self.server) as address:
            self.assertEqual(await self.call(address, token=secrets.token_hex(32)), 401)
            await self.valid(address)
        result = self.pair.report()
        self.assertTrue(result["clean"] and result["smoke_complete"] and result["same_correlation"])
        self.assertEqual((result["requests"], result["denied"], result["successes"]), (6, 1, 5))
        self.assertEqual((result["distinct_fixtures"], result["dispatches"]), (4, 4))
        for private_value in (self.key, self.token, "fixture:", "Authorization", "worker.test", "127.0.0.1"):
            self.assertNotIn(private_value, json.dumps(result))

    async def test_idle_or_no_health_never_counts_as_peer_evidence(self):
        self.assertFalse(self.pair.report()["smoke_complete"])
        async with self.pair.loopback(self.server) as address:
            self.assertEqual(await self.call(address, ready=True), 200)
            self.assertEqual(await self.call(address, "fixture:t4"), 503)
        result = self.pair.report()
        self.assertTrue(result["clean"])
        self.assertFalse(result["smoke_complete"])
        self.assertEqual(result["dispatches"], 0)

    async def test_retirement_while_collecting_final_observations_holds_complete_deliveries(self):
        async with self.pair.loopback(self.server) as address:
            await self.valid(address)
        original = self.pair.observations.report

        def withdraw(*args):
            result = original(*args)
            (self.folder / "stop").touch()
            return result

        with patch.object(self.pair.observations, "report", side_effect=withdraw):
            result = self.pair.report()
        self.assertFalse(result["smoke_complete"])
        self.assertTrue(result["withdrawn"])
        self.assertEqual((result["successes"], result["dispatches"], result["distinct_fixtures"]), (5, 4, 4))
        self.assertFalse(self.pair.report()["smoke_complete"])

    async def test_deadline_during_identity_read_holds_even_if_stamp_matches(self):
        def elapsed(_, *, model):
            self.assertIs(model, False)
            self.pair.end = monotonic() - 1
            return self.expected

        with patch.object(private, "stamp", side_effect=elapsed):
            self.assertFalse(self.pair.open())
        self.assertTrue(self.pair.withdrawn)

    async def test_withdrawal_during_final_write_cannot_complete_pairing(self):
        original = self.pair.send

        async def withdraw(writer, status, data, key):
            await original(writer, status, data, key)
            if self.pair.finished:
                (self.folder / "stop").touch()

        async with self.pair.loopback(self.server) as address, asyncio.timeout(5):
            with patch.object(self.pair, "send", withdraw):
                # The peer may already have the complete response. Never append a second status.
                await self.valid(address)
        report = self.pair.report()
        self.assertFalse(report["smoke_complete"])
        self.assertTrue(report["withdrawn"])
        self.assertEqual((report["successes"], report["dispatches"], report["distinct_fixtures"]), (4, 4, 4))
        self.assertEqual(self.pair.traces.export()[-1]["outcome"], "unavailable")
        self.assertEqual(self.pair.observations.report(self.pair)["failed_dispatch"], 1)

    async def test_successful_fixture_counts_cannot_mask_a_missing_service_observation(self):
        async with self.pair.loopback(self.server) as address:
            await self.valid(address)
        self.assertTrue(self.pair.report()["smoke_complete"])
        self.pair.observations.rows[-1].settled_ms = None
        result = self.pair.report()
        self.assertEqual(result["successes"], 5)
        self.assertFalse(result["smoke_complete"])

    async def test_ordered_replies_do_not_prove_serial_admission(self):
        # Hold health before its write. Let the first fixture try to start,
        # then complete health before returning any bytes from that attempt.
        entered, resume, next_reply, release = (asyncio.Event() for _ in range(4))
        original = self.pair.send

        async def delayed(writer, status, data, key):
            if not entered.is_set():
                entered.set()
                await resume.wait()
            elif not next_reply.is_set():
                next_reply.set()
                await release.wait()
            await original(writer, status, data, key)

        async with asyncio.timeout(5), self.pair.loopback(self.server) as address:
            with patch.object(self.pair, "send", delayed):
                async with asyncio.TaskGroup() as jobs:
                    first = jobs.create_task(self.call(address))
                    await entered.wait()
                    second = jobs.create_task(self.call(address, "fixture:t4"))
                    await next_reply.wait()
                    resume.set()
                    await first
                    release.set()
            # Complete the isolated counterexample on an implementation that
            # incorrectly accepts the premature request. Never resend a request.
            if second.result() == 200:
                for name in fixture.FIXTURES:
                    if name != "fixture:t4":
                        await self.call(address, name)
        report = self.pair.report()
        self.assertFalse(report["smoke_complete"])
        self.assertEqual((second.result(), report["dispatches"]), (503, 0))
        self.assertTrue(report["withdrawn"])

    async def test_early_arrival_cannot_be_hidden_by_delayed_processing(self):
        sending, arrived, drained = (asyncio.Event() for _ in range(3))
        send, execute = self.pair.send, self.pair.execute

        async def pending(writer, status, data, key):
            if not sending.is_set():
                sending.set()
                await arrived.wait()
            await send(writer, status, data, key)

        async def delayed(request, reader, deadline):
            if request.route.startswith("POST"):
                arrived.set()
                await drained.wait()
            return await execute(request, reader, deadline)

        async with asyncio.timeout(5), self.pair.loopback(self.server) as address:
            with patch.object(self.pair, "send", pending), patch.object(self.pair, "execute", delayed):
                async with asyncio.TaskGroup() as jobs:
                    health = jobs.create_task(self.call(address))
                    await sending.wait()
                    next_call = jobs.create_task(self.call(address, "fixture:t4"))
                    await health
                    drained.set()
        self.assertEqual((health.result(), next_call.result()), (200, 503))
        self.assertEqual(self.pair.observations.rows[0].last_arrival, 2)
        self.assertEqual(self.pair.report()["dispatches"], 0)

    async def test_unknown_send_cannot_authorize_another_dispatch(self):
        async def fail(*args):
            raise ConnectionAbortedError

        async with self.pair.loopback(self.server) as address:
            self.assertEqual(await self.call(address), 200)
            with patch.object(self.pair, "send", fail), self.assertRaises(loopback_client.Discard):
                await self.call(address, "fixture:t4")
            next_status = await self.call(address, "fixture:t5")
        report = self.pair.report()
        self.assertEqual((next_status, report["dispatches"]), (503, 1))
        self.assertTrue(report["withdrawn"])
        self.assertFalse(report["smoke_complete"])

    async def test_overlap_during_execution_retains_one_dispatch_without_advancing(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.pair.backend.prepare

        def delayed(payload):
            operation = original(payload)

            async def wait():
                entered.set()
                await release.wait()
                return await operation()

            return wait

        async with asyncio.timeout(5), self.pair.loopback(self.server) as address:
            self.assertEqual(await self.call(address), 200)
            with patch.object(self.pair.backend, "prepare", delayed):
                async with asyncio.TaskGroup() as jobs:
                    one = jobs.create_task(self.call(address, "fixture:t4"))
                    await entered.wait()
                    try:
                        two = await self.call(address, "fixture:t5")
                    finally:
                        release.set()
            self.assertEqual((one.result(), two), (503, 503))
        report = self.pair.report()
        self.assertEqual((report["dispatches"], report["successes"], self.pair.gate.finished), (1, 1, 1))
        self.assertTrue(report["withdrawn"] and report["clean"])
        self.assertFalse(report["smoke_complete"])

    async def test_prior_readiness_or_repeat_health_invalidates_the_trial(self):
        for ready in (True, False):
            with self.subTest(ready=ready):
                self.pair = private.Pairing(self.settings, self.folder, self.expected, monotonic() + 30)
                async with self.pair.loopback(self.server) as address:
                    self.assertEqual(await self.call(address, ready=ready), 200)
                    self.assertEqual(await self.call(address), 200)
                    self.assertEqual(await self.call(address, "fixture:t4"), 503)
                self.assertEqual(self.pair.report()["dispatches"], 0)
                self.assertTrue(self.pair.withdrawn)

    async def test_second_send_of_same_fixture_rejected_before_dispatch(self):
        async with self.pair.loopback(self.server) as address:
            self.assertEqual(await self.call(address), 200)
            self.assertEqual(await self.call(address, "fixture:t4"), 200)
            self.assertEqual(await self.call(address, "fixture:t4"), 503)
        result = self.pair.report()
        self.assertEqual((result["dispatches"], result["distinct_fixtures"]), (1, 1))
        self.assertFalse(result["smoke_complete"])

    async def test_one_turn_only_no_mixed_echo_or_extended_deadline(self):
        async with self.pair.loopback(self.server) as address:
            self.assertEqual(await self.call(address), 200)
            self.assertLessEqual(self.pair.end, monotonic() + 15)
            self.assertEqual(await self.call(address, "fixture:t5", key=str(uuid4())), 503)
            self.assertEqual(await self.call(address, "fixture:t4"), 503)
        self.assertTrue(self.pair.withdrawn)
        self.assertEqual(self.pair.report()["dispatches"], 0)

    async def test_window_ends_before_seventh_attempt(self):
        async with self.pair.loopback(self.server) as address:
            for _ in range(6):
                self.assertEqual(await self.call(address), 200)
            self.assertEqual(await self.call(address, "fixture:t5"), 503)
        self.assertTrue(self.pair.withdrawn)
        self.assertEqual(self.pair.report()["dispatches"], 0)

    async def test_withdrawn_store_after_admission_suppresses_visible_response(self):
        original = self.pair.backend.prepare

        def prepare(payload):
            operation = original(payload)

            async def change():
                result = await operation()
                (self.folder / "stop").touch()
                return result

            return change

        with patch.object(self.pair.backend, "prepare", prepare):
            async with self.pair.loopback(self.server) as address:
                self.assertEqual(await self.call(address), 200)
                self.assertEqual(await self.call(address, "fixture:t4"), 503)
                (self.folder / "stop").unlink()
                self.assertEqual(await self.call(address, "fixture:lookup"), 503)
        report = self.pair.report()
        self.assertFalse(report["smoke_complete"])
        self.assertEqual((report["successes"], report["dispatches"]), (1, 1))

    async def test_credential_change_clock_and_file_drift_withdraw_pending_route(self):
        self.assertTrue(self.pair.open())
        self.pair.identity.rotate(secrets.token_hex(32))
        self.assertFalse(self.pair.open())
        for item in private.FILES:
            pair = private.Pairing(self.settings, self.folder, private.stamp(self.folder), monotonic() + 30)
            self.assertTrue(pair.open())
            (self.folder / item).write_bytes(b"changed")
            self.assertFalse(pair.open())
        expired = private.Pairing(self.settings, self.folder, private.stamp(self.folder), monotonic() - 1)
        self.assertFalse(expired.open())

    async def test_restored_timestamp_cannot_keep_an_admitted_response_visible(self):
        original = self.pair.backend.prepare
        path = self.folder / private.FILES[1]

        def prepare(payload):
            operation = original(payload)

            async def rotate():
                result = await operation()
                info = path.stat()
                path.write_bytes(b"withdrawn")
                os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
                return result

            return rotate

        with patch.object(self.pair.backend, "prepare", prepare):
            async with self.pair.loopback(self.server) as address:
                self.assertEqual(await self.call(address), 200)
                self.assertEqual(await self.call(address, "fixture:t4"), 503)
                self.assertEqual(await self.call(address, "fixture:t5"), 503)
        report = self.pair.report()
        self.assertFalse(report["smoke_complete"])
        self.assertTrue(report["withdrawn"] and report["clean"])
        self.assertEqual((report["successes"], report["dispatches"]), (1, 1))

    async def test_private_runner_stops_after_complete_smoke_on_loopback(self):
        listening = asyncio.get_running_loop().create_future()
        start = asyncio.start_server

        async def local_only(handler, host, port, **kwargs):
            self.assertEqual((host, port), ("127.0.0.1", 0))
            server = await start(handler, host, port, **kwargs)
            listening.set_result(server.sockets[0].getsockname()[:2])
            return server

        with (patch.object(private.pilot_gates, "check") as gate,
              patch.object(private, "configured", return_value=(self.settings, self.folder, self.expected)),
              patch.object(asyncio, "start_server", local_only)):
            async with asyncio.timeout(4), asyncio.TaskGroup() as group:
                service = group.create_task(private.serve(30))
                await self.valid(await listening)
            result = service.result()
        gate.assert_called_once_with("R08")
        self.assertTrue(result["smoke_complete"])
        self.assertEqual(result["requests"], 5)

    def test_empty_window_held_by_cli_even_after_clean_shutdown(self):
        with (patch("sys.argv", ["private_endpoint", "--serve-seconds", "1"]),
              patch.object(private.runtime_log, "measure"),
              patch.object(private, "serve", return_value=self.pair.report()) as run,
              patch("builtins.print")):
            with self.assertRaisesRegex(ValueError, "incomplete_smoke"):
                private.main()
            run.assert_awaited_once_with(1)
