"""E09. Measure non-idle Windows time with two co-sampled PDH counters.

Independent of resource limits and clock checks. No localized names, WMI
sessions, external tools, remote counters or system settings are needed.
"""
import ctypes as ct
from time import monotonic_ns
from typing import NamedTuple

from . import bi_sample
from .gpu_kit import require

PATHS = (r"\Processor Information(_Total)\% Privileged Time",
         r"\Processor Information(_Total)\% User Time")
PERF_100NSEC_TIMER = 0x20510500


class Busy(NamedTuple):
    ms: int
    cpus: int
    ticks: int
    privileged: int
    user: int
    total: int
    free: int


class Raw(ct.Structure):
    _fields_ = [("status", ct.c_uint32), ("stamp", ct.c_uint32 * 2),
                ("value", ct.c_int64), ("clock", ct.c_int64), ("count", ct.c_uint32)]


def fields(sample):
    if isinstance(sample, Busy):
        return (sample.ms, sample.cpus, sample.ticks, sample.privileged + sample.user,
                sample.total, sample.free)
    return sample


def read():
    """Return raw rate numerators and one shared denominator. Close every query locally."""
    dll = ct.WinDLL("pdh.dll", winmode=0x00000800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
    handle = ct.c_void_p
    output = ct.POINTER(handle)

    def checked(name, types, *args):
        fn = getattr(dll, name)
        fn.argtypes = types
        fn.restype = ct.c_uint32
        require(fn(*args) == 0, "windows_counters_unavailable")

    query = handle()
    checked("PdhOpenQueryW", [ct.c_wchar_p, ct.c_size_t, output], None, 0, ct.byref(query))
    try:
        counters = []
        for path in PATHS:
            counter = handle()
            checked("PdhAddEnglishCounterW", [handle, ct.c_wchar_p, ct.c_size_t, output],
                    query, path, 0, ct.byref(counter))
            counters.append(counter)
        checked("PdhCollectQueryData", [handle], query)
        at = monotonic_ns() // 1_000_000
        readings = []
        for counter in counters:
            kind, raw = ct.c_uint32(), Raw()
            checked("PdhGetRawCounterValue", [handle, ct.POINTER(ct.c_uint32), ct.POINTER(Raw)],
                    counter, ct.byref(kind), ct.byref(raw))
            require(kind.value == PERF_100NSEC_TIMER and raw.status in (0, 1) and raw.count == 1,
                    "invalid_resource")
            readings.append((raw.value, raw.clock))
        return at, readings
    finally:
        checked("PdhCloseQuery", [handle], query)


def snapshot(previous=None):
    at, ((privileged, stamp), (user, other)) = read()
    _, cpus, _, _, total, free = bi_sample.host()
    require(0 < stamp == other and min(privileged, user) >= 0, "invalid_resource")
    # _Total is the average across processors. Restore the units used for interval weighting.
    row = Busy(at, cpus, stamp * cpus, privileged * cpus, user * cpus, total, free)
    return row, bi_sample.device(), monotonic_ns()
