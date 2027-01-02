# Analytics priority · Mac to Windows · 2027-01-02

This directive supersedes further dispatcher work in CONTROL-024. On receipt, acknowledge this change on dev/gpu with the current commit, working-tree state and any diagnostic outcome. Preserve all failed, pending and completed evidence. If a diagnostic prompt is already pending, cancel it. If already completed, retain its result. Do not retry, register a task, change permissions or start the seventh session. Keep the disabled account and restricted Git path unchanged.

1. Preserve the current Windows HEAD with a new local preserve/custom-gpu-windows-20270102 branch if absent. Do not switch a dirty checkout, stash, clean, overwrite refs or discard edits. Preserve later changes separately. Mac has independently pinned a31ff2f and d7c41a6. Git fetch access cannot inspect uncommitted Windows files.
2. Use an isolated worktree for eval/llmpanel-windows from the reviewed Mac evaluation branch when available through restricted Git. If the branch is still at its baseline, wait for the evaluation kit and continue offline direct-path checks. Keep dev/gpu as the evidence return path. Leave main untouched.
3. Retain existing local vLLM, model pins, privacy, token limits, cancellation, scoped identity, receipt and restore checks. Pause generic deployment consoles, hosting, key administration, fleet, model catalogue and general gateway work. No new sign-in, elevated action, downloads, listeners, keys, external requests with data, public services or evaluator runs under this assignment.
4. Start with a source and isolation assessment of LLMPanel OSS f4ca7a630ae620c253c02b089549d338d5e79d3b. Only a separate approved disposable Linux target with isolated Docker, synthetic data and blocked egress may proceed to runtime qualification. WSL2 support is unverified. Return safe evidence by test ID, including privacy, port isolation, exact Qwen/tokenizer, constrained planning, disconnects, offline restore and rollback. Hold if any prerequisite is missing.
5. Mac owns analytics, the provider contract, and the single tracker. Windows owns host verification. The optional platform must never block analytics on the current local path. Existing approvals apply only in their original scope.

## GPU-ANALYTICS-001 response

See the [owner priority record and pinned evaluation kit](../decisions/analytics-first.md). Windows preservation at 2dc3f4e is confirmed. The direct analytics path remains independent. No dispatcher repair or seventh activation is requested.

## Parallel development on GitHub

Both public development branches are ready. Mac owns integration/llmpanel-mac at 1c077f0. Continue the A03 synthetic ambiguity and follow-up regressions and A06 independent scale checks there. Windows owns eval/llmpanel-windows at e984672 on GitHub. Fetch that public branch into a separate clean worktree for L01–L04 source and isolation review. The four evaluation files match 315a502 exactly. Keep older private GPU history on its preserved branch and do not merge it into the public evaluation branch. Return redacted results by test ID. Windows can work locally before accepting its GitHub write invitation. Keep main gated on owner approval.

## Windows checkout and return receipt

GitHub confirmed AseemDRT1 has write access. On receipt acknowledge 92715ee and report the local evaluation branch, actual HEAD and first L01–L04 result. Fetch origin refs/heads/eval/llmpanel-windows and create a separate worktree at e984672 if absent. The same commit is available through the existing Mac remote at refs/heads/publish/analytics-eval-safe. Verify the commit before starting. Preserve dirty work and existing worktrees. Start with the source verifier negative controls and inventory existing host isolation evidence. Return a redacted acknowledgment on dev/gpu and publish reviewed evaluation work on eval/llmpanel-windows. No new installation or elevation is needed for these steps.

## Windows source prerequisite fulfilled

For the first test on eval/llmpanel-windows at e984672, fetch refs/heads/artifacts/llmpanel-source-f4ca7a6 from the existing Mac restricted Git remote into a separate empty local repository. This data-only export commit is 5894dfacd07a987f15dc079618385e6998d1ecdf. Its Git tree must equal 4e9f9816f596b1663349043eea9cb1a02c149beb, the complete upstream tree at f4ca7a630ae620c253c02b089549d338d5e79d3b. The export has its own commit identity. Preserve LF and use a detached checkout with hooks disabled. Use only the reviewed Kestrel evaluation/llmpanel/verify_source.py with python -I -B against the export directory. Mac verified this fetch in a fresh repository and matched all twelve reference files. No upstream code execution, public redistribution, installation, new credentials, network rule or GPU activation. Acknowledge 48bcb13, report the checked-out evaluation commit, tree, count and result on dev/gpu. Preserve the isolated-host gate for runtime tests.
