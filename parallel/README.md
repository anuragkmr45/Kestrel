# Parallel development

Use the Desktop/Kestrel Git checkout on the Mac. Keep Analytics-review/Kestrel as a review snapshot. The local main commit is the common base. The remote named origin is public and publication is on hold. Do not push, open a PR or upload logs. Git author metadata and evidence must be reviewed before eventual publication.

## Start each lane

The Mac works on dev/mac. Windows clones the private bundle into an empty folder with git clone -b main PATH-TO-BUNDLE Kestrel, then runs git switch -c dev/gpu. In the Windows clone, rename origin to seed and add https://github.com/anuragkmr45/Kestrel.git as origin. Disable pushes locally with git remote set-url --push origin DISABLED. Never initialize an unrelated history. A Git bundle contains source and commit history. Transfer through an approved private channel.

Read AGENTS.md, the relevant planning/Agent-briefs.md sections, and planning/Decisions.csv. Windows-Codex-prompt.md covers the read-only inventory portion of K03 only. SSH provisioning is a separate host administration step. Use the machine goal files in this directory for ongoing work.

## Machine ownership

- Mac owns API, client, PostgreSQL, catalogue, SQL, orchestration, shared contracts, test harnesses, and parallel/mac. Prepare human decisions without signing them. Maintain the live Excel register outside the working tree or in a private working copy. Reconcile verified handoffs into that register. Leave the tracked workbook as the baseline during parallel execution.
- GPU owns parallel/gpu, deploy/windows, tests/windows and Windows-specific operational documentation under docs/windows. It handles host readiness, local CUDA and model serving, inference measurements, and Windows portions of shared tests. No edits to shared contracts, Mac source or tracked workbook. Request contract changes through a local handoff.
- For Both, each host verifies its part. The Mac checks combined evidence before accepting the task. Neither agent changes the other's status or working tree. Use separate branch commits for each task. If a change crosses ownership, prepare a proposal and keep working on independent tasks.

## Select work

Run python -B checks/queue.py mac or python -B checks/queue.py gpu. The queue covers phases 0 through 5 only. Use --peer refs/remotes/peer/dev/gpu on Mac or --peer refs/remotes/peer/dev/mac on Windows after fetching the peer's branch. Review peer evidence first. Queue output is advisory. Verified status cannot substitute for a decision, policy approval or missing runtime.

Each machine edits only its parallel/ROLE/status.json. Use a JSON object keyed by assigned task ID. Each value has state (working, blocked or verified) and a nonempty note with sanitized test evidence or a precise blocker. Example for a pending host check:

    {"K03":{"state":"working","note":"Host inventory collected. Waiting for the offline transfer test."}}

Document machine-specific decisions, adaptations and rollback under parallel/ROLE. Retain raw evidence locally under ignored evidence/. For a blocked task record the smallest missing input, continue independent work, and recheck status before stopping. Do not claim a shared task complete until both sides have passed. Only the designated owner signs an approval.

## Exchange without merging

From the checkout, export the full branch to a new file outside the repository. For example on Mac run git bundle create ../mac-01.bundle dev/mac. On Windows run git bundle create ../gpu-01.bundle dev/gpu. Use unique filenames. Exchange privately and confirm SHA-256 independently. A bundle includes all reachable history. Check for sensitive files before transfer.

At the receiver, run git bundle verify PATH-TO-BUNDLE. Mac imports with git fetch PATH-TO-BUNDLE refs/heads/dev/gpu:refs/remotes/peer/dev/gpu. Windows imports with git fetch PATH-TO-BUNDLE refs/heads/dev/mac:refs/remotes/peer/dev/mac. Verify the last reviewed peer commit is an ancestor of the new commit, inspect the diff from main and read only the peer's status and agreed artifacts. Do not run code from an unreviewed peer branch. Never merge, rebase, overwrite, or force push. SSH connectivity alone does not replicate commits.

When public publication is approved separately, review staged files, generated documents, history and secrets again. The repository owner must explicitly restore the push URL and authorize the first push. Keep deployment data and credentials outside Git. GitHub is for approved development material only. Offline runtime checks must work without GitHub.

## Completion

Report completed local subtasks, blocked IDs, tests, latest local commit, peer evidence still needed and any merge dependency. Stop when local work is exhausted or an explicit approval or merge is the only way to advance. Resume after the handoff with the same goal. No unattended service or polling loop is implied.
