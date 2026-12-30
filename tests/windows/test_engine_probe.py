"""Effective CUDA profile checks with no engine, device, model, or repository side effects."""
from pathlib import Path
import subprocess
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

from deploy.windows import (cache_profile, catalogue_tokens, challenger_profile as candidate, compose,
                            engine_probe as probe, gpu_kit, pilot_gates, qualification_case, resident,
                            runtime_check, runtime_worker as worker, stage_model)


def profile():
    mm = Row(language_model_only=True, enable_mm_embeds=False, mm_processor_cache_gb=0,
             get_limit_per_prompt=lambda _: 0)
    return Row(
        use_v2_model_runner=True, speculative_config=None, watermark_config=None,
        model_config=Row(dtype="bf16", hf_config=Row(model_type="qwen3_5"), max_model_len=8192,
                         logits_processors=None, enable_trace_replay=False, return_sampling_mask=False,
                         multimodal_config=mm, supports_multimodal_inputs=False, enable_prompt_embeds=False,
                         enforce_eager=True, trust_remote_code=False),
        device_config=Row(device_type="cuda"), load_config=Row(load_format="safetensors"),
        cache_config=Row(gpu_memory_utilization=0.8, enable_prefix_caching=False),
        parallel_config=Row(tensor_parallel_size=1, world_size=1),
        scheduler_config=Row(max_num_seqs=1, max_num_active_seqs=1, max_num_queued_reqs=1,
                             max_num_queued_tokens=6144, max_num_batched_tokens=2048, enable_chunked_prefill=True),
        structured_outputs_config=Row(backend="xgrammar", reasoning_parser="qwen3"),
        observability_config=Row(otlp_traces_endpoint=None))


