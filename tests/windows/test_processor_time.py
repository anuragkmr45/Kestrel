"""I06/E09 production sampling controls. No counter installation or live GPU needed."""
import asyncio
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import Mock, patch

from deploy.windows import metrics as m, processor_time as pt


DEVICE = (20475, 18000, 27)
BASE = pt.Busy(1000, 4, 40000000, 5000000, 9000000, 8 * 2**30, 5 * 2**30)
NEXT = pt.Busy(2000, 4, 80000000, 9000000, 15000000, 8 * 2**30, 5 * 2**30)


class Meter(TestCase):
    def test_two_direct_time_counters_and_common_timestamp(self):
        host = (2001, 4, 190000000, 160000000, BASE.total, BASE.free)
        with (patch.object(pt.bi_sample, "host", return_value=host),
              patch.object(pt.bi_sample, "device", return_value=DEVICE),
              patch.object(pt, "read", return_value=(2000, [(2250000, 20000000), (3750000, 20000000)]))):
            self.assertEqual(pt.snapshot()[0], NEXT)
        self.assertEqual(m.counter_delta(BASE, NEXT), (40000000, 30000000, 1000, True))
        p = m.ResourcePeaks()
        p.add(BASE, DEVICE, 1)
        p.add(NEXT, DEVICE, 1000000001)
        self.assertEqual(p.public()["peak_cpu_pct"], 25)
        self.assertEqual(p.peak_ram, 3 * 2**30)
        for counters in ([(1, 9), (1, 10)], [(1, 0), (1, 0)], [(1, 9), (-1, 9)]):
            with (patch.object(pt.bi_sample, "host", return_value=host),
                  patch.object(pt, "read", return_value=(1, counters)), self.assertRaises(ValueError)):
                pt.snapshot()

    def test_rate_counter_type_status_and_query_closure(self):
        for kind, status, count, ok in ((pt.PERF_100NSEC_TIMER, 0, 1, True),
                                        (pt.PERF_100NSEC_TIMER, 1, 1, True),
                                        (pt.PERF_100NSEC_TIMER, 2, 1, False),
                                        (pt.PERF_100NSEC_TIMER, 0, 2, False),
                                        (0x21510500, 1, 1, False)):
            dll = Mock()
            for name in ("PdhOpenQueryW", "PdhAddEnglishCounterW", "PdhCollectQueryData", "PdhCloseQuery"):
                getattr(dll, name).return_value = 0

            def read(_, type_ptr, raw_ptr):
                type_ptr._obj.value = kind
                data = raw_ptr._obj
                data.status, data.value, data.clock, data.count = status, 7, 99, count
                return 0

            dll.PdhGetRawCounterValue.side_effect = read
            with patch.object(pt.ct, "WinDLL", create=True, return_value=dll) as library:
                if ok:
                    self.assertEqual(pt.read()[1], [(7, 99), (7, 99)])
                else:
                    with self.assertRaisesRegex(ValueError, "invalid_resource"):
                        pt.read()
                library.assert_called_once_with("pdh.dll", winmode=0x800)
                dll.PdhCloseQuery.assert_called_once()
        dll.PdhCollectQueryData.return_value = 1
        with (patch.object(pt.ct, "WinDLL", create=True, return_value=dll),
              self.assertRaisesRegex(ValueError, "windows_counters_unavailable")):
            pt.read()
        self.assertEqual(dll.PdhCloseQuery.call_count, 2)

    def test_no_clock_substitution_clamping_or_counter_regression(self):
        for mutated in (NEXT._replace(privileged=4000000), NEXT._replace(user=8000000),
                        NEXT._replace(user=60000000), NEXT._replace(ms=2051), NEXT._replace(cpus=2),
                        NEXT._replace(total=BASE.total + 1), pt.fields(NEXT)):
            p = m.ResourcePeaks()
            p.add(BASE, DEVICE, 1)
            with self.assertRaisesRegex(ValueError, "invalid_sample_delta"):
                p.add(mutated, DEVICE, 1000000001)
            self.assertEqual(p.samples, 1)
        p = m.ResourcePeaks()
        p.add(BASE, DEVICE, 1)
        p.add(NEXT._replace(free=m.RAM_FLOOR - 1), DEVICE, 1000000001)
        self.assertTrue(p.pressure)
        q = m.ResourcePeaks()
        q.add(BASE, (20475, m.VRAM_FLOOR_MIB - 1, 97), 1)
        self.assertTrue(q.pressure)


class Interactive(IsolatedAsyncioTestCase):
    async def test_no_fast_poll_or_quiet_fallback_when_provider_is_unavailable(self):
        for interval in (0.25, 0.99, 1.1):
            with self.assertRaisesRegex(ValueError, "sampling_interval"):
                async with m.monitor(required=True, interval=interval, interactive=True):
                    self.fail()
        with (patch.object(m.os, "name", "nt"), patch.object(m, "snapshot") as ordinary,
              patch.object(pt, "snapshot", side_effect=ValueError("windows_counters_unavailable"))):
            held = asyncio.Event()
            with self.assertRaisesRegex(ValueError, "windows_counters_unavailable"):
                async with m.monitor(required=True, interval=1, interactive=True, active=held.set):
                    self.fail()
            self.assertTrue(held.is_set())
            ordinary.assert_not_called()
