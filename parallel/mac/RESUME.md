# Mac recovery checkpoint

2026-12-29 16:53 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or credential transfer.

- Last verified commit before this checkpoint **4e3f163**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **34 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 R13. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K25 K26 K32 K33 K34 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** Mac R13 code and evidence indexed by mac-view-isolation-01. Review handoff MAC-R13-001. In progress R08 in scripts/provisioning/enroll.py, src/kestrel/adapters/inference/{pki,private}.py, checks/inference_smoke.py and the Python manifest and lock.
- **Results** R13 native owner, excluded, restored, withdrawn, expired, warm and disabled cache paths passed. Chrome active and held-response tests passed. 138 contracts, 15 integrations, 19 web tests and K27 restarted reader passed. Initial R08 local CSR issuance and rotation passed in a disposable directory.
- **Limitations and failures** Empty Superset lists exposed extra metadata. Reduced to verified IDs and count. Native restore needed its assignment ID. Fixed both. Headless visibility events were simulated. R13 awaits independent review. No live model.
- **Earlier checks** K31 at 29e731b. Full native K18 Chrome T1–T7, private dashboard 350 and 180, fresh 270, conflict and prior branch restore. PostgreSQL isolated suite 132 plus one separate interruption case. See the development log and cases.csv for exact commits and commands.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot eb3dc54. GPU-R08-008 accepts the existing scoped CSR and MAC-R08-004. K30 and K31 accepted. Publisher last checked at Mac 5d6bd2e and GPU f7338c6. Existing publisher handles both development branches.
- **Intervention** K19 needs an observed later boot on Windows. R08 requires an operator-controlled encrypted exchange outside Git. No secrets in logs or chat. D01–D11 synthetic defaults approved. See [pending actions](pending-approvals.md). No production or merge approval.

## Resume

```sh
git status -sb
git log -5 --oneline
git fetch --no-tags gpu refs/heads/dev/gpu:refs/remotes/peer/dev/gpu
git show refs/remotes/peer/dev/gpu:parallel/gpu/status.json
source .venv/bin/activate
python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu
python -B -m checks.inference_smoke
```

Complete the Mac R08 provisioning and rotation tests and handoff. Poll for R13 after peer review. Continue interactive CPU mode, K32 and operational preparation. No actual private transfer until the operator is available.