class Profile(unittest.TestCase):
    def test_core_codec_rejects_unsafe_modes(self):
        flags = dict(VLLM_ALLOW_INSECURE_SERIALIZATION=False, VLLM_DISABLE_REQUEST_ID_RANDOMIZATION=False)
        worker.check_codec(Row(**flags))
        for key in flags:
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                worker.check_codec(Row(**(flags | {key: True})))

    def test_only_the_measured_filter_pipeline_can_run(self):
        worker.check_profile(profile(), "bf16")
        for field, value in (("use_v2_model_runner", False), ("use_v2_model_runner", 1),
                             ("speculative_config", object()), ("watermark_config", object())):
            config = profile()
            setattr(config, field, value)
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                worker.check_profile(config, "bf16")

    def test_exclude_only_padding_after_sdk_stop_expansion(self):
        sampling = dict(bad_words_token_ids=[[9]], all_stop_token_ids={8, 9}, eos_token_id=8, ignore_eos=False)
        with patch.object(worker.token_budget, "check_stops", return_value=(9, 8)):
            worker.check_exclusion(Row(**sampling), object())
            for delta in (dict(bad_words_token_ids=None), dict(bad_words_token_ids=[[9, 8]]),
                          dict(bad_words_token_ids=[[8]]), dict(bad_words_token_ids=[[9], [8]]),
                          dict(all_stop_token_ids={8, 9, 10}), dict(eos_token_id=9), dict(ignore_eos=True)):
                with self.subTest(delta=delta), self.assertRaises(RuntimeError):
                    worker.check_exclusion(Row(**(sampling | delta)), object())

    def test_effective_guards_precede_inference(self):
        worker.check_profile(profile(), "bf16")
        for field, value in {
            "device_config.device_type": "cpu", "model_config.dtype": "fp16",
            "model_config.hf_config.model_type": "different", "model_config.trust_remote_code": True,
            "model_config.max_model_len": 8193, "model_config.enforce_eager": False,
            "model_config.logits_processors": ["extra"], "model_config.enable_trace_replay": True,
            "model_config.return_sampling_mask": True,
            "model_config.supports_multimodal_inputs": True, "model_config.enable_prompt_embeds": True,
            "model_config.multimodal_config": None,
            "model_config.multimodal_config.enable_mm_embeds": True,
            "model_config.multimodal_config.mm_processor_cache_gb": 4.0,
            "model_config.multimodal_config.language_model_only": False,
            "model_config.multimodal_config.get_limit_per_prompt": lambda name: int(name == "video"),
            "load_config.load_format": "auto", "parallel_config.tensor_parallel_size": 2,
            "parallel_config.world_size": 2, "cache_config.gpu_memory_utilization": 0.95,
            "cache_config.enable_prefix_caching": True,
            "scheduler_config.max_num_seqs": 2, "scheduler_config.max_num_active_seqs": 2,
            "scheduler_config.max_num_queued_reqs": None, "scheduler_config.max_num_queued_tokens": 8192,
            "scheduler_config.max_num_batched_tokens": 4096, "scheduler_config.enable_chunked_prefill": False,
            "structured_outputs_config.backend": "auto", "structured_outputs_config.reasoning_parser": None,
            "observability_config.otlp_traces_endpoint": "unexpected",
        }.items():
            config = obj = profile()
            *parents, attr = field.split(".")
            for part in parents:
                obj = getattr(obj, part)
            setattr(obj, attr, value)
            with self.subTest(field=field), self.assertRaisesRegex(RuntimeError, "unavailable"):
                worker.check_profile(config, "bf16")

    def test_command_uses_fixed_immutable_image_and_only_six_tokenizer_files(self):
        src = Path.cwd() / "staged"
        cmd = probe.command("test", src)
        self.assertEqual(cmd[-4:], ["-B", "-m", "deploy.windows.engine_probe", "--receiver"])
        self.assertEqual(cmd.count(gpu_kit.DIGEST), 1)
        mounts = [part for part in cmd if part.startswith("--mount=")]
        self.assertEqual(mounts, [runtime_check.kit.mount(src / key, "/" + key) for key in ("work", "tokenizer")])
        self.assertTrue(all(m.endswith(",readonly") for m in mounts))
        self.assertEqual(catalogue_tokens.FILES, stage_model.TOKENIZER_FILES)
        self.assertEqual(len(catalogue_tokens.FILES), 6)
        self.assertFalse(any("safetensors" in s for s in catalogue_tokens.FILES))
        self.assertFalse(any("docker.sock" in item or "model" in item or "--publish" in item for item in cmd))
        for key in ("--pull=never", "--network=none", "--gpus=device=0", "--memory=5g", "--read-only",
                    "--cap-drop=ALL", "--pids-limit=128", "--log-driver=none", "--user=65534:65534"):
            self.assertIn(key, cmd)

    def test_status_cannot_claim_a_generation_or_reveal_content(self):
        valid = dict(probe.REQUIRED, config_and_inputs_ns=10**9, peak_tensor_bytes=0)
        self.assertEqual(probe.validate(valid), valid)
        for bad in (dict(active=True), dict(weights=True), dict(engine_started=True), dict(peak_tensor_bytes=1024),
                    dict(peak_tensor_bytes=False), dict(text_only=False), dict(processor_cache_gib=4),
                    dict(boundary_tokens=6145), dict(output_reserve=2049), dict(config_and_inputs_ns=0),
                    dict(content="discard"), dict(config_and_inputs_ns=151 * 10**9)):
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                probe.validate(valid | bad)

    def test_held_environment_prevents_launch(self):
        with (patch.object(compose, "device_preflight", side_effect=ValueError("device_busy")),
              patch.object(probe.subprocess, "run") as run, self.assertRaisesRegex(ValueError, "device_busy")):
            probe.run()
        run.assert_not_called()

    def test_no_second_resident_and_timeout_only_stops_owned_container(self):
        with (patch.object(compose, "device_preflight", return_value=({}, "boot")),
              patch.object(resident, "check_machine"), patch.object(resident, "store", return_value=Path.cwd()),
              patch.object(runtime_check.kit, "require_local"), patch.object(resident, "pending", return_value=True) as held,
              patch.object(resident, "existing", return_value=False), patch.object(gpu_kit, "inspect_local"),
              patch.object(qualification_case, "read", return_value={}), patch.object(catalogue_tokens, "copy_checked"),
              patch.object(probe.subprocess, "run", side_effect=subprocess.TimeoutExpired("check", 150)) as run,
              patch.object(runtime_check, "stop_own") as stop):
            with self.assertRaises(RuntimeError):
                probe.run()
            run.assert_not_called()
            stop.assert_not_called()
            held.return_value = False
            with self.assertRaises(subprocess.TimeoutExpired):
                probe.run()
            name, = stop.call_args.args
            self.assertRegex(name, "^kestrel-runtime-[a-f0-9]{32}$")
            self.assertIn("--name=" + name, run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["timeout"], 150)

