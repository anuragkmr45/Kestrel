"""Synthetic kernel observations and the worker start boundary. No network or devices."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from deploy.windows import guest_isolation as isolate, resident, runtime_worker as worker


class GuestIsolation(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, name, text):
        (self.root / name).write_bytes(text.encode("ascii"))

    def test_non_root_filters_and_all_capability_sets_are_required(self):
        status = [["Uid:"] + ["65534"] * 4, ["Gid:"] + ["65534"] * 4, ["NoNewPrivs:", "1"], ["Seccomp:", "2"]]
        status.extend([[name + ":", "0" * 16] for name in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")])
        isolate.privileges(status)
        for i, entry in enumerate(status):
            rest = status[:i] + status[i + 1:]
            for change in ([], [entry, entry], [[*entry[:-1], "0" if i < 4 else "0000000000000001"]]):
                with self.subTest(key=entry[0], mutation=change), self.assertRaisesRegex(ValueError, "worker_isolation"):
                    isolate.privileges(rest + change)

    def test_cgroup_v2_exact_cpu_and_pid_limits(self):
        self.write("cpu.max", "600000 100000\n")
        self.write("pids.max", "384\n")
        isolate.limits(self.root)
        for value in ("max 100000", "600001 100000", "600000 0", "0 0", "600000 100000 2", "1" * 66000):
            self.write("cpu.max", value)
            with self.subTest(cpu=value[:16]), self.assertRaises(ValueError):
                isolate.limits(self.root)
        self.write("cpu.max", "60000 10000")
        for value in ("max", "385", "0", "384\n384"):
            self.write("pids.max", value)
            with self.assertRaises(ValueError):
                isolate.limits(self.root)

    def net(self, ipv6):
        self.write("route", "Iface Destination Gateway\n")
        for family in ("", "6") if ipv6 else ("",):
            for proto in ("tcp", "udp", "raw"):
                self.write(proto + family, "  sl  local_address\n")
        if ipv6:
            self.write("if_inet6", "0" * 31 + "1 01 80 10 80 lo\n")
            zero = "0" * 32
            self.write("ipv6_route", f"{zero} 00 {zero} 00 {zero} ffffffff 0 0 00200200 lo\n"
                       + f"{zero[:-1]}1 80 {zero} 00 {zero} 0 0 0 80200001 lo\n")
        isolate.network(self.root, [(1, "lo")])

    def test_routes_and_interfaces_are_observed_without_outbound_connections(self):
        with patch("socket.socket", side_effect=AssertionError("network contact")):
            self.net(False)
            self.net(True)
            for interfaces in ([], [(1, "lo"), (2, "eth0")], [(1, "other")]):
                with self.assertRaises(ValueError):
                    isolate.network(self.root, interfaces)
            text = (self.root / "ipv6_route").read_text()
            self.write("route", "Iface Destination Gateway\neth0 0 0\n")
            with self.assertRaises(ValueError):
                isolate.network(self.root, [(1, "lo")])
            self.write("route", "Iface Destination Gateway\n")
            for bad in ("bad fields\n", text.replace("00200200", "00000001"),
                        text.replace("80200001 lo", "80200001 eth0"), text.replace(" 80 ", " 7f ")):
                self.write("ipv6_route", bad)
                with self.assertRaises(ValueError):
                    isolate.network(self.root, [(1, "lo")])

    def test_open_ip_endpoints_and_unreadable_evidence_stop_preflight(self):
        self.net(True)
        for proto in ("tcp", "tcp6", "udp", "udp6", "raw", "raw6"):
            for bad in ("", "sl local_address\n 0: endpoint\n"):
                self.write(proto, bad)
                with self.subTest(proto=proto), self.assertRaises(ValueError):
                    isolate.network(self.root, [(1, "lo")])
            self.write(proto, "sl local_address\n")
        (self.root / "if_inet6").unlink()
        with self.assertRaises(ValueError):
            isolate.network(self.root, [(1, "lo")])

    def test_read_only_mounts_tmpfs_role_and_cache_policy(self):
        sizes = {"/tmp": 1024, "/run/kestrel-cache": 128, "/run/kestrel-data": 384, "/run/kestrel-health": 1}
        mounts = {key: SimpleNamespace(f_flag=1) for key in ("/", "/work", "/models/selected")}
        mounts.update({key: SimpleNamespace(f_flag=6 if key.endswith("cache") else 14,
                                            f_frsize=4096, f_blocks=n * 256) for key, n in sizes.items()})
        owner = SimpleNamespace(st_uid=65534, st_gid=65534, st_mode=0o700)
        with patch.object(isolate, "os", ST_RDONLY=1, ST_NOSUID=2, ST_NODEV=4, ST_NOEXEC=8,
                          environ={"KESTREL_HEALTH": "1"}) as system, patch.object(isolate, "Path") as path:
            path.return_value.resolve.return_value = path.return_value
            path.return_value.is_dir.return_value = True
            system.path.lexists.return_value = False
            system.statvfs.side_effect = mounts.__getitem__
            system.stat.return_value = owner
            isolate.mounts()
            for name, fs in mounts.items():
                for flag in ((1,) if name not in sizes else (1, 2, 4, 8)):
                    with patch.object(fs, "f_flag", fs.f_flag ^ flag), self.assertRaises(ValueError):
                        isolate.mounts()
            for obj, attr, bad in ((owner, "st_gid", 0), (owner, "st_mode", 0o755),
                                   (mounts["/tmp"], "f_blocks", 1), (system.path.lexists, "return_value", True)):
                with patch.object(obj, attr, bad), self.assertRaises(ValueError):
                    isolate.mounts()

    def test_isolation_failure_precedes_first_device_or_model_access(self):
        self.assertIn("guest_isolation", resident.MODULES)
        with (patch.object(worker, "check_telemetry"), patch.object(isolate, "verify", side_effect=ValueError("held")),
              patch.object(worker, "Path", side_effect=AssertionError("device probe")),
              patch.object(worker.stage_model, "verify_file", side_effect=AssertionError("model read"))):
            budget = Mock()
            with self.assertRaisesRegex(ValueError, "held"):
                worker.load(budget)
            budget.sample.assert_not_called()
