# Mac intervention register

Synthetic pilot only. Anurag Kumar has approved D01–D11 development defaults. No production or real-data permission is implied. The owner received a single consolidated departure notice on 2026-12-29.

| ID | Required decision or action | Reason, evidence and impact | Recommendation and alternative |
|---|---|---|---|
| K19, Windows operator | If the saved before record is still on the current boot, save work and use Windows Start → Power → Restart. Sign back in and resume Docker Desktop and the Windows agent. | Windows at 9c6426d reports signed 621.47, first CUDA and BF16 success, existing verified model and image. Last three observed boot signals did not advance. The Mac can read Git evidence only. | Check `python -B -m deploy.windows.qualify_cuda --restart-status` on Windows first if already restarted. Resume the unchanged pair only on a confirmed later boot. No reinstall or automatic restart. Mac CPU work continues. |
| R08, infrastructure owner | Identify the approved non-Git secure channel and authorized private path for MAC-R08-001. Keep private keys local. | The Windows inventory last reported zero of five files. Local transport checks pass. The real authenticated K19-dependent pairing cannot run without provisioning. | Use the development issuer and expiring identity exchange specified in [the handoff](handoffs/inference-contract.md). Never transmit secrets through chat or Git. Leave remote mode off if unavailable. |
| K26, optional | Separate authorization only if acquiring the additional model becomes desirable after baseline measurements. | No acquisition requested or started. The primary model is staged. | Retain the approved baseline. No current action. |
| K37 and later | Separate pilot disposition, any production access, deployment, expansion or purchase, and any proposed merge require the owner. | No request to initiate any of these operations. | Preserve synthetic-only use and the separate branches. |

No known Mac administrator, new dependency, paid service, firewall, public listener or licensing action is pending. Existing GitHub synchronization remains subject to exact local security checks. A genuine secret or required security policy change would remain held for owner review.
