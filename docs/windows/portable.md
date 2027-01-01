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

The sender revalidates CPU wheels, archive layers, the Qwen snapshot, package inventories and the approved Git tree. The release contains tracked checks, tests, planning inputs, contracts, templates, Windows implementation and operating notes. The current packer also includes two synthetic data files under `source/synthetic-k21`. The sender needs the already reviewed MAC-K21-002 ancestor `a88ba14` in the Mac tracking branch. It checks the exact adapter and decoder hashes, canonical encoding and generated decoder order. No additional peer files, code or holdout data are imported. Drivers, credentials, local logs, private settings, caches and Git history stay outside the carrier. The model and runtime are **private transfer media**. Never add this directory to Git or distribute without the separate license review.

Keep the printed revision, release receipt SHA-256 and verifier SHA-256 in an independent trusted record. The sender cache can retain earlier rollback versions. Transfer only one revision. Use the selected release and receipt to export a **separate** directory on approved private storage. Budget a further 19.2 GB for a new copy plus the reserve on that volume.

```powershell
$rev = Read-Host 'Reviewed 40 character Windows commit'
$pin = Read-Host 'Trusted receipt SHA256'
$single = Read-Host 'Separate absolute output directory under an existing private parent'
python -B -m deploy.windows.portable export --carrier $carrier --revision $rev --trusted-sha256 $pin --destination $single
if ($LASTEXITCODE) { throw 'Keep the transfer closed and inspect the selected release' }
```

The exporter accepts only `media` and `releases` at the cache root. It reads only the independently pinned source and common media. The receiver rejects extra revisions, unexpected siblings and unfinished files. Do not send the parent cache. No credentials, Git directory, driver or local runtime state are needed. Protect both directories from concurrent changes. Use an approved private offline channel after license review.

For an interrupted copy use the same export command. It verifies the original input, checks a retained `.partial` prefix byte for byte and preserves existing matching files. A changed prefix, target mismatch or surplus file needs inspection. Preserve the conflict and use a fresh directory. If copying a previous release use that release's original verifier and pin, then confirm the layout with the updated standalone verifier before any installation. Older helpers predate the single-revision checks.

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

## Check the layer order

From a reviewed Windows checkout containing `layer_check.py`, use the same receiver arguments as above. This also works against older archives whose media pins match this checkout. Keep the carrier under exclusive control. Omit `--installed` on a new host until the images are in place. Only the sender can use `--sender` to select one revision from a multi-release cache.

```powershell
python -B -m deploy.windows.layer_check --carrier $carrier --revision $rev --trusted-sha256 $pin --installed
if ($LASTEXITCODE) { throw 'Hold this release and preserve both copies' }
```

The verifier authenticates the receiver receipt and hashes the three platform manifests, configs and compressed blobs. It then hashes each expanded gzip stream without writing its contents. Each SHA-256 must match the image configuration at the corresponding position. With `--installed` the local Linux AMD64 Docker engine must report the same ordered list for each immutable image. Repeated references count at each position. Expanded bytes count each distinct compressed blob once per image. They include tar metadata and repeated content across images, so they do not estimate free space.

A failure leaves the original kit and installed images untouched. Check the independent release pin, archive platform and Docker context before considering another copy. Use a separate directory for any replacement. The verifier checks a 900-second elapsed budget between passes and during decompression and stops above 48 GiB expanded per image. An operating system I/O stall can still delay exit. No import, build, extraction, registry lookup or device is needed to verify the archives.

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

For a receiver containing `deploy/windows/image_load.py` the importer validates all archive digests, reconstructs the ordered filesystem chains and compares every already-installed match before attempting a load. It holds open read handles on all three archives. The Windows handles allow other readers and deny conflicting writes or renames. A missing image is read by Docker from the same checked handle at offset zero. The receiver confirms its immutable ID and ordered layers immediately. A changed archive, unknown load outcome or missing layer leaves the import on hold. Inspect the local inventory and keep both the original and candidate releases. A partial multi-image load is possible. Never start a service until the entire check has passed.

