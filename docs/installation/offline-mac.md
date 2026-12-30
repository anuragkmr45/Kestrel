# Offline ARM64 development package

This kit runs the synthetic pilot on a local Linux ARM64 Docker engine. The tested host is an Apple Silicon Mac. The [release descriptor](../../deploy/docker/releases/mac-0.3.0-arm64.json) binds seven immutable platform manifests, both application releases, 77 inputs and 24 ordered migration files. The [upstream pin set](../../deploy/docker/images.lock.json) records separate Linux architectures. Keep the AMD64 Windows kit, development provisioning and live serving qualification independent.

**Retire the d231e01 browser image from interactive use.** Keep its media as historical evidence. An earlier shell permitted the browser to serialize the sign-in field before JavaScript took control. The updated shell disables both controls until ready, excludes the field from native form data and forbids native submission. The current receiver rejects the older receipt. Do not substitute the older web image when rolling the application back.

For source inspection use the exact commit named in `source`. Apply `api_overlay`, `web_overlay` and `history_overlay` from the reviewed release checkout. For the separately built rollback API start from `previous` and apply only `rollback_overlay`. This preserves its earlier wire behavior while sharing the new installer, ordering trigger, committed history cutoff and late withdrawal safeguard. Do not activate earlier migration-only builds. Review the [rollback procedure](../operations/recovery.md). Check all declared inputs on the assembled **current** source against `inputs`. For the earlier API, verify the full commit ID in `previous` independently and compare only the four files in `rollback_overlay` with those current digests. Keep every other file at its original Git object ID, including the earlier page helper, Python client and wire contract. Do not add the current browser window module to that tree. A rebuilt image requires fresh review if its digest differs. The receiver uses the reviewed prebuilt images.

On the packaging machine, run `python -B -m scripts.portable.source_check` from a trusted local Git checkout. This reads the pinned current and earlier trees as data without checking out another branch. For this build expect 77 current inputs, four earlier API backports and seven intentionally different original files. Six additional receiver checks include one shared fixture, for 82 distinct paths. The earlier tree also lacks the new browser window module and gains migration 015 from the overlay. Missing, out-of-scope, oversize, non-file and inconsistent entries halt the comparison. This source check does not replace the archive checks or the runtime trial. The disconnected receiver does not require Git.

Keep the 6875e3e media for historical checks only. Its host sign-in assertions were newer than the copy in its tests container. The replacement image keeps the journey, three sales fixture files and three verifier scripts in three explicit final test layers. Both export and receipt compare all seven files to pinned host inputs. Unexpected entries, duplicate files, links, material changes, or layers exceeding 256 KiB stop the rehearsal. The code reads the layer in memory without extracting to the filesystem. An application rollback still uses the reviewed current web and test profiles.

## Before starting

Use the reviewed Mac checkout containing the receiver and the matching release inputs. The receiver checks the digest of its own local release descriptor. Obtain trusted code and the receipt SHA-256 independently of the media. A digest copied from a suspect directory cannot authenticate that directory. There is no production signing assertion here.

Use the tested local Unix-socket Docker engine, Compose supporting `!reset`, and a local POSIX filesystem with exclusive ownership. The Mac trial used Docker 29.5.3 and Compose 5.1.4. The image tools use the Python standard library. The application rehearsal also needs the [development dependencies](../../README.md), Node 24 and the existing Chrome installation. Use the R05 disconnected kit for the Mac source build. Keep the runtime image store and the Mac filesystem above the local reserve. Budget over 23 GiB free on the sender, over 20 GiB spare on the receiver and separate headroom in the Docker VM. Keep the fallback images and native environments.

## Prepare on the approved sender

Set `MEDIA` to a new private destination outside the checkout or under its ignored private area. Set `DRAFT` to the existing [verified K27 reader archive](../../parallel/mac/handoffs/bi-archive.md). Do not supply a named, rebuilt or cross-platform substitute for this release. Use the existing trusted Docker store. No registry access is needed for this step.

```sh
umask 077
.venv/bin/python -B -m scripts.portable.images stage "$MEDIA" --draft "$DRAFT"
```

The exporter checks the native Docker platform and existing images by immutable ID, saves six untagged archives and reuses the approved private receiver archive. It writes an inventory of Debian package versions and notice hashes, Python distribution licenses and available notices, plus locked frontend build dependencies. Notice hashes support review. They are insufficient to authorize distribution or confirm an absence of vulnerabilities. Keep the installed component inventory private. Retain the printed SHA-256 separately under operator control.

A failed export has no valid receipt. Never overlay a previous export. Keep all media off Git. Use a trusted approved staging location with directory mode 0700 and files owned by the receiver at 0400, without hard or symbolic links. Preserve a separate copy of the prior release, its matching source and its original rollback evidence.

## Verify and receive

Set `PIN` to the independently authenticated receipt SHA-256. The verify step needs no daemon. It checks the exact file set and owner permissions, package inventory, generated profiles, artifact lengths and hashes, architecture, configuration and every referenced OCI layer. It rejects extra tags, missing content, modified deployment files, wrong roles and the wrong architecture before any image is loaded. The release uses gzip layers. The verifier streams their expanded contents through SHA-256 in 64 KiB blocks and checks each ordered position, including repeats. It limits one layer to 1 GiB and the sum to 6 GiB. No filesystem is extracted.

