# Mac development log

All entries use synthetic inputs on dev/mac. Evidence is indexed by ID in [cases.csv](cases.csv). Times left blank were not measured. Each entry names the implementation commit by its unique subject and the index below records its hash after commit. Raw run output stays under ignored evidence/. The working workbook stays private. The baseline plan and Windows files are unchanged.

## K01 · Scope and service targets

- Mac decision preparation, no dependencies. Codex (Mac) prepared the draft. PM signatory unassigned.
- Added scope.synthetic.json, plan.md, status.json, checks/scope.py, tests/contract/test_scope.py, cases.csv and this log. Checked the proposed India-only example, resource caps and language mix. The wider role is a synthetic counterexample.
- Python 3.12.12 on arm64 macOS 26.5.2. Ran `python -B checks/scope.py`, `python -B -m unittest discover -s tests/contract -v` and `python -B checks/verify.py`. All three test methods and the baseline passed. The proposal admitted the T1 example and rejected an undefined metric, unrestricted population, out-of-role country and attempts to turn it into approval.
- Blocked on named PM sign-off under D01. Neither K02 nor K04 is released. Next independent work is K03 and K05. Rollback is in plan.md.
