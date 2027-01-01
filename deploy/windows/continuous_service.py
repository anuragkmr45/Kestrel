"""One supervised I06 service on the dedicated operator channel. No public entry point."""
import asyncio
from contextlib import contextmanager
import ctypes
import os
from time import monotonic

from . import (continuous_control as control, continuous_endpoint as endpoint, metrics, model_service,
               resident, worker_pipe)
from .gpu_kit import require


@contextmanager
def keep_awake():
    """One thread-scoped system request. Do not touch the display, power plan or user controls."""
    require(os.name == "nt", "windows_required")
    set_state = ctypes.windll.kernel32.SetThreadExecutionState
    set_state.argtypes = [ctypes.c_uint]
    set_state.restype = ctypes.c_uint
    prior = set_state(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
    require(prior, "power_request")
    try:
        yield
    finally:
        require(set_state(0x80000000), "power_release")


class Broker:
    def __init__(self, lease, credentials, backend, peaks, *, permit, notify):
        self.lease, self.credentials, self.backend, self.peaks = lease, credentials, backend, peaks
        self.permit, self.notify = permit, notify
        self.journal = endpoint.Journal(credentials.folder, lease)
        self.listener = self.bound = None

    def idle(self):
        return self.listener is None or self.listener.idle()

    def verify(self):
        if not self.permit():
            self.lease.stop("withdrawn")
        self.lease.check()
        model_service.healthy(self.backend, self.peaks)
        require(not self.backend.stats_dropped and (self.listener is None or self.listener.gate.ready),
                "worker_held")

    async def close_epoch(self):
        bound, self.bound = self.bound, None
        if bound is not None:
            await bound.__aexit__(None, None, None)
        self.listener = None

    async def issue(self, bundle):
        # The peer pauses application admission first. No prior TLS sessions
        # survive the swap. Health traffic over the local pipe stays independent.
        await self.close_epoch()
        self.verify()
        cutoff = self.lease.end if self.lease.start is not None else self.lease.wall() + 900
        settings = await asyncio.to_thread(self.credentials.load, bundle, cutoff)
        self.verify()
        reply = self.lease.online(settings.expires_at.timestamp())
        listener = endpoint.Listener(settings, self.backend, self.peaks, self.journal)
        bound = listener._listen(settings.tls, settings.address, settings.port, settings.source)
        actual = await bound.__aenter__()
        self.bound, self.listener = bound, listener
        require(actual == (settings.address, settings.port), "bind_changed")
        self.verify()
        self.notify("online", self.lease)
        return reply

    async def handle(self, raw):
        msg = control.frame(raw)
        self.verify()
        reply = self.lease.receive(msg, self.idle())
        if reply is None:
            async with asyncio.timeout(45):
                return await self.issue(msg["bundle"])
        if reply["op"] == "active":
            self.journal.event("cbegin", self.lease.run_id, start=reply["start"], end=reply["end"],
                               successes=self.lease.successes, vram_mib=self.peaks.peak_vram)
            self.notify("active", self.lease)
            self.verify()
        return reply

    async def channel(self, reader, writer):
        async def send(message):
            async with asyncio.timeout(5):
                writer.write(control.encode(message))
                await writer.drain()

        await send(self.lease.open(self.credentials.csr))
        while self.lease.reason is None:
            raw = await reader.readline()
            if not raw:
                self.lease.stop("control_lost")
                return
            response = await self.handle(raw)
            await send(response)

    async def watchdog(self):
        while True:
            self.verify()
            await asyncio.sleep(0.2)

    async def run(self, reader, writer):
        work = [asyncio.create_task(self.channel(reader, writer)), asyncio.create_task(self.watchdog())]
        try:
            done, _ = await asyncio.wait(work, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if self.lease.reason not in {"control_lost", "revoked", "expired", "withdrawn"}:
                    task.result()
        finally:
            self.lease.stop("control_failure")
            for task in work:
                task.cancel()
            await asyncio.gather(*work, return_exceptions=True)
            await self.close_epoch()

    async def exchange(self, command):
        require(type(command) is tuple and command[-1] == "continuous-run", "operator_only")
        child = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=control.MAX_LINE)
        try:
            await self.run(child.stdout, child.stdin)
        except ValueError:
            # Watchdog deadlines also withdraw authority. Preserve other errors.
            if self.lease.reason not in {"expired", "revoked", "withdrawn"}:
                raise
        finally:
            child.stdin.close()
            try:
                await asyncio.wait_for(child.wait(), 5)
            except TimeoutError:
                if child.returncode is None:
                    child.kill()
                await asyncio.wait_for(child.wait(), 5)


async def keep_worker(backend, watch, peaks, valid):
    """Do not let an idle browser change residency. Do fail closed on lost supervision."""
    check_due = 0
    while True:
        require(valid() and not watch.held, "operator_withdrawal")
        if monotonic() >= check_due:
            await backend.check()
            model_service.healthy(backend, peaks)
            check_due = monotonic() + 4
        await asyncio.sleep(0.4)


async def run(operator):
    """The private host adapter owns endpoint, ACL, SSH, revocation and firewall receipts."""
    watch = model_service.Watch()
    with keep_awake():
        try:
            async with metrics.monitor(required=True, active=watch.withdraw, interval=1.0, interactive=True) as peaks:
                async with resident.resident(watch, dynamic=True) as backend:
                    require(type(backend) is worker_pipe.Interactive and not backend.stats and not watch.held,
                            "fresh_dynamic_worker")
                    try:
                        keeper = asyncio.create_task(keep_worker(backend, watch, peaks, operator.valid))
                        work = asyncio.create_task(operator.supervise(backend, peaks))
                        try:
                            done, _ = await asyncio.wait((keeper, work), return_when=asyncio.FIRST_COMPLETED)
                            for task in done:
                                task.result()
                        finally:
                            work.cancel()
                            keeper.cancel()
                            await asyncio.gather(work, keeper, return_exceptions=True)
                    finally:
                        operator.withdraw()
                watch.worker = None
        finally:
            operator.withdraw()
