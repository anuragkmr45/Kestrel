# K12 Windows CPU rebuild

The Windows starter kit targets Docker Desktop's local Linux amd64 engine with the containerd image store. Use the approved external development store. Python, Docker and the reviewed source checkout are host prerequisites. The two matching OCI manifests must already be available on this engine. The rehearsal never pulls, loads an archive, replaces a tag, mounts a socket or changes host networking.

## Inputs and transfer

Review [the base and image recipe](../../deploy/windows/Dockerfile.checks), [all 32 wheel pins and notices](../../deploy/windows/checks.lock), and [the archive hashes and OCI digests](../../deploy/windows/offline_checks.py). Keep both archived images and the dedicated wheels folder outside Git. The source lock is part of the trusted checkout. The Windows kit covers the CPU checks. [GPU media](gpu-media.md) has a separate inventory.

Run from the repository root in PowerShell. For this revision, compare the digest in [MAC-K12-001](../../parallel/gpu/handoffs/K12.md) through the reviewed Git channel. Never use the digest from an untrusted transfer as its own approval.

```powershell
python -B -m deploy.windows.offline_checks inventory
python -B -m deploy.windows.offline_checks verify --trusted-sha256 a41a1a638d6fcce9ffc836f25df0d48db32bc5784c917d275626242e99e3f7c4
python -B -m deploy.windows.offline_checks rehearse
python -B -m unittest discover -s tests/windows -p test_offline_checks.py
```

1. Inventory checks exact hashes, the local drive, single links, the lock, image descriptors and the wheel directory. It creates a deterministic v1 manifest in the external store with a digest suffix. Identical content can be rechecked. A conflicting file is preserved and reported. Only the two named CPU archives are selected from the shared image folder. The wheel directory is exclusive.
2. Verify checks the independently supplied full digest and compares the original manifest bytes with a fresh inventory. A missing file, changed lock, same-size substitution or digest disagreement stops verification.
3. Rehearse verifies both immutable local image IDs, constructs a disposable transfer tree and tests an absent and then an invalid rpds wheel. Both failures must be detected before install. It completes the copy and rehashes all members. The two containers have no external network and use a read-only root, non-root user, resource limits, dropped capabilities and read-only bind mounts. There is no service listener.
4. In the unmodified Python base the receiver checks for loopback only, a clean memory filesystem, the expected Python patch version, all transfer hashes and the lock. Pip uses only hashed wheels with the index and cache disabled. It checks the complete installed set, dependencies and native imports, then runs the repository verification and capacity self-test. The second container checks the project in the ready image. Only the disposable install mount permits loading native extensions. The scratch directory stays non-executable.

The transfer is a local copy read and verified inside the isolated receiver. It proves a clean dependency install from local inputs with preloaded matching images. A fresh-engine restore, a physical air gap and site acceptance remain separate drills. Mac owns PostgreSQL, web and service checks. License fields identify the notices to review before redistribution.

## Recovery

On a failed check, keep the source media and digest record. Identify the named wheel or component and reacquire only from the approved internal copy. Select a known matching checkout, manifest and image pair before retrying. Each run uses new temporary directories and containers that are removed on exit. Existing layers, tags, source files and other staged media remain untouched. For a refresh, review new wheel versions, notices, archive hashes and platform identities together, preserve the prior external kit and rerun both negative cases. Do not update a digest merely to make a modified file pass.
