# R05 · Recheck a Windows receiver

Use a reviewed source checkout and the prior trusted CPU digest carried in MAC-R05-001 at Mac `69f7b23`. Confirm the digest independently of the carrier. [The K12 procedure](offline-checks.md) lists host prerequisites, including both preloaded CPU images. Run from the source root. The default store is the approved external development directory. An optional `--store` selects a separate local kit.

```powershell
$CpuPin = 'a41a1a638d6fcce9ffc836f25df0d48db32bc5784c917d275626242e99e3f7c4'
python -B -m deploy.windows.offline_manifest verify cpu --trusted-sha256 $CpuPin
python -B -m deploy.windows.offline_manifest receive cpu --trusted-sha256 $CpuPin
python -B -m unittest discover -s tests/windows -p test_offline_manifest.py
```

**Verify** compares the full manifest hash against the supplied pin and requires the original bytes to match a fresh canonical inventory. Both CPU archives have distinct transfer and platform identities. The OCI scanner verifies member names, each blob digest, descriptor links and sizes, platform config, layer order, Docker mapping and the base prefix of the checks image. The named checks archive requires exactly the reviewed local tag and annotations. Other exports must be untagged. No extraction or import is needed.

**Receive** checks the source, copies only listed artifacts and the original manifest into a distinct directory and checks file independence. Before running an installer it must detect an absent rpds wheel, a wrong digest with the correct filename prefix, a byte changed in a wheel and a byte changed in the Python archive. Only the disposable copy changes. The complete copy is checked again, then a network-isolated container rechecks all bytes against the same independently supplied digest before pip runs. A fresh CPU installation and the ready image run the documented checks. The original source is reverified. Stop on any nonzero exit. Preserve the diagnosed kit, select the previous matching source and media and retry in new temporary storage.

## Component refresh

Create a **candidate** only after reviewing the appropriate source pins and matching internal media. Keep the prior source, files and manifest intact. Components have separate manifests. There is no network download, deployment, tagging or automatic approval in these commands.

| Gate | Candidate command | Reviewed inputs |
|---|---|---|
| K12 / R05 | `python -B -m deploy.windows.offline_manifest refresh cpu` | [Python lock](../../deploy/windows/checks.lock), recipe, two CPU archives and exact wheels |
| K21 | `python -B -m deploy.windows.offline_manifest refresh vllm` | [Runtime](../../deploy/windows/runtime.json) and untagged platform export |
| K21 | `python -B -m deploy.windows.offline_manifest refresh 4b` | [Model lock](../../deploy/windows/qwen4b.files.json), entire local snapshot, tokenizer, template, shards, index and license |
| K27 | `python -B -m deploy.windows.offline_manifest refresh bi` | Reviewed `deploy/windows/bi-images.json` and matching untagged platform archives |

Each candidate is stored privately under a name containing the component and a digest prefix. A matching prior candidate is preserved. A conflicting file stops the refresh. A separate reviewer must retain the **full** SHA-256 with the matching source revision, owner, version and license evidence. After approval use `python -B -m deploy.windows.offline_manifest verify COMPONENT --trusted-sha256 REVIEWED_DIGEST` with the matching component and value. Repeat on the actual receiver. Keep these refreshes and runtime qualification distinct. Repeat the approved inventories at K35.

K27 needs the selected BI version, host capacity and private role agreement before staging. For the Linux amd64 receiver, supply a reviewed format 1 lock with keys `format`, `platform` (linux/amd64) and `images` (a list). Each image has exactly `origin`, `version` and `license`. The origin contains the public registry repository and pinned platform digest. Store each untagged archive as `images/bi-HEX.tar`, substituting all 64 lowercase digest digits for HEX. The current absence of this lock produces `bi_pins_pending_k27`. Synthetic tests exercise refresh and mismatch handling only. No BI version, real image, license clearance or placement is inferred from a test.

See [GPU staging](gpu-media.md) for artifact checks and [R05 results](../../parallel/gpu/handoffs/R05.md) for the accepted scope. Keep manifests, original media, credentials and diagnostic outputs outside Git.
