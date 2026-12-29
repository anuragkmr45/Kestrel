"""A changed receiver dependency cannot get as far as Docker."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.portable.inputs import RECEIVER_INPUTS, trusted, verify_inputs
from scripts.validation import compose_received as receiver


class ReceiverControls(unittest.TestCase):
    def test_each_changed_copy_holds_before_start(self):
        verify_inputs()
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        for name in RECEIVER_INPUTS:
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(trusted(name))
        verify_inputs(root)
        with (
            patch.object(receiver, "verify_inputs", side_effect=lambda: verify_inputs(root)),
            patch.object(receiver, "verified") as archive,
            patch.object(receiver, "engine") as engine,
            patch.object(receiver, "disposable") as start,
        ):
            for name in RECEIVER_INPUTS:
                with self.subTest(input=name):
                    p = root / name
                    raw = p.read_bytes()
                    p.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
                    with (
                        self.assertRaisesRegex(ValueError, "Receiver input mismatch"),
                        receiver.deployment(root, "0" * 64, "restore"),
                    ):
                        self.fail()
                    p.write_bytes(raw)
            verify_inputs(root)
            script = root / "scripts/validation/native_access.py"
            script.unlink()
            script.symlink_to(root / "scripts/validation/retained.sql")
            with self.assertRaisesRegex(ValueError, "Untrusted"):
                verify_inputs(root)
            archive.assert_not_called()
            engine.assert_not_called()
            start.assert_not_called()

    def test_installed_order_rejected_before_project(self):
        with (
            patch.object(receiver, "verified") as archive,
            patch.object(receiver, "engine"),
            patch.object(receiver, "present", return_value=True),
            patch.object(receiver, "installed_order", side_effect=ValueError("layer order")),
            patch.object(receiver, "disposable") as project,
        ):
            archive.return_value.__enter__.return_value = (
                {"images": {"api": {"manifest": "unused", "user": "test"}}},
                None,
            )
            with (
                self.assertRaisesRegex(ValueError, "layer order"),
                receiver.deployment(None, "0" * 64, "restore"),
            ):
                self.fail()
            project.assert_not_called()
