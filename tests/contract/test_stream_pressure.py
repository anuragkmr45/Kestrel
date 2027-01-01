"""K36. A burst on one owner's turn should not stampede the shared control pool."""

import asyncio
import unittest
from unittest.mock import patch

from src.kestrel.control.stream import Streams
from src.kestrel.http.routes import Problem


class StreamPressure(unittest.IsolatedAsyncioTestCase):
    async def test_quiet_and_busy_subscriptions_have_bounded_wait(self):
        streams = Streams(None)
        signal = asyncio.Event()
        signal.set()
        streams.watching.add(signal)
        with patch("src.kestrel.control.stream.asyncio.sleep") as wait:
            await streams.wait_for_progress(signal)
            wait.assert_not_awaited()
            streams.watching.update(asyncio.Event() for _ in range(19))
            await streams.wait_for_progress(signal)
            wait.assert_awaited_once()
            self.assertGreater(wait.await_args.args[0], 0)
            self.assertLessEqual(wait.await_args.args[0], 0.20)
        streams.heartbeat = 0.015
        signal.clear()
        with self.assertRaises(TimeoutError):
            await streams.wait_for_progress(signal)

    async def test_replay_does_not_wait_or_buffer_after_revocation(self):
        streams = Streams(None)
        streams.watching.update(asyncio.Event() for _ in range(18))
        data = [{"event_id": 1}, {"event_id": 2}]
        with (
            patch.object(
                streams,
                "read",
                side_effect=[([data[0]], False), ([data[1]], False), Problem(403, "action_denied")],
            ) as read,
            patch.object(streams, "wait_for_progress") as wait,
        ):
            stream = streams._stream(None, 0)
            self.assertEqual(await anext(stream), data[0])
            self.assertEqual(read.call_count, 1)
            self.assertEqual(await anext(stream), data[1])
            self.assertEqual(read.call_count, 2)
            with self.assertRaises(StopAsyncIteration):
                await anext(stream)
            self.assertEqual([c.args[1] for c in read.call_args_list], [0, 1, 2])
            wait.assert_not_awaited()
        self.assertEqual(len(streams.watching), 18)

    async def test_repeated_wakes_during_delay_read_ledger_once(self):
        streams = Streams(None)
        streams.watching.update(asyncio.Event() for _ in range(3))
        gate = asyncio.Event()
        draining = asyncio.Event()

        async def wait(_):
            draining.set()
            await gate.wait()

        streams.listener = asyncio.create_task(asyncio.Event().wait())
        self.addCleanup(streams.listener.cancel)
        with (
            patch.object(streams, "read", side_effect=[([], False), ([{"event_id": 1}], True)]) as read,
            patch("src.kestrel.control.stream.asyncio.sleep", side_effect=wait) as delay,
        ):
            stream = streams._stream(None, 0)
            task = asyncio.create_task(anext(stream))
            loop = asyncio.get_running_loop()
            async with asyncio.timeout(2):
                while not draining.is_set():
                    streams.wake()
                    yielded = loop.create_future()
                    loop.call_later(0.002, yielded.set_result, None)
                    await yielded
                for _ in range(100):
                    streams.wake()
                gate.set()
                self.assertEqual(await task, {"event_id": 1})
                with self.assertRaises(StopAsyncIteration):
                    await anext(stream)
            delay.assert_awaited_once()
            self.assertEqual(read.call_count, 2)
            self.assertEqual(len(streams.watching), 3)
