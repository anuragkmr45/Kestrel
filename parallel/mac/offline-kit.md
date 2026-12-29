# K12 Mac starter kit

Scope is the synthetic arm64 Mac build. Host prerequisites are the reviewed system toolchain, macOS command line tools, Git, Python 3.12.12, uv 0.9.18, Node 24.12.0 and npm 11.6.2. Browser runtime, live GPU, dashboard and production deployments require separate qualification. The source checkout and manifest digest are trusted separately from the copied payload.

## Stage on the approved development machine

Use a complete locked environment and local npm and uv caches as described in CONTRIBUTING.md. Run from the Mac root. Use a new private kit name on refresh. The optional fetch flag retrieves only missing PyPI wheels for the selected cached platform with the project lock's size and hash. Without it, supply the matching wheels in the private wheels subdirectory first. Supply the reviewed PostgreSQL 17.12 source archive in .private/pg-build. Never transmit artifacts via Git.

```sh
.venv/bin/python -IB checks/kit_stage.py pilot-k12 --fetch-locked-wheels
```

The private manifest lists relative files, sizes, origins, licenses, versions, owners and SHA-256 values. The license field records package metadata only. Retain notices, review distribution separately and preserve the preceding compatible manifest. Pin the printed digest through independent review. Never derive the expected digest from an incoming untrusted archive.

## Disconnected rebuild

Set KIT_PIN to the separately reviewed digest. Use a local kit controlled by the Mac owner. Reject links, unexpected files, changed lock inputs and altered dependencies before use. Do not change the kit during a run.

```sh
.venv/bin/python -IB checks/kit_verify.py .private/pilot-k12 "$KIT_PIN"
sandbox-exec -p '(version 1)(allow default)(deny network-outbound (remote ip "*:*"))' .venv/bin/python -B -m checks.kit_rebuild .private/pilot-k12 "$KIT_PIN"
```

The harness verifies that outbound IP connections are denied while allowing the private Unix database socket. It exports the current committed dev/mac tree into fresh temporary storage. It rebuilds PostgreSQL, creates empty uv and npm caches, installs local wheels without dependencies and checks dependency consistency. It remaps web archive URLs only inside the disposable copy, retaining npm integrity checks. The private build runs Python, SQL and client checks. The production-mode web build does not deploy a service. An OS-wide air gap is not asserted. On failure preserve the redacted reason, use the prior matched kit and source revision, and rerun with a fresh workspace. No persistent database is modified.

Use `.venv/bin/python -B -m unittest discover -s tests/contract -p test_kit.py` to test rejection without installing anything. R05 needs a separate Windows image-transfer review. Refresh pins for changes to source dependencies, the K21 model and the K27 dashboard stack. Recheck at K35.

## R05 independent receiver

Use the retained Mac pin from the independently reviewed R05 handoff. After each approved dependency change, stage a new named directory with checks/kit_stage.py, compare its origins, licenses, versions, architectures and digests with the previous inventory, then retain the new pin separately. Re-run the following against that directory. The receiver copies all files, rejects wrong pins and substitutions before use and rebuilds only after a fresh verification. Preserve the old pin, source and payload together.

```sh
sandbox-exec -p '(version 1)(allow default)(deny network-outbound (remote ip "*:*"))' .venv/bin/python -B -m checks.kit_receiver .private/pilot-k12 "$KIT_PIN"
```

At K21 refresh the separately approved Windows model, tokenizer, templates and image records. At K27 add BI images and plugin records. Never treat the starter kit as evidence for either. K35 must repeat the full restore.

## Mac SQL dependency refresh

Rehearsed private directory .private/pilot-k16 at 92ff646454b5a74c2585a824980859750ca31439. Preserve the original K12 kit. The 91-file manifest retained the identical 90 prior artifact records. The new wheel is sqlglot 30.41.0, MIT metadata, SHA-256 fe974bf4560d68a748c2defe14eba2873af6308a16fb43aa482d7539d86ae502. Trusted manifest SHA-256 ca416567de6765cb835d70284155bffff04223787854e8491d07664cbe6815ce. Windows independently checked the new wheel digest in its K16 review. The same receiver harness rejected a wrong pin, a changed byte and a missing wheel, then passed the disconnected build. Run from the root with -I for the single-file stage tool or use -m checks.kit_stage so checks/queue.py cannot shadow the standard library. Use the new kit path and pin for this dependency revision. The model and BI stacks still need their own inventories.
