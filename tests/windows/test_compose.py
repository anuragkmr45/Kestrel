"""Windows Compose policy and measured CPU transport report controls. No model or network exposure."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import compose, fixture, worker_health


def benchmark():
    durations = dict(n=100, min=0, max=33, p50=1, p95=2.3, p99=3)
    shapes = {k: durations for k in ("end_to_end_ms", "service_ms", "gateway_queue_ms")}
    rows = [dict(**shapes, users=users, passed=True, gateway_idle=True, failure_pct=0, timeout_pct=0,
                 structured_success_pct=100, dispatches=100, generation_limit=1, outcomes=dict(ok=100),
                 failed_ms={"n": 0}, peak_waiting=users - 1, requested=100, requests=100, wall_seconds=1.2,
                 peak_running=1, finished=100,
                 receipts=dict(matched=100, missing=0, unexpected=0, duplicates=0, dropped=0),
                 successful_per_second=83.3, resources={"fault": False, "samples": 0},
                 admission=dict(overflows=0, timeouts=0, cancelled=0, timing_drops=0, failed_wait_ms={"n": 0},
                                failed_service_ms={"n": 0}, queue_alert=False))
            for users in (1, 5, 10, 20)]
    return dict(stages=rows, kind="cpu_k05_loopback", generation_limit=1, full_chat=False, warehouse=False)


class Policies(unittest.TestCase):
    def test_runtime_env_must_equal_image_defaults_plus_approved_overrides(self):
        defaults = ["BASE=1", "CHANGED=old", "QUOTED=a=b"]
        profile = {"CHANGED": "new", "LOCAL": "yes"}
        expected = ["CHANGED=new", "LOCAL=yes", "QUOTED=a=b", "BASE=1"]
        with patch.object(compose.kit, "require_local"), patch.object(compose.kit, "docker") as docker:
            docker.return_value = json.dumps(defaults)
            compose.runtime_environment(expected, profile)
            self.assertEqual(docker.call_args.args[:3], ("image", "inspect", compose.gpu_kit.DIGEST))
            for wrong in (expected[:-1], expected + ["UNDECLARED=x"], expected + ["LOCAL=yes"],
                          expected + ["lowercase"], expected + ["=empty"], None, [False],
                          [*expected[:-1], "BASE=drift"], ["CHANGED=old", *expected[1:]]):
                with self.assertRaisesRegex(ValueError, "runtime_environment"):
                    compose.runtime_environment(wrong, profile)
            for wrong in (defaults + ["BASE=1"], None, [], [1]):
                docker.return_value = json.dumps(wrong)
                with self.assertRaisesRegex(ValueError, "runtime_environment"):
                    compose.runtime_environment(expected, profile)

    def test_no_service_or_secrets_in_test_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            compose.kit.copy_inputs(work)
            files = {path.relative_to(work).as_posix() for path in work.rglob("*") if path.is_file()}
            self.assertIn("deploy/windows/compose.gpu.yaml", files)
            self.assertIn("deploy/windows/worker_health.py", files)
            self.assertIn("deploy/windows/.dockerignore", files)
            self.assertFalse(any(Path(path).name in ("endpoint.json", "identity.json", ".env", "server.key")
                                 or path.endswith((".tar", ".safetensors", ".crt", ".pem", ".gguf")) for path in files))
            self.assertNotIn("deploy/windows/*.json", compose.kit.INPUTS)
            for invalid in ("resident", "up", "down", "unknown"):
                with self.assertRaises(ValueError):
                    compose.run(invalid)

    def test_no_inherited_compose_configuration_or_kestrel_inputs(self):
        with patch.dict(os.environ, dict(COMPOSE_FILE="unreviewed", COMPOSE_REMOVE_ORPHANS="1",
                                        KESTREL_OTHER="x", COMPOSE_PROFILES="gpu", KESTREL_STAGE="wrong")):
            env = compose.clean_environment("expected", "disabled")
        self.assertEqual({k: v for k, v in env.items() if k.startswith(("COMPOSE_", "KESTREL_"))},
                         dict(KESTREL_STAGE="expected", KESTREL_SNAPSHOT="disabled", COMPOSE_DISABLE_ENV_FILE="1"))

    def test_only_approved_exact_cpu_image(self):
        digest = compose.offline_checks.CHECKS
        data = dict(Id=digest, Descriptor=dict(digest=digest), Os="linux",
                    Architecture="amd64", Config=dict(User="65534:65534"))
        with patch.object(compose.kit, "require_local"), patch.object(compose.kit, "docker") as docker:
            docker.return_value = json.dumps([data])
            compose.runtime_image(digest)
            for delta in (dict(Architecture="arm64"), dict(Id="changed"), dict(Descriptor=dict(digest="other")),
                          dict(Os="windows"), dict(Config=dict(User="root"))):
                docker.return_value = json.dumps([{**data, **delta}])
                with self.assertRaises(ValueError):
                    compose.runtime_image(digest)
            with self.assertRaises(ValueError):
                compose.runtime_image("candidate:latest")

    def test_only_scoped_cleanup_with_identity_and_no_blind_removal(self):
        name = "kestrel-check-" + uuid4().hex
        cid = "a" * 64
        expected = " ".join((cid, "/" + name, compose.offline_checks.CHECKS, name, compose.PROJECT, "none"))
        with patch.object(compose.kit, "require_local"), patch.object(compose.kit, "docker") as docker:
            for wrong in (cid, name, compose.offline_checks.CHECKS, compose.PROJECT, "none"):
                docker.reset_mock()
                docker.side_effect = (cid, expected.replace(wrong, "other"))
                with self.assertRaisesRegex(ValueError, "unexpected_job"):
                    compose.finish_job(name, "transport", interrupted=True)
                self.assertFalse(any(c.args[0] == "stop" for c in docker.call_args_list))
            docker.side_effect = (cid, expected, "", "")
            compose.finish_job(name, "transport", interrupted=True)
            docker.assert_any_call("stop", "--time=10", cid, capture=True, timeout=20)
            with self.assertRaises(ValueError):
                compose.finish_job(compose.RESIDENT, "resident", interrupted=True)

    def test_readiness_requires_fresh_marker_and_shutdown_withdraws(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "ready"
            self.assertFalse(worker_health.current(marker))
            with patch.object(worker_health, "monotonic_ns", return_value=100):
                worker_health.publish(True, marker)
                self.assertTrue(worker_health.current(marker))
            for now in (99, 100 + worker_health.MAX_AGE):
                with patch.object(worker_health, "monotonic_ns", return_value=now):
                    self.assertFalse(worker_health.current(marker))
            worker_health.publish(False, marker)
            self.assertFalse(worker_health.current(marker))
            for invalid in (b"user", b"1" * 100):
                marker.write_bytes(invalid)
                self.assertFalse(worker_health.current(marker))
            with self.assertRaises(ValueError):
                worker_health.publish(1, marker)

    def test_only_benchmark_decimals_are_accepted(self):
        sample = benchmark()
        raw = fixture.encode(sample)
        self.assertEqual(compose.benchmark_report(raw), sample)
        with self.assertRaises(fixture.Rejected):
            fixture.decode(raw)
        for change in (dict(peak_waiting=55), dict(users=2), dict(prompt="x"), dict(passed=False),
                       dict(peak_running=True), dict(peak_running=2), dict(finished=99),
                       dict(receipts=dict(sample["stages"][0]["receipts"], unexpected=False)),
                       dict(receipts=dict(sample["stages"][0]["receipts"], duplicates=1)),
                       dict(receipts=dict(sample["stages"][0]["receipts"], label="unexpected")),
                       dict(outcomes={"ok": 99}), dict(resources={"device": "unknown"}), dict(users=True),
                       dict(generation_limit=True), dict(failure_pct=False), dict(failed_ms=dict(n=False)),
                         dict(resources=dict(fault=0, samples=0)),
                         dict(admission=dict(sample["stages"][0]["admission"], queue_alert=0)),
                         dict(admission=dict(sample["stages"][0]["admission"], timing_drops=1)),
                         dict(admission=dict(sample["stages"][0]["admission"], internal_id="unapproved"))):
            wrong = deepcopy(sample)
            wrong["stages"][0].update(change)
            with self.assertRaises(ValueError):
                compose.benchmark_report(fixture.encode(wrong))
        for value in (b"NaN", b"1e999", b"-1", b"40"):
            with self.assertRaises(ValueError):
                compose.benchmark_report(raw.replace(b'"p95":2.3', b'"p95":' + value))

    def test_untrusted_transport_fields_are_never_exported(self):
        sample = dict(kind="synthetic_loopback", paired=False, cases=[])
        for case, items in compose.r08_probe.CASES.items():
            calls = len(items) - items.count("denied") - items.count("capacity")
            echoes = items.count("ok") + items.count("shape") + items.count("capacity")
            sample["cases"].append(dict(case=case, observations=list(items), requests=len(items), dispatches=calls,
                                        first_admission_ms=2 if calls else None, last_admission_ms=2 if calls else None,
                                        finished=calls, interrupted=items.count("cancelled"), elapsed_ms=4,
                                        verified_echoes=echoes, visible=items.count("ok"), clean=True, retries=0))
        self.assertEqual(compose.transport_report(fixture.encode(sample)), sample)
        for change in (dict(visible="private"), dict(prompt="private"), dict(clean=False), dict(retries=1),
                       dict(visible=1), dict(dispatches=1, finished=1), dict(verified_echoes=1),
                       dict(first_admission_ms=1, last_admission_ms=1)):
            wrong = deepcopy(sample)
            wrong["cases"][0].update(change)
            with self.assertRaises(ValueError):
                compose.transport_report(fixture.encode(wrong))


@unittest.skipUnless(os.name == "nt", "requires local Windows Docker Compose")
class NormalizedConfiguration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name).resolve() / "work"
        cls.model = cls.work.parent / compose.stage_model.PIN["revision"]
        cls.model.mkdir()
        cls.work.mkdir()
        cls.project = compose.Project(cls.work, cls.model)
        cls.config = json.loads(subprocess.check_output(
            [*cls.project.base, "--profile", "*", "config", "--format", "json"], timeout=20, env=cls.project.env))

    def test_normalized_command_has_no_unauthenticated_model_launch(self):
        compose.validate(self.config, self.work, self.model)
        args = ("resident", compose.RESIDENT)
        with patch.object(compose.pilot_gates, "check", side_effect=ValueError("held")) as guard:
            with self.assertRaisesRegex(ValueError, "held"):
                self.project.command(*args, run=uuid4().hex)
            guard.assert_called_once_with("K21")
        with patch.object(compose.pilot_gates, "check"):
            cmd = self.project.command(*args, run=uuid4().hex)
            self.assertEqual(cmd[-1], "resident")
            self.assertIn("--rm", cmd)
            self.assertIn("--no-deps", cmd)
            self.assertIn("-i", cmd)
            for value in ("--publish", "-p", "--build", "--service-ports", "--privileged"):
                self.assertNotIn(value, cmd)

    def test_breaking_isolation_or_drift_fails_validation(self):
        for field, value in (("privileged", True), ("ports", [8000]), ("network_mode", "host"),
                             ("cap_add", ["SYS_ADMIN"]), ("read_only", False), ("pull_policy", "always"),
                             ("image", "untrusted"), ("volumes", []), ("memswap_limit", "999"),
                             ("cpus", 16), ("restart", "always"), ("logging", {"driver": "json-file"}),
                             ("healthcheck", {}), ("user", "0"), ("entrypoint", ["vllm"]),
                             ("environment", {"EXTRA": "x"}), ("tmpfs", []), ("deploy", {"resources": {}})):
            config = deepcopy(self.config)
            config["services"]["resident"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                compose.validate(config, self.work, self.model)

    def test_only_native_compiler_cache_can_map_executable_libraries(self):
        cache = self.config["services"]["resident"]["tmpfs"]
        self.assertEqual([v.split(":")[0] for v in cache if "exec" in v.split(":")[1].split(",")],
                         ["/run/kestrel-cache"])
        for i, entry in enumerate(cache):
            config = deepcopy(self.config)
            changed = entry.replace("noexec,", "exec,") if "noexec," in entry else entry.replace("exec,", "")
            config["services"]["resident"]["tmpfs"][i] = changed
            with self.assertRaisesRegex(ValueError, "guest_environment"):
                compose.validate(config, self.work, self.model)

    def test_no_mount_or_device_drift(self):
        for name in ("resident", "device"):
            config = deepcopy(self.config)
            config["services"][name]["deploy"]["resources"]["reservations"]["devices"][0]["device_ids"] = ["1"]
            with self.assertRaises(ValueError):
                compose.validate(config, self.work, self.model)
        for item in self.config["services"]:
            config = deepcopy(self.config)
            config["services"][item]["volumes"][0]["source"] = "/var/run/docker.sock"
            with self.assertRaises(ValueError):
                compose.validate(config, self.work, self.model)

    def test_running_gpu_allocation_is_checked_against_the_rendered_profile(self):
        spec = self.project.worker
        run = uuid4().hex
        host = dict(NetworkMode="none", PortBindings={}, PublishAllPorts=False, ReadonlyRootfs=True,
                    Privileged=False, CapAdd=None, CapDrop=["ALL"], SecurityOpt=["no-new-privileges:true"],
                    IpcMode="private", PidMode="", Devices=None, LogConfig={"Type": "none"},
                    RestartPolicy={"Name": "no"}, AutoRemove=True, NanoCpus=6 * 10**9, PidsLimit=384,
                    Memory=12 * 2**30, MemorySwap=12 * 2**30, ShmSize=2**30, DeviceRequests=compose.GPU_REQUEST,
                    Tmpfs=dict(row.split(":", 1) for row in spec["tmpfs"]))
        guest = dict(User="65534:65534", WorkingDir="/work", Tty=False, OpenStdin=True,
                     Entrypoint=spec["entrypoint"], Cmd=None, Healthcheck={"Test": compose.HEALTH},
                     Image=spec["image"], Env=[k + "=" + v for k, v in spec["environment"].items()],
                     Labels={compose.LABEL: run, "com.docker.compose.project": compose.PROJECT})
        mounts = [dict(Type="bind", Source=row["source"], Destination=row["target"], RW=False)
                  for row in spec["volumes"]]
        data = dict(Config=guest, HostConfig=host, Mounts=mounts, Name="/" + compose.RESIDENT,
                    State={"Running": True}, Image=spec["image"])
        self.enterContext(patch.object(compose.kit, "require_local"))
        self.enterContext(patch.object(compose.kit, "docker", return_value='["BASE=expected"]'))
        guest["Env"].append("BASE=expected")
        compose.validate_running(data, spec, compose.PROJECT, run)
        for override in ("UNDECLARED=extra", "HOME=elsewhere"):
            extra = dict(guest, Env=guest["Env"] + [override])
            with self.assertRaisesRegex(ValueError, "runtime_environment"):
                compose.validate_running(dict(data, Config=extra), spec, compose.PROJECT, run)
        for field, changed in (("IpcMode", "host"), ("DeviceRequests", None), ("Devices", ["other"]),
                               ("DeviceRequests", compose.GPU_REQUEST * 2), ("PortBindings", {"bad": True}),
                               ("PublishAllPorts", True), ("Memory", 0), ("AutoRemove", False),
                               ("LogConfig", {"Type": "json-file"})):
            with self.assertRaises(ValueError):
                compose.validate_running(dict(data, HostConfig={**host, field: changed}), spec, compose.PROJECT, run)
        mounts[1]["RW"] = True
        with self.assertRaisesRegex(ValueError, "runtime_mounts"):
            compose.validate_running(data, spec, compose.PROJECT, run)
