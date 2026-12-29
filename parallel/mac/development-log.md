# Mac development log

All entries use synthetic inputs on dev/mac. Evidence is indexed by ID in [cases.csv](cases.csv). Times left blank were not measured. Each entry names the implementation commit by its unique subject and the index below records its hash after commit. Raw run output stays under ignored evidence/. The working workbook stays private. The baseline plan and Windows files are unchanged.

## K01 · Scope and service targets

- Mac decision preparation, no dependencies. Codex (Mac) prepared the draft. PM signatory unassigned.
- Added scope.synthetic.json, plan.md, status.json, checks/scope.py, tests/contract/test_scope.py, cases.csv and this log. Checked the proposed India-only example, resource caps and language mix. The wider role is a synthetic counterexample.
- Python 3.12.12 on arm64 macOS 26.5.2. Ran `python -B checks/scope.py`, `python -B -m unittest discover -s tests/contract -v` and `python -B checks/verify.py`. All three test methods and the baseline passed. The proposal admitted the T1 example and rejected an undefined metric, unrestricted population, out-of-role country and attempts to turn it into approval.
- Blocked on named PM sign-off under D01. Neither K02 nor K04 is released. Next independent work is K03 and K05. Rollback is in plan.md.

K01 commit `c52a4a7`.

## K03 · Verify both development hosts

- Both, no predecessors. Codex (Mac) verified the Mac portion. The Windows owner is Codex (GPU), with image approval assigned to Windows OPS.
- Added checks/isolated_pg.py, checks/pg_cancel.py and tests/contract/test_pg_isolation.py. Updated the Mac plan, status, cases and log. The transfer path and rollback are in plan.md. Fetch over restricted Git resolved the common baseline. No Windows handoff was present.
- Same host as K01, native PostgreSQL 17.12 and psycopg 3.3.11. The sandbox denied shared memory on the first run. Retried with local test access. The database scripts then exposed a queue module collision, corrected in the isolated runner. Ran `python -B checks/isolated_pg.py --scale`. Verified 001 to 002 upgrade, rollback smoke, INR 400, monthly zero vs absent, 350, retained 180 vs fresh 270, INR 85 refund regression, disabled/peer denial, one admission, owner-scoped receipt recovery, racing stop, 1/5/10/20 readers over two sessions, cancellation and read-only connection reuse. The cluster shut down.
- The first completed million-fact run measured median fixed-group times of 164.762 ms heap and 0.107 ms indexed vs 487.051 and 349.112 ms aggregating all products. Five measured passes each. Fixed-group plans wrote zero temp blocks vs 5,068 for the baseline. These are warm, synthetic SQL checks only.
- Six unit tests, baseline verification and capacity self-test passed. Pending combined Windows inventory and image-path evidence for R03, K12 and K19. Next independent task K05.
