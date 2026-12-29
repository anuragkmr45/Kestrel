# Project Kestrel · Windows workstation handoff

Copy the prompt below into Codex on the Windows GPU machine. It asks for inspection only. The current hardware is suitable for the next compatibility check. The reported driver is below the usual CUDA 13.x floor.

```text
You are reviewing a Windows workstation for Kestrel, an air-gapped, on-prem
PostgreSQL analytics chatbot. Perform a read-only local readiness check.
Return a concise, redacted report in chat. Do not install, upgrade, start,
restart or reconfigure anything. Do not download files or enumerate the LAN.
Do not print account names, IPs, serial numbers, tokens, registry credentials,
or private file paths. Use local commands only. Skip missing tools.

1. Report Windows edition/build, physical CPU cores, total and available RAM,
   free disk by drive and the current GPU state. In PowerShell use
   Get-CimInstance Win32_OperatingSystem
   Get-CimInstance Win32_Processor
   Get-Volume
   nvidia-smi --query-gpu=name,memory.total,memory.free,driver_version --format=csv
   Select only fields needed for this report.
2. Inspect wsl --status, wsl --version, wsl -l -v. Report the WSL kernel and
   whether Docker Desktop uses a WSL2 Linux engine. If Docker is already
   running, run docker version and
   docker info --format '{{.OSType}} {{.Architecture}} {{.NCPU}} {{.MemTotal}}'
   Report only relevant version, OS and capacity fields. Keep the internal
   docker-desktop distribution intact.
3. With a local running daemon only, inspect the existing image list for
   CUDA or vLLM runtimes. Summarize versions and whether immutable digests
   are available. Do not pull or run an image. If already approved model
   files are visible in the current project, report format and aggregate
   size only. Do not search unrelated directories.
4. Assess local compatibility for a pinned Linux vLLM image. Our observed
   RTX 4000 Ada has 20,475 MiB. The previously reported driver was 536.96.
   CUDA 13.x requires at least the 580 driver branch for ordinary minor
   compatibility. Compare the actual container requirements if available.
   Treat untested GPU passthrough, model loading and latency as unverified.
5. Pilot profiles, one model resident at a time:
   Qwen/Qwen3.5-4B BF16 first, RedHatAI/Qwen3.5-9B-FP8-dynamic second.
   Text only, max sequence 8192, input cap 6144, output cap 2048,
   max active sequences 1. No cloud fallback. The Mac runs API and PG17.
6. Return an observed / required / gap table and the least disruptive next
   steps for a Windows administrator. Include the ordered offline artifacts
   to import, proposed verification commands for a future authorized test,
   and what would prove rollback. Distinguish driver, runtime, VRAM and
   network reachability. Do not enable SSH, expose a service or make changes.
```

After review, the commissioning steps and model qualification criteria are in `docs/07-Hardware.md`. Each actual change requires the site's normal maintenance process. Keep this prompt with the pilot team.

## Development after the read-only inspection

The prompt above covers only the Windows inventory for K03. For each subsequent assignment consult [AGENTS.md](AGENTS.md) and [the briefs](planning/Agent-briefs.md). Return results to the Mac owner by ID. Validate the offline manifest before CUDA and the authenticated endpoint before model serving. Keep one model resident.

GPU host only — K19 K21 K26

Shared with Mac — K03 R03 K12 R05 R08 K22 R11 K23 R09 K25 K27 K28 R12 K30 R13 K32 K33 K34 K35 K36 R14
