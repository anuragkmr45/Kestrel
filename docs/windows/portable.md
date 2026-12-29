# Internal Windows AMD64 transfer rehearsal

Use a trusted Windows workstation, local Docker Linux engine with containerd image storage, Python 3.12 or later for host orchestration and an approved local disk. The [host compatibility matrix](compatibility.md), [image inventories](offline-manifests.md#image-package-and-notice-inventory) and [startup controls](containerization.md) apply. Preserve existing images, native environments, rollback drivers and private evidence. The Mac keeps its own ARM64 images, application code and databases. These commands are for a development carrier. K35 requires the joint release and restore drill.

## Prepare at the sender

From the reviewed `dev/gpu` checkout, run the image inventory and check both the host and Docker volume headroom. The workstation retains all three media receipts. Packing copies exactly 55 approved files plus a reviewed source snapshot. Expect about 19.2 GB in the transfer area in addition to a 40 GiB free reserve. The three local images and installed source media stay in place. Use a fresh project directory for a different media set.

```powershell
$carrier = Join-Path $env:LOCALAPPDATA 'Kestrel\development\handoffs\windows-portable'
python -B -m deploy.windows.image_inventory
if ($LASTEXITCODE) { throw 'Inventory held' }
python -B -m deploy.windows.portable pack --carrier $carrier
if ($LASTEXITCODE) { throw 'Keep the sidecars and check the original kit' }
```

The sender revalidates CPU wheels, archive layers, the Qwen snapshot, package inventories and the approved Git tree. The source is a subset of tracked files with the checks, tests, planning inputs, contracts, templates, Windows implementation and operating notes. Drivers, credentials, local logs, private settings, caches and Git history stay outside the carrier. The model and runtime are **private transfer media**. Never add this directory to Git or distribute without the separate license review.

Record the printed revision, release receipt SHA-256 and verifier SHA-256 in an independent trusted record. Copy only `media` and the chosen `releases/<revision>` directory, retaining that layout. Use an approved private offline channel. Reuse an existing media tree only with identical hashes. A matching `.partial` sidecar resumes after checking every existing byte. A changed prefix, target mismatch or surplus file needs inspection. Preserve the conflict and choose a separate fresh carrier.

## Verify before using receiver code

Use an absolute path on approved local storage. Verify the standalone script against the independent record before executing it. Use a trusted Python interpreter and a neutral working directory. The manifest cannot authenticate itself. The verifier uses isolated standard-library mode. No Docker daemon, package installer, network access or repository metadata is needed for this step.

```powershell
$carrier = Read-Host 'Absolute local carrier directory'
$rev = Read-Host 'Reviewed 40 character Windows commit'
$pin = Read-Host 'Trusted receipt SHA256'
$checker = Read-Host 'Trusted verifier SHA256'
if ($rev -cnotmatch '^[a-f0-9]{40}$' -or $pin -cnotmatch '^[a-f0-9]{64}$' -or $checker -cnotmatch '^[a-f0-9]{64}$') { throw 'Invalid identity' }
$src = Join-Path $carrier "releases\$rev\source"
$verify = Join-Path $src 'deploy\windows\verify_package.py'
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $verify).Hash.ToLowerInvariant() -cne $checker) { throw 'Untrusted verifier' }
python -I -S -B $verify --carrier $carrier --revision $rev --trusted-sha256 $pin
if ($LASTEXITCODE) { throw 'Do not use this kit' }
```

The verifier rejects unexpected paths, missing or extra members, links, reparse points, duplicate or incorrectly typed metadata, wrong target architecture and incorrect hashes. Keep the verified files under the recipient's control. Run only the matching source. A standalone transfer does not authorize a K19 run, activate a service or import anything from unreviewed peer code.

## Component verification and local import

Verify the three component pins again without changing Docker. For installation, use an already approved local Linux AMD64 engine. Budget the copied kit, the compressed and expanded images and the 40 GiB reserve on each applicable volume. A missing vLLM image requires at least 80 GiB free after staging on the store volume. Confirm Docker Desktop's virtual disk also has space before a fresh import.

```powershell
Push-Location -LiteralPath $src
try {
    python -B -m deploy.windows.portable verify --carrier $carrier --revision $rev --trusted-sha256 $pin
    if ($LASTEXITCODE) { throw 'Component check failed' }
    python -B -m deploy.windows.portable import --carrier $carrier --revision $rev --trusted-sha256 $pin
    if ($LASTEXITCODE) { throw 'Import held' }
    python -B -m deploy.windows.compose validate
    if ($LASTEXITCODE) { throw 'Profile mismatch' }
    python -B -m deploy.windows.compose tests
    if ($LASTEXITCODE) { throw 'Check suite failed' }
    python -B -m deploy.windows.compose transport
    if ($LASTEXITCODE) { throw 'Local TLS controls failed' }
} finally {
    Pop-Location
}
```

Import rechecks the complete carrier, stages only missing media under `%LOCALAPPDATA%\Kestrel\development` and verifies the installed copy before any image load. Existing matches are reusable. A conflicting checks tag is refused. Missing images use [single-platform load](https://docs.docker.com/reference/cli/docker/image/load/) and must match their exact IDs after import. Never import the ARM64 profile here. Use a separate independent sender receipt on each update.

For rollback stop any newly authorized project work through the [supervisor](model-service.md) and retain both old and new data. Switch back to the previous verified revision and kit. A partial load needs inventory reconciliation before another attempt. No service is started by import. A fresh machine still needs local host approval, device qualification, reviewed branch history and paired operator credentials before live work. Do not transfer the previous machine's runtime receipts or private keys.

## Receiver result

The [sender and receiver record](../../parallel/gpu/handoffs/portable.md) pins the tested snapshot at `c92b54f`. Packing, isolated verification, component verification, the already-installed import path and all commands in the receiver example ran successfully on this machine. The archived source also ran `python -B -m deploy.windows.compose benchmark`. Keep those exact bits and pins together across repeat checks. Updates on `dev/gpu` outside this snapshot require a new source revision and release pin.

The CPU dependency drill used `offline_manifest.receive` on the copied media in the isolated development environment. It copied the approved CPU components into a new temporary directory, exercised four failures on disposable files and rebuilt against the local Python base with networking off. An import into a clean Docker store and restoration of Mac databases or secret material were outside this run.
