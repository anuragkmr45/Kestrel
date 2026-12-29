# Windows development operations

Use the repository root in an ordinary PowerShell session. The host standard library runs the helper scripts. The Python target is the isolated Linux container. No edits to the host Python, Application Control, WSL settings, network rules or Docker configuration are needed. See the [matrix](compatibility.md) before commissioning.

## Inspect

Use the host standard library on machines with restricted PowerShell files.

```powershell
python -B -m deploy.windows.windows_probe | python -B deploy/windows/readiness.py
if ($LASTEXITCODE) { throw 'Review static blockers' }
```

On machines already permitted to run reviewed PowerShell files the equivalent probes and optional first-time directory setup are below. Keep execution policy unchanged.

```powershell
& .\deploy\windows\Get-KestrelHost.ps1
& .\deploy\windows\Get-KestrelHost.ps1 | python -B deploy/windows/readiness.py
& .\deploy\windows\Initialize-KestrelStore.ps1
```

Inventory is read-only and selects capacity and version fields. Readiness exit 1 lists static blockers. Even exit 0 leaves passthrough and model fit untested. Initialization creates missing development folders in `%LOCALAPPDATA%\Kestrel\development` and verifies a new disposable file under `images`. The other directories are `checks\wheels`, `models`, `evidence` and `handoffs`. No artifacts go into the Git checkout. Keep operator approval, private settings and raw diagnostics on their respective machines.

## Run the portable CPU checks

Start with a trusted, reviewed checkout. On this workstation the image and wheel directory already exist. Use the following for routine regression.

```powershell
python -B deploy/windows/checks_image.py verify
python -B deploy/windows/checks_image.py test
if ($LASTEXITCODE) { throw 'Review container tests' }
foreach ($suite in @('host', 'driver', 'compose')) {
    python -B -m unittest discover -s tests/windows -p "test_$suite.py"
    if ($LASTEXITCODE) { throw "Review $suite" }
}
python -B checks/queue.py gpu --peer refs/remotes/peer/dev/mac
```

The first command checks exact filenames and hashes. The second exercises native imports, repository verification, capacity self-test, local queue and portable tests. Only allowlisted test inputs are mounted read-only. The selected host suites cover Windows instrumentation, installer safeguards and normalized Compose configuration. Avoid unfiltered host discovery while new Git repositories are prohibited. The LocalCheckout tests initialize disposable repositories and are skipped in the Git-free container. Run peer queue checks in the existing checkout because the container never receives .git or a Git client. Review newly fetched commits first.

## Rebuild or transfer

For the authorized CPU development check kit only, `stage` fetches the pinned [official Python base](https://hub.docker.com/_/python) and hash-locked wheels from PyPI. On an offline host, take the reviewed archives and wheels from the approved channel and omit stage. Never use a public source to fill a missing offline artifact.

```powershell
python -B deploy/windows/checks_image.py stage
python -B deploy/windows/checks_image.py build
python -B deploy/windows/checks_image.py test
python -B deploy/windows/checks_image.py export
```

Build uses the selected local Desktop builder, a pre-existing base, no layer cache, network-disabled RUN instructions and pip without an index. BuildKit can resolve FROM metadata independently of RUN networking. Verify the separate disconnected boundary before claiming air-gap readiness. Only the Dockerfile, lock and checked wheels enter the build context. The resulting image contains dependencies and their notices, with no checkout or secret material. Export creates new archives under `images` and refuses replacement. Save printed hashes independently. Keep both the base and ready-to-test image plus the exact wheels and matching source revision.

For rollback, keep the old revision and its two archives available. Verify each archive against the independently trusted manifest before a local Docker load. Never overwrite a different existing image tag. Use a fresh isolated target for a restore exercise. Re-run checks with the matching previous image and sources. A failed install or unknown digest stays isolated for investigation. Revert only the relevant reviewed GPU changes if rolling back source in coordination with the owner. No database or driver rollback is performed by these commands.

## Transfer rehearsal

See [internal Windows transfer](portable.md) for a verified offline source and media carrier, independent bootstrap check and selective local imports. Windows driver, restart, identity and paired integration evidence remain machine-local. On a host that restricts PowerShell script files use `python -B -m deploy.windows.windows_probe | python -B deploy/windows/readiness.py` for the read-only inventory. Keep policy enforced.