Earlier transfer snapshots `7fd2964` and `64cd185` predate this change. Use the newer, separately reviewed receiver for an installation with the same media pins or pack a matching source revision. Preserve the original source for offline comparisons. POSIX file descriptors do not provide Windows share-mode enforcement. Keep the store under exclusive operator control throughout a transfer.

Import rechecks the complete carrier, stages only missing media under `%LOCALAPPDATA%\Kestrel\development` and verifies the installed copy before any image load. Existing matches are reusable. A conflicting checks tag is refused. Missing images use [single-platform load](https://docs.docker.com/reference/cli/docker/image/load/) and must match their exact IDs after import. Never import the ARM64 profile here. Use a separate independent sender receipt on each update.

For rollback stop any newly authorized project work through the [supervisor](model-service.md) and retain both old and new data. Switch back to the previous verified revision and kit. A partial load needs inventory reconciliation before another attempt. No service is started by import. A fresh machine still needs local host approval, device qualification, reviewed branch history and paired operator credentials before live work. Do not transfer the previous machine's runtime receipts or private keys.

## CPU tokenizer and structured generation controls

For a verified release containing the synthetic files, run these commands after component verification and local import. Each CPU container gets only the tokenizer files, selected code and the checked adapter. The host verifies both inputs before Docker runs. The output includes counts only. Do not create the fixture directory manually if an older release lacks it.

```powershell
Push-Location -LiteralPath $src
try {
    foreach ($probe in @('--projection','--limits','--stream','--history')) {
        python -B -m deploy.windows.schema_probe --from-kit $probe
        if ($LASTEXITCODE) { throw "Review $probe" }
    }
} finally {
    Pop-Location
}
```

Expect the reference to render 400 input tokens, 6,144 at the exact cap and a refusal at 6,145. The vLLM stream uses a synthetic queue and the 109 development history positions exercise the tokenizer and grammar. No inference, model accuracy, hardware qualification or access approval follows from these checks. Without `--from-kit` the standard projection still requires the reviewed Git ancestor. All live consumers retain that requirement. Keep both old and new releases intact for rollback.

## Receiver result

The [sender and receiver record](../../parallel/gpu/handoffs/portable.md) pins the tested snapshot at `c92b54f`. Packing, isolated verification, component verification, the already-installed import path and all commands in the receiver example ran successfully on this machine. The archived source also ran `python -B -m deploy.windows.compose benchmark`. Keep those exact bits and pins together across repeat checks. Updates on `dev/gpu` outside this snapshot require a new source revision and release pin.

The CPU dependency drill used `offline_manifest.receive` on the copied media in the isolated development environment. It copied the approved CPU components into a new temporary directory, exercised four failures on disposable files and rebuilt against the local Python base with networking off. An import into a clean Docker store and restoration of Mac databases or secret material were outside this run.

## Rehearse source rollback on the existing engine

The local sender can rehearse `64cd185` followed by `7fd2964` using the reviewed [release records](../../parallel/gpu/handoffs/portable.md). Both use the same approved media. Start in the reviewed Windows checkout containing `tests/windows/probe_release_rollback.py`. Keep the receiver, sender cache, driver and Docker images intact. Leave the model slot empty.

```powershell
$carrier = Read-Host 'Absolute private sender cache with both pinned releases'
python -B -m tests.windows.probe_release_rollback --carrier $carrier
if ($LASTEXITCODE) { throw 'Preserve the releases and reconcile the failed control before any further work' }
```

The command requires both embedded Windows release identities and rechecks the complete common media. Each version runs from a fresh, independently verified copy of its source, with site packages and Python environment overrides disabled and fixed CPU-only commands. It validates all eight transport controls and the stream counts, then checks the source again. The private model slot must stay empty at each transition. A missing image, different media set, failed control, changed file or changed outcome holds the drill. No automatic retry or tag replacement. Check for retained containers and receipts before any further action.

The output separates shared verification, candidate execution and previous-version execution. Each execution includes source staging and validation. The drill measures a CPU source rollback with already installed images. A verified clean host, database restore, model activation and end-to-end recovery still need separate evidence.
