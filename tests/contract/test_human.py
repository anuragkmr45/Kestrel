"""Private interactive workspace boundaries. Does not touch Docker or a user database."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from scripts.bootstrap import human


class HumanWorkspace(unittest.TestCase):
    def test_existing_healthy_is_read_only_and_partial_install_is_held(self):
        with (
            patch.object(human, "engine"),
            patch.object(human, "compose", return_value=SimpleNamespace(stdout=b"{}")),
            patch.object(human, "validate"),
            patch.object(human, "idle"),
            patch.object(human, "posture"),
            patch.object(human, "ready", new_callable=AsyncMock) as ready,
            patch.object(human, "first_start") as up,
            patch.object(human, "resume") as resume,
            patch.object(human, "inventory") as state,
        ):
            state.return_value = {"api": "healthy", "web": "healthy"}
            human.ensure(start=True)
            ready.assert_awaited_once()
            state.return_value["api"] = "stopped"
            with self.assertRaisesRegex(RuntimeError, "automatic repair disabled"):
                human.ensure(start=True)
            state.return_value = {}
            with self.assertRaisesRegex(RuntimeError, "not ready"):
                human.ensure(start=False)
            up.assert_not_called()
            resume.assert_not_called()
            state.side_effect = [
                {"api": "stopped", "web": "stopped"},
                {"api": "healthy", "web": "healthy"},
            ]
            human.ensure(start=True)
            resume.assert_called_once()
            up.assert_not_called()

    def test_no_ambient_profile_or_remote_model(self):
        with (
            patch.dict("os.environ", {"COMPOSE_FILE": "other.yaml", "INFERENCE_MODE": "remote"}),
            patch.object(human, "docker") as docker,
        ):
            human.compose("config")
            args, kwargs = docker.call_args
            self.assertEqual(args[:4], ("compose", "-p", "kestrel-human", "--env-file"))
            self.assertNotIn("COMPOSE_FILE", kwargs["env"])
            self.assertEqual(kwargs["env"]["INFERENCE_MODE"], "mock")
            self.assertEqual(kwargs["env"]["KESTREL_WEB_PORT"], "3180")

    def test_no_partial_or_foreign_project(self):
        with (
            patch.object(human, "docker", return_value=SimpleNamespace(stdout=b"a" * 64 + b"\n")),
            self.assertRaisesRegex(RuntimeError, "complete human stack"),
        ):
            human.inventory({}, {})
        with self.assertRaisesRegex(RuntimeError, "human core only"):
            human.validate({"name": "kestrel-mac"})
        with self.assertRaisesRegex(RuntimeError, "owned volumes"):
            human.validate(
                {
                    "name": human.PROJECT,
                    "services": human.ROLES,
                    "volumes": {k: {"name": "kestrel-mac_" + k} for k in human.STORES},
                }
            )

    def test_wait_for_measurement_retirement(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            human.idle(directory)
            for profile in ("k36", "k36f", "human"):
                trial = directory / f"kestrel-{profile}-session-example"
                trial.mkdir()
                with self.assertRaisesRegex(RuntimeError, "must retire"):
                    human.idle(directory)
                (trial / "retired").touch()
                human.idle(directory)

    def test_operator_output_only_through_stdin(self):
        marker = "test-only-pipe-marker"
        with (
            patch.object(human, "session", return_value=marker),
            patch.object(subprocess, "run") as run,
        ):
            run.return_value.returncode = 0
            human.open_analyst()
            args, kwargs = run.call_args
            self.assertEqual(kwargs["input"], marker.encode())
            self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
            self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
            self.assertNotIn(marker, json.dumps([args, kwargs["env"]]))
            run.return_value.returncode = 1
            with self.assertRaisesRegex(RuntimeError, "private analyst window"):
                human.open_analyst()
