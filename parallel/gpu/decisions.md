# Windows development decisions

Anurag Kumar, Project Owner and Acting PM, supplied the consolidated authorization on 2026-12-29. These are approved development defaults for a synthetic pilot. Production approval is pending throughout. Codex (GPU) implements Windows work and Codex (Mac) consolidates shared evidence. The Mac register and owner record at `7ff1b95` supersede the initial open defaults in the local baseline. No signatures or administrative changes are implied.

| Decision | Windows interpretation | Verification still required |
|---|---|---|
| D01 | Retail sales. English, Hinglish and Hindi at provisional 70/20/10. Owner, developers, QA and simulated analysts. Reviewed the matching K01 approval at `8dace5b`. | Measure the workload at 1, 5, 10 and 20 users with one generation and two warehouse sessions. |
| D02 and R01 | Owner approved synthetic-only net_revenue@5. Use India, INR, Asia/Kolkata, Gregorian calendar year and equivalent prior period. Preserve transaction grain, single-count refunds, snapshots, zero versus absent and deterministic order. | Mac reports R01 at `bba3bbd`. Preserve 400, 350, retained 180 versus reranked 270. No real data or certification. |
| D03 | Windows WSL2 Desktop Linux, local vLLM and an external project image store. Docker Hub Python and PyPI approved for isolated CPU checks. The owner separately authorized a compatible NVIDIA Enterprise WHQL driver after signature, rollback, workload and compatibility checks. | [Matrix](../../docs/windows/compatibility.md). Preserve the installed configuration. Notify for UAC and manual restart. [K19](handoffs/K19.md) verified Windows and the WSL2 Linux container before and after the owner restart. Retain the rollback packages. |
| D04 | Mac owns OIDC, tenant, current role, object and RLS checks for synthetic administrator, analyst, restricted viewer and steward. Windows authenticates a dedicated service identity. | R08 denial, rotation and timeout. No database credentials or production identity here. |
| D05 | [Pinned candidates](../../deploy/windows/runtime.json) for local text only. Start with one BF16 4B sequence, 6144 rendered input plus 2048 output. The final source clarification permits official vLLM 0.33.0 and Qwen3.5-4B only. | [Media procedure](../../docs/windows/gpu-media.md). K21 real template, kernels, quality, time and VRAM remain unverified. No 9B acquisition. |
| D06 | Mac keeps ordered membership, receipts, leases and typed analytical state in PG17. Send only minimal permitted aliases and context. | R09 delayed response and revocation tests. No silent rerank or retry of uncertain effects. |
| D07 | CPU Superset subject to measured headroom. Private disposable drafts with separate viewers and scoped read-only inputs. | K27 isolation, R12 sandbox, K29 reconciliation, R13 and K32 replay. No publication. |
| D08 | T1–T7 and paired cases frozen by Mac at `4c23212`. Separate families from tuning. | At least 95% business and evidence coverage, 98% state, all critical cases, zero unauthorized effects and duplicate publications. |
| D09 | 30 minute recovery and five minute state loss targets are provisional. | K35 timed restore and reconciliation. |
| D10 | Existing two hosts. Simple and standard p95 targets below 5 s and 15 s. Complex separate. | R14 full chat measurement. No procurement or resilience claim. |
| D11 | PostgreSQL 17 only for pilot. Separate control and warehouse on Mac. Optional search extensions need evidence. | Oracle remains outside this pilot. |

The [plan](plan.md) records implementation and rollback. The Windows administrator and independent access, state, metrics and release reviewers must be identified by the owners before their respective sign-offs.

## Docker-first extension · Approved development default

Anurag Kumar authorized a Windows-owned Compose implementation under `deploy/windows` with local AMD64 images. Use Docker for the application runtime and keep Windows device, ACL, peer verification, admission receipts and Docker process control local to the operator. Preserve all active policies and existing environments. The Mac now has explicit development approval for independent local CPU Superset. Leave dashboard images and database credentials on the Mac. Windows will supply GPU and interference evidence where applicable. No live inference, persistent dashboard writes, public exposure or production approval follows from this direction.

## K24 and K25 · Separate synthetic trials authorized, implementation pending

Anurag Kumar approved two independent temporary windows on 2026-12-30. After all committed prerequisites and coordinated reviews, K24 permits one deliberate interruption under independent supervision and one generation-disabled replacement probe. K25 permits the ten frozen 4B turns only after joint K24. Each uses its own fresh 15-minute mTLS credentials, one-use protected operations, scoped temporary route with UAC and automatic retirement. No retries, credential reuse, unbounded access, new model, holdout or production use. Retain every original receipt. Approval is distinct from activation and acceptance.

## D03 D05 D08 D10 · Separate development authorizations after K25

On 2026-12-30 the project owner approved one fresh K32 pairing and the two later bounded K36 and R14 grants described in GPU-K32-012 and GPU-K36-009. Keep each grant independent and inactive pending its gates, scoped UAC and readiness. All earlier grants stay retired.

The owner approved staging only the official RedHatAI/Qwen3.5-9B-FP8-dynamic snapshot at b7b02b9b0e128b5961be3226ce85d71cd52a94a7 plus isolated K26 comparison and 4B restoration. Metadata lists 15 files and 14,029,792,302 bytes under Apache-2.0. Native FP8 controls passed in R11. Neither proves fit. Retain one model at a time, the existing pressure guards and the original fallback. No 9B network endpoint, automatic promotion or holdout tuning.
