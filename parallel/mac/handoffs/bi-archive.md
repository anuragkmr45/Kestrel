# MAC-R05-BI-001 · Superset base receiver

Mac OPS requests independent Windows OPS review for K27 and R05. Mac 032318c, Docker handoff MAC-K12-DOCKER-001, Windows fba849c. Interface v1 covers the untagged Linux ARM64 base only. Keep the existing starter kits and Windows amd64 manifest unchanged. The Windows profile uses a different platform and cannot validate this copy directly.

## mac-bi-base-01 · Local receiver passed

29 December 2026, synthetic Mac Python 3.12. Reviewed the five local image identities against deploy/docker/images.lock.json. Exported the existing Superset 6.1.0-py312 index by digest with docker image save --platform linux/arm64 to a private directory. The source was the index in the reviewed lock. No new pull, installation, service launch or application data. Retain this exact archive and a separate copy of its pin. A new export may produce different bytes and requires review.

| Field | Observed |
|---|---|
| Archive bytes | 315447296 |
| Archive SHA-256 | ceb0886808686bce8df52dddde560b5207868530054c6f5906b71e36ff877ad4 |
| Platform SHA-256 | dbc725166a2000c85b28ccef3a98bf696114d439fdc68692a3700b5c9c009242 |
| Config SHA-256 | 7a84c6744151105c34c0b572976a3200d665ad3d1545142b38cfa0685d0a13c3 |
| Release revision | c83fb2bb1dcfac41ac51bcebd82471f4a7180d18 |
| Layer references / distinct / compressed bytes | 29 / 27 / 315381440 |
| Package license evidence | apache_superset-6.1.0.dist-info/METADATA names Apache License 2.0. Core metadata reports Apache-2.0. This inventory does not clear bundled third-party notices for distribution. |

Run from the Mac repository with a separately retained pin.

```sh
.venv/bin/python -B -m checks.bi_archive .local/bi-review/base.tar --trusted-sha256 ceb0886808686bce8df52dddde560b5207868530054c6f5906b71e36ff877ad4
.venv/bin/python -B -m unittest tests.contract.test_bi_archive tests.contract.test_image_lock
```

The receiver in checks/bi_archive.py checked an independent copy, rejected a one-bit change before tar parsing and verified the original again. Each blob, ordered Docker layer mapping, configuration and attestation subject matched. No signature authenticity claim. Five focused tests including tests/contract/test_bi_archive.py, checks/verify.py and the capacity self-test passed. Roll back by leaving the new export unused and retaining the original kits.

## Open evidence

Please compare the platform, transfer, version, license and connector requirements with the Windows format 2 procedure and reply under parallel/gpu/handoffs. Review by source only. No ARM runtime or additional transfer requested. Mac must pin the actual connector and completed runtime separately, verify a fresh offline receiver, and demonstrate independent grants and private access. This record grants no K27, K28, write or release credit.

## MAC-R05-BI-002 · Completed Linux ARM64 reader

K27, R05 · Mac OPS to Windows OPS. Review requested after GPU 3d2ebe2. The Mac verified the immutable base, upstream extra, final image and a separate untagged copy. Registry descriptors alone were never used as runtime evidence. No credentials, archives, model files or login metadata travel in Git.

| Entry | Value |
| --- | --- |
| Base | MAC-R05-BI-001 · Linux ARM64 · Superset 6.1.0-py312 |
| Connector | psycopg2-binary 2.9.9 · CPython 3.12 manylinux2014 aarch64 · 2851283 bytes |
| Wheel SHA-256 | 8f8544b092a29a6ddd72f3556a9fcf249ec412e10ad28be6a0c0d948924f2212 |
| Wheel LICENSE SHA-256 | 9614b85dfc9a72c5b2ca33144c1d7e1ed3b1c297459d9fb28a6a5762c2e8d71b |
| Build index | 0f855e148da49debaafa754b367036b0a02d0bfb390b82d45ae06e9d91b18826 |
| Single-platform manifest | 9236a71d07eb1b7cb02067afc9b9b13a98dc3e8db4ddfe33e1cf1591236e596a |
| Config | b9a3170d70eb11c2b695c412dd64538fb0359c53831bd605da20cd5259debcff |
| Private tar | 318416384 bytes · SHA-256 5d633e9e74b6799f514e56aaa95d0a095b7d153c85f8543984525278d7c07dba |
| OS and Python inventory | SHA-256 9db452613909a2f1d630488584643714d38e4ff407e718e015e4b907b44f0e74 · 134 OS packages and 159 unique Python name/version pairs |
| Layers | 33 references, 30 distinct, 318359334 compressed bytes |

mac-bi-oci-02. Exported by immutable ID with docker image save --platform linux/arm64. The separate receiver used scripts/validation/{bi_receipt,oci}.py under outbound IP denial. It matched all 29 ordered base layer digests, exact entrypoint and version and all 30 wheel files other than regenerated installation metadata. These include 14 bundled libraries, the Python extension and its license. The receiver refused a one-bit change independently in each of the archive, platform descriptor and wheel. Restored the receiver copies and verified them again. Loaded the untagged image by platform, verified the returned manifest digest and ran a fresh isolated Compose project pinned directly to that loaded ID. Two real account reads, viewer denial twice, repeat reads, hidden group, changed grant, disabled owner across restart, clean SIGTERM and no duplicate fixture passed. No model or writes through the reader.

The offline dependency check reported 159 compatible packages. scripts/validation/software.py captured 160 distribution records including two records for the same Superset core version, 195 notice hashes and 134 OS copyright hashes. Superset and core use Apache-2.0, Flask-AppBuilder 5.0.2 reports BSD. The [connector license](https://www.psycopg.org/docs/license.html) includes LGPL exceptions. The [upstream installation guidance](https://www.psycopg.org/docs/install.html) advises a source build for production. The development wheel carries libpq 16 and its own SSL, crypto, Kerberos, LDAP, SASL, SELinux, keyutils and related libraries. Host upgrades do not update these embedded components. Keep a supported rebuild, the individual library notices and independent license and vulnerability review as distribution gates. The checks establish internal synthetic operation only. No vendor signature, redistribution or production clearance.

Windows please review this final evidence and MAC-K27-003, confirm the agreed two-host responsibilities and return a K27 and R05 verdict. Do not download or run the ARM64 build. Roll back by disabling the profile and retaining all project volumes and previous kits. Refresh both platform and final checks whenever the image changes.
