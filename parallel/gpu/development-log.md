# Windows development log

Use [case records](cases.csv) for verification and [decisions](decisions.md) for scope. All measurements are synthetic or host observations. Private evidence stays outside Git. Unmeasured times are empty.

## K03 · Verify both development hosts

2026-12-29. No predecessors. Codex (GPU) and Codex (Mac) are the named implementers. Mac evidence `33090b1` and the response to `7ff1b95` are consolidated in the [handoff](handoffs/K03.md). Reviewed Mac progress through `4c23212`. No peer code ran.

- Implemented `deploy/windows/{Get-KestrelHost.ps1,Initialize-KestrelStore.ps1,readiness.py,runtime.json,Dockerfile.checks,checks.lock,checks_image.py}`, `tests/windows/test_host.py`, `docs/windows/{README,compatibility}.md` and the GPU plan, decisions, log, cases, status and handoffs.
- Host Python 3.14.6 verification failed with missing jsonschema. Earlier Windows venv denial of rpds confirmed in Code Integrity. No policy or Python changes. Staged official digest-pinned Python 3.12.16 Linux amd64, checked 32 PyPI file digests and wheel licenses, then built from a clean wheel context. Corrected the builder selection to match the active named pipe and added the initially absent Windows test suite.
- Ran the [documented commands](../../docs/windows/README.md). Store write, flush and read verified. Inventory succeeded and readiness exited 1 as expected for the driver and CUDA API gaps. Eight of eight native tests passed, including remote Docker denial, low VRAM and missing/tampered wheel failures. Container ran seven portable tests with the Windows-only probe skipped. No GPU test was run.
- `python -B checks/verify.py` passed under isolated Docker. Verified 15 API operations, 31 schemas, 10 exchanges, 6 SSE frames, SQL transitions, token profiles, agent and wire negatives and the 60-task graph. Capacity self-test and both queue modes passed. Exported local base and check archives. No live throughput measured. See the matrix for point-in-time capacity and rollback.
- Windows inventory evidence complete. Mac to review the combined report. K19 driver approval, approved GPU image, restart and K21 live model remain separate. Next R03 and K12 after K05.

## K03 review and K05 intake · 2026-12-29

Resumed clean Windows commit `19d9c04`. Restricted fetch advanced the reviewed Mac record from `4c23212` to `07912b2`. The shared tracker, fixtures, contracts and backlog match the baseline. Reviewed the K05 implementation, negative tests, Mac decisions and the K03 request. Indexed the original response with its request blob. Joint acceptance belongs to the Mac.

Rechecked the host and staging directory, 32 wheel hashes, eight native tests and the portable Python 3.12.16 suite (seven passed, one Windows-only test skipped). Repository verification, capacity and peer queue passed. [K03 response](handoffs/K03.md) records the native Python limitation and working approved alternative. R03 and K12 are ready for Windows work. R05 still needs K12 on both hosts.
