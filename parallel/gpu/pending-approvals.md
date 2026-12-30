# Windows pilot interventions

Review on return. Anurag Kumar owns the project decisions. Windows OPS and the Mac backend operator own private provisioning. The approved D01–D11 development defaults remain in effect. Use only synthetic data.

| Task | Required action and reason | Progress and impact | Recommendation and alternative |
|---|---|---|---|
| K19 | Owner uses Start → Power → Restart after the idle checkpoint, signs in and resumes this session. | Later boot had two unexpected shutdown events without orderly restart evidence. The original CUDA pair is intact. R08 and live GPU work depend on a clean repeat. | Run `python -B -m deploy.windows.qualify_cuda --restart-status` after sign-in. Follow [RESUME](RESUME.md) only for `resume_existing_pair`. Do not reinstall or create a new pair. |
| R08 | One new six-hour synthetic pairing and narrowly scoped temporary private permission approved after prerequisites. Administrator confirmation may be needed for the temporary rule. | Git recovered. Former access expired unused. No issuance. K19 and private network checks remain. | Preserve the previous window, verify existing dedicated identity with Mac and remove temporary access after testing. No extension or retry. Keep closed if unavailable. |
| K21, K24 | Require separate live identity and retirement evidence when eligible. | Synthetic provisioning grants no model access. | Keep the deterministic fallback and local controls until paired R08 passes. Reconcile interrupted calls before any new action. |
| K26 | Separate authorization would be needed for the optional 9B acquisition once K21, K25 and R11 pass. | Only the approved 4B and vLLM 0.33.0 were acquired. No current request for a download. | Defer until live baseline fit, quality and rollback measurements exist. Retain one model at a time. |

The authorized restricted peer repair passed. No further action on Git access, downloads, installations or policies. Mac owns publication. Windows pushes remain disabled. Operator notified of the clean restart and conditional temporary route elevation together on 2026-12-30.