The load step repeats verification and reads only the open, checked descriptors. It compares installed filesystem digests before skipping an existing image, checks all existing releases before importing missing ones and compares each new image immediately after loading. A failed inspection or uncertain load stops the process. Reconcile the engine inventory before any further operation. No application starts on import.

```sh
.venv/bin/python -B -m scripts.portable.images verify "$MEDIA" --trusted-sha256 "$PIN"
.venv/bin/python -B -m scripts.portable.images load "$MEDIA" --trusted-sha256 "$PIN"
```

## Run one isolated trial at a time

The test project uses fresh, explicitly checked volumes. It regenerates the verified override from the local descriptor and removes the build sections. Each profile checks the effective image IDs and disables pulls. Only the web gateway has a network, with loopback ingress. No live model or Windows access is involved. Start with the test image. Proceed to the web application and only then the optional BI trials.

```sh
.venv/bin/python -B -m scripts.validation.compose_received "$MEDIA" --trusted-sha256 "$PIN" --trial test
.venv/bin/python -B -m scripts.validation.compose_received "$MEDIA" --trusted-sha256 "$PIN" --trial core
.venv/bin/python -B -m scripts.validation.compose_received "$MEDIA" --trusted-sha256 "$PIN" --trial bi
.venv/bin/python -B -m scripts.validation.compose_received "$MEDIA" --trusted-sha256 "$PIN" --trial boards
.venv/bin/python -B -m scripts.validation.compose_received "$MEDIA" --trusted-sha256 "$PIN" --trial restore
```

The test image checks the installed clients. Core starts the API, worker, mock, web and separate control and warehouse databases, checks the browser, cancels one request and cold-restarts the services. BI uses the restricted connector and dedicated metadata database. Boards uses a separate private draft fixture for lost writes and revision checks. The [restore trial](../operations/recovery.md) injects a missing reply before cutting three snapshots. It rechecks private grants after rollback. No role withdrawal is performed on the source.

Each trial stops its own services and releases only the volumes it created. An unrecognized resource is preserved for investigation. Never run a volume-removing shutdown against persistent development data. The [normal core procedure](../deployment/core.md) has separate persistent storage. For offline operations use the exact matching application and database releases. If migrations differ, prepare a compatible isolated restore before proceeding.

The workstation rehearsal does not validate a clean remote host, operator-controlled signing, packet capture, protected identity recovery, an active-write recovery point, GPU readiness, redistribution or production deployment.

## Reopen the packaged comparison

With the same trusted media and checkout, run this headless workspace check. It uses the fresh private draft fixture, obtains a synthetic identity in memory, opens four saved turns, checks the empty draft ledger and signs out.

```sh
.venv/bin/python -B -m scripts.bootstrap.workspace --check --media "$MEDIA" --trusted-sha256 "$PIN"
```

For attended development the same launcher accepts `--open` in place of `--check`. Use it locally and sign out when finished. The unattended run verified only the headless option.

The packaged `--check` reads Docker health and network settings before Chrome opens and after it signs out. The boards trial also checks the final configuration after worker recovery. Expect eight healthy services. Only the web gateway may join the project bridge, with one loopback binding, IP masquerading and inter-container communication disabled. The other seven services have no IP network. The check reads the gateway's TCP and UDP tables locally and reports counts only. It makes no external request.

Stop if the gateway changes during the browser check, a service is missing or unhealthy, or a socket or network attachment is unexpected. Preserve the reviewed inputs and diagnose the project in isolation. The headless workspace also compares cumulative TCP, UDP, UDP-Lite, ICMP and routing counters in the same Linux network namespace across the browser session. Each new active TCP open must correspond to a successful pinned loopback health check. The Docker health histories must overlap, the gateway must have received inbound traffic and the other monitored outbound counters must remain unchanged. An incomplete interval fails closed.

This measurement covers the gateway during the bounded browser check. It cannot establish isolation during installation or exclude activity elsewhere on the host. K35 still requires independent egress observation through installation, restore and rollback on a clean host.

### Additional receiver checks

Run the receiver from a separately reviewed checkout. Before starting any project it checks the sizes and SHA-256 digests in `scripts/portable/inputs.py` for six files. These are the recovery overlay, native access probe, retained cohort SQL, two browser probes and frozen critical fixture. The critical fixture is also pinned in the build list. The overlay is taken from validated bytes in a private directory for the lifetime of the restore. The native and retained probes check again where they consume their input. Keep the checkout immutable while running the browser checks. The receiver verifies the archive layers and compares their order with the installed filesystems on every trial, including when all seven manifests are already present.

A missing input, link, digest mismatch or installed layer mismatch is a stop condition. Use the independently reviewed checkout and original verified media. Never regenerate the expected hashes from the failing receiver. A change to either list requires a separate source review. This adds receiver checks without changing the media or its trust requirement.