class ChallengerPlan(unittest.TestCase):
    def test_candidate_is_offline_distinct_and_prerequisite_bound(self):
        cmd = probe.command("test", Path.cwd(), challenger=True)
        normal = probe.command("test", Path.cwd())
        self.assertEqual(cmd[:-1], normal[:-1])
        self.assertEqual(cmd[-1], "--candidate-receiver")
        with self.assertRaises(RuntimeError):
            probe.command("test", Path.cwd(), challenger=True, mask=True)
        with (patch.object(pilot_gates, "check", side_effect=ValueError("K25")) as gate,
              patch.object(compose, "device_preflight") as device, self.assertRaisesRegex(ValueError, "K25")):
            probe.run(challenger=True)
        gate.assert_called_once_with("K26")
        device.assert_not_called()
        with self.assertRaisesRegex(ValueError, "unexpected_candidate"):
            catalogue_tokens.copy_checked(Path.cwd(), Path.cwd(), challenger=True)

    def test_quantized_profile_has_no_online_conversion_or_identity_fallback(self):
        def config():
            q = Row(get_name=lambda: "compressed-tensors", get_min_capability=lambda: 89)
            text = Row(hidden_size=4096, num_hidden_layers=32)
            model = Row(quantization="compressed-tensors", served_model_name=candidate.NAME, hf_text_config=text)
            return Row(model_config=model, quant_config=q)

        candidate.verify_engine(config())
        for field, value in (("model_config.quantization", "fp8"), ("model_config.served_model_name", "kestrel-4b"),
                             ("model_config.served_model_name", [candidate.NAME]),
                             ("quant_config", None), ("quant_config.get_min_capability", lambda: 90),
                             ("quant_config.get_name", lambda: "gptq"), ("model_config.hf_text_config.hidden_size", 2048)):
            obj = cfg = config()
            *path, name = field.split(".")
            for part in path:
                obj = getattr(obj, part)
            setattr(obj, name, value)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "candidate_engine"):
                candidate.verify_engine(cfg)

    def test_candidate_boundaries_and_arithmetic_cannot_be_live_evidence(self):
        gpu = dict(total_mib=20169, free_mib=20165)
        raw = dict(cache=cache_profile.reference(), revision=candidate.REVISION, method="compressed-tensors",
                   control=400, boundary=6144, output=2048)
        result = probe.candidate_report(raw, gpu)
        self.assertIs(result["live_measured"], False)
        self.assertEqual(result["stored_tensor_bytes"], 14_006_672_864)
        self.assertEqual(result["unprofiled_budget_bytes"],
                         20169 * 2**20 * 4 // 5 - result["stored_tensor_bytes"] - raw["cache"]["minimum_bytes"])
        for delta in (dict(revision=worker.PIN["revision"]), dict(method="fp8"), dict(output=2049),
                      dict(control=400.0), dict(boundary=6143), dict(live_measured=True),
                      dict(cache=raw["cache"] | {"engine_started": True})):
            with self.subTest(change=list(delta)), self.assertRaises(RuntimeError):
                probe.candidate_report(raw | delta, gpu)
