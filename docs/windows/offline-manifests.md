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
| K27 | `python -B -m deploy.windows.offline_manifest refresh bi` | [BI release candidate](../../deploy/windows/bi-images.json), untagged platform archive and separate PostgreSQL connector |

Each candidate is stored privately under a name containing the component and a digest prefix. A matching prior candidate is preserved. A conflicting file stops the refresh. A separate reviewer must retain the **full** SHA-256 with the matching source revision, owner, version and license evidence. After approval use `python -B -m deploy.windows.offline_manifest verify COMPONENT --trusted-sha256 REVIEWED_DIGEST` with the matching component and value. Repeat on the actual receiver. Keep these refreshes and runtime qualification distinct. Repeat the approved inventories at K35.

## K27 · Superset candidate

The [private role agreement and API review](../../parallel/gpu/handoffs/K27.md) cover two synthetic users. Verify CPU placement and obtain any required media approval before staging. No download or service is invoked by these checks. Keep credentials and live settings outside the kit. Use the agreed [6.1.0-py312 release](https://hub.docker.com/v2/repositories/apache/superset/tags/6.1.0-py312) for Linux amd64. The lock records upstream [Apache-2.0](https://github.com/apache/superset/blob/6.1.0/LICENSE.txt) and [connector metadata](https://pypi.org/project/psycopg2-binary/2.9.9/). Retain third-party notices with the installation and review bundled libraries before any redistribution. The image and wheel have separate identities. Neither metadata nor a passed hash check establishes runtime compatibility.

The Superset format 2 lock records the [release source](https://github.com/apache/superset/tree/6.1.0), image index, platform manifest, configuration, Python version and distinct compressed layer bytes. The index, selected manifest and configuration have different digests. The 29 layer references contain 27 distinct blobs totaling 322,646,826 bytes. Transfer bytes for a Docker archive differ. The [lean image](https://superset.apache.org/admin-docs/6.1.0/installation/docker-builds/) needs the [PostgreSQL extra](https://github.com/apache/superset/blob/6.1.0/pyproject.toml#L177). Its 3,020,700-byte Linux CPython 3.12 wheel is pinned separately. The old generic format 1 image list cannot qualify Superset.

1. Store the untagged platform archive as `images/bi-HEX.tar` under the external store. Use the 64 digits of the platform manifest, without the digest prefix. Put the exact locked wheel in `bi/wheels/`. Never mix it into the accepted CPU wheels.
2. Run the K27 refresh in the table. It checks platform, config, all blobs, deduplicated sizes and wheel digest and creates a separate candidate only when both inputs pass. An absent archive stops at `missing_bi_archive`. Exchange the full candidate digest for independent review.
3. On the receiver use the matching reviewed checkout and an independently retained pin. The second command requires the already staged Python base by digest and space for an independent copy plus the transfer reserve. The BI archive remains inert.

```powershell
python -B -m deploy.windows.offline_manifest verify bi --trusted-sha256 $BiPin
python -B -m deploy.windows.offline_manifest receive bi --trusted-sha256 $BiPin
```

The receiver copies only the two validated files and original manifest. It rejects a same-size change to its disposable wheel, restores that byte, verifies the copy inside a read-only, network-disabled CPU container and rechecks the source. No Superset or wheel code executes. Keep K27 open through installation-specific OpenAPI checks, live TLS, independent group and grant review, discovery and two authenticated sessions. On failure preserve the previous accepted media and digest. Retire the candidate and disposable sessions. Do not reuse a prior result for changed media.

See [GPU staging](gpu-media.md) for artifact checks and [R05 results](../../parallel/gpu/handoffs/R05.md) for the accepted scope. Keep manifests, original media, credentials and diagnostic outputs outside Git.
