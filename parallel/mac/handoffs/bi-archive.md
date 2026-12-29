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
