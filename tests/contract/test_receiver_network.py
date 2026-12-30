"""K35. Reject bridge drift or nonlocal calls without making a network request."""

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts.validation.compose_received import BOARDS, bridge, network_snapshot, sockets


class ReceiverNetwork(TestCase):
    def test_every_backend_must_be_healthy_with_networking_disabled(self):
        web = [
            "gateway",
            "web",
            "healthy",
            "project_ingress",
            {"3080/tcp": [{"HostIp": "127.0.0.1", "HostPort": "3100"}]},
            {"project_ingress": {}},
        ]
        rows = [
            web,
            *[[name, name, "healthy", "none", {}, {"none": {}}] for name in sorted(BOARDS - {"web"})],
        ]
        trial = SimpleNamespace(
            name="project",
            env={"KESTREL_WEB_PORT": "3100"},
            compose=Mock(return_value=SimpleNamespace(stdout="\n".join(r[0] for r in rows).encode())),
        )
        for index, field, wrong in (
            (1, 1, "web"),
            (1, 2, "starting"),
            (1, 3, "bridge"),
            (1, 4, {"9999/tcp": [{}]}),
            (1, 5, {"other": {}}),
            (0, 4, {"3080/tcp": [{"HostIp": "0.0.0.0", "HostPort": "3100"}]}),
            (0, 5, {"project_ingress": {}, "other": {}}),
        ):
            changed = deepcopy(rows)
            changed[index][field] = wrong
            raw = b"\n".join(json.dumps(r).encode() for r in changed)
            with (
                self.subTest(index=index, field=field),
                patch(
                    "scripts.validation.compose_received.docker",
                    return_value=SimpleNamespace(stdout=raw),
                ) as inspect,
                self.assertRaises(ValueError),
            ):
                network_snapshot(trial)
            inspect.assert_called_once()

    def test_only_the_private_gateway_is_attached(self):
        base = {
            "Driver": "bridge",
            "EnableIPv6": False,
            "Containers": {"web": {}},
            "Labels": {
                "com.docker.compose.project": "project",
                "com.docker.compose.network": "ingress",
            },
            "Options": {
                "com.docker.network.bridge.enable_ip_masquerade": "false",
                "com.docker.network.bridge.enable_icc": "false",
                "com.docker.network.bridge.host_binding_ipv4": "127.0.0.1",
            },
        }
        bridge(base, "project", "web")
        for field, value in (
            ("Driver", "host"),
            ("EnableIPv6", True),
            ("Containers", {"web": {}, "extra": {}}),
            ("Containers", {"other": {}}),
        ):
            with self.assertRaises(ValueError):
                bridge(base | {field: value}, "project", "web")
        for group in ("Labels", "Options"):
            for field in base[group]:
                changed = deepcopy(base)
                changed[group][field] = "unexpected"
                with self.subTest(field=field), self.assertRaises(ValueError):
                    bridge(changed, "project", "web")

    def test_only_inbound_or_loopback_sockets_are_expected(self):
        listener = ["tcp", "00000000:0C08", "00000000:0000", "0A"]
        accepted = ["tcp", "0200000A:0C08", "0100000A:D000", "01"]
        health = ["tcp", "0100007F:D000", "0100007F:0C08", "06"]
        local_dns = ["udp", "0B00007F:D000", "00000000:0000", "07"]
        sockets([listener, accepted, health, local_dns])
        for bad in (
            listener,
            ["tcp", "0200000A:D000", "0100000A:01BB", "01"],
            [*accepted[:3], "02"],
            [*accepted[:3], "xx"],
            ["tcp", "0100007F:D000", "0100000A:01BB", "01"],
            ["udp", "0200000A:0C08", "0100000A:0035", "07"],
            ["tcp6", *accepted[1:]],
            ["udp6", *accepted[1:]],
            ["tcp", "invalid", "0100000A:01BB", "01"],
        ):
            with self.assertRaises(ValueError):
                sockets([listener, bad])
        for rows in ([], [accepted], [listener] + [health] * 512):
            with self.assertRaises(ValueError):
                sockets(rows)

    def test_brief_egress_is_not_hidden_between_snapshots(self):
        from dataclasses import replace

        from scripts.validation.gateway_window import Window, compare

        start = Window("same", "boot", ("a", "b", "c"), 8, (14, 19, 0, 0, 0, 0, 0, 0, 0, 0, 0))
        end = Window("same", "boot", ("b", "c", "d", "e", "f"), 8, (17, 25, 0, 0, 0, 0, 0, 0, 0, 0, 0))
        self.assertEqual(compare(start, end), (3, 3))
        for mutation in (
            {"gateway": "replacement"},
            {"started": "later"},
            {"namespace": 9},
            {"health": ("b", "c", "d", "e")},
            {"health": ("x", "c", "d", "e", "f")},
            {"health": ("d", "e", "f")},
            {"counters": (17, 22, 0, 0, 0, 0, 0, 0, 0, 0, 0)},
        ):
            with self.assertRaises(ValueError):
                compare(start, replace(end, **mutation))
        for i in (0, 2, 3, 4, 5, 6, 7, 8, 9, 10):
            values = list(end.counters)
            values[i] += 1
            with self.assertRaises(ValueError):
                compare(start, replace(end, counters=tuple(values)))
