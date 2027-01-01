"""R08 Windows policy evidence. No credentials, real identities, ACL edits or listener."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import fixture, identity_store as store, private_endpoint as endpoint

USER = "S-1-5-21-1-2-3-1001"
SDDL = "O:" + USER + "G:SYD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;" + USER + ")"


def address(n):
    return ".".join(map(str, (10, 1, 2, n)))


class WindowsStore(unittest.TestCase):
    def test_only_expected_effective_grants_and_protected_parent(self):
        store.check_sddl(SDDL, USER, directory=True)
        file_acl = SDDL.replace("D:P", "D:AI").replace("OICI", "ID")
        store.check_sddl(file_acl, USER, directory=False)
        for wrong in (file_acl, SDDL + "(A;ID;FR;;;WD)", SDDL + "(A;ID;FA;;;S-1-5-21-1-2-3-1234)",
                      SDDL.replace("O:" + USER, "O:WD"), SDDL.replace("OICI", "IO"),
                      SDDL.replace("(A;", "(XA;"), SDDL.split("(")[0], "O:BAG:SYD:NO_ACCESS_CONTROL",
                      SDDL.replace(";FA;;;", ";FA;object;;"), SDDL + "()"):
            with self.subTest(bad=wrong), self.assertRaises(ValueError):
                store.check_sddl(wrong, USER, directory=True)

    def test_one_private_interface_only(self):
        selected = [{"IPAddress": address(2), "InterfaceIndex": 1}]
        for category in (1, 2):
            store.check_route(address(2), selected, [{"InterfaceIndex": 1, "NetworkCategory": category}])
        for category in (0, True, 1.0, "Private", 3, None):
            with self.assertRaisesRegex(ValueError, "private_profile"):
                store.check_route(address(2), selected, [{"InterfaceIndex": 1, "NetworkCategory": category}])
        trusted = [{"InterfaceIndex": 1, "NetworkCategory": 1}]
        for records, profiles in (([], trusted), (selected * 2, trusted), (selected, trusted * 2), (selected, [])):
            with self.assertRaises(ValueError):
                store.check_route(address(2), records, profiles)
        for data in ("{}", "[]", '{"InterfaceIndex":true}', '{"InterfaceIndex":0}', "null"):
            with self.assertRaises(ValueError):
                store.records(data)
        self.assertEqual(store.records('{"InterfaceIndex":1}'), [{"InterfaceIndex": 1}])

    def test_fixed_cmdlets_only_no_script_or_dynamic_command_text(self):
        fake = "untrusted path"
        with patch.object(store.windows_probe, "run", return_value="O:BA") as read:
            store.query(store.ACL, fake)
            self.assertEqual(read.call_args.args[-1], store.ACL)
            self.assertNotIn(fake, read.call_args.args)
            self.assertNotIn("-File", read.call_args.args)
            self.assertEqual(read.call_args.kwargs["env"]["KESTREL_ACL_TARGET"], fake)
            for cmd, path in (("unknown", fake), (store.PROFILES, fake), (store.ACL, None)):
                with self.assertRaises(ValueError):
                    store.query(cmd, path)
            read.assert_called_once()

    def test_network_and_store_are_checked_before_secret_is_opened(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td).resolve()
            for name in store.FILES:
                (folder / name).write_bytes(b"not valid material")
            config = dict(protocol="MAC-R08-001", enabled=True, address=address(2),
                          source=address(3), port=43181, worker=endpoint.WORKER)
            (folder / "endpoint.json").write_bytes(fixture.encode(config))
            with (patch.object(store, "verify", return_value=folder),
                  patch.object(store, "network", side_effect=ValueError("public")) as network,
                  patch.object(endpoint, "server_material") as tls):
                with self.assertRaisesRegex(ValueError, "public"):
                    endpoint.configured()
                (folder / "endpoint.json").write_bytes(fixture.encode(dict(config, enabled=False)))
                with self.assertRaisesRegex(ValueError, "disabled"):
                    endpoint.configured()
                network.assert_called_once_with(address(2))
                tls.assert_not_called()

    def test_inventory_returns_only_counts_and_flags(self):
        with (tempfile.TemporaryDirectory() as td,
              patch.object(store, "directory", return_value=(Path(td), USER)),
              patch.object(store, "query", side_effect=[
                  '{"InterfaceIndex":1,"NetworkCategory":1}',
                  fixture.encode(dict(InterfaceIndex=1, IPAddress=address(2))).decode(),
              ])):
            (Path(td) / "identity.json").write_bytes(b"private")
            with patch.object(Path, "read_bytes", side_effect=AssertionError("opened identity")):
                result = store.inventory()
            self.assertEqual(result, dict(directory_checked=True, files_present=1, files_required=5,
                                          private_address_candidates=1, stop_marker=False,
                                          listener_started=False, identity_loaded=False))
