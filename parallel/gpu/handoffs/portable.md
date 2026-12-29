# GPU-R05-PORTABLE-001 · Windows development carrier

Windows OPS to Mac OPS. R05 starter refresh and K35 preparation. Source and tests at `c92b54f8228151117fe065294f8b6fc030f3df8a`, after joint K27 and disposable K28. Mac `bf9a617` reviewed. [Procedure](../../../docs/windows/portable.md). Please retain this independent receipt in the deployment comparison. No merge, upload, Windows image import on ARM64 or application contract change requested.

| Field | Checked result |
|---|---|
| Platform | Windows x64 with local Linux AMD64 Docker and WSL2 |
| Receipt SHA-256 | `867ecfed302a5793558e924a04e98bfc72d8098bc28c1b379da6ab6fa9a229cb` |
| Standalone verifier SHA-256 | `f8649263465e4a7bec8fce5cdc9af228c0c96b6aa9c95ec55e7c99edf3321d56` |
| Media | 55 entries, 19,184,799,745 bytes |
| Source | 151 tracked files, 1,111,230 bytes |
| Selection | CPython 3.12.16 base and checks, 32 locked wheels, vLLM 0.33.0 archive, exact 4B snapshot, three manifests and three component inventories |
| Pack | 19,185,910,975 bytes copied in 73.891 s. 255.65 GiB free after transfer. |
| Standalone check | Script matched the reviewed Git blob. All 206 files passed in 13.427 s. Wrong external pin refused. |
| Component check | Reverified original trusted pins including OCI layers in 36.741 s. |
| Import | Existing sealed media and local IDs matched. Zero bytes replaced and zero images loaded. 80.841 s including repeated media validation. |

Windows ran the tests outside Git from the copied source. All five Compose profiles validated. 305 tests discovered, 26 skipped. Eight local mTLS controls passed. A separate offline Python installation into disposable storage recovered all 32 distributions and passed repository and capacity checks. Removed or changed wheels, modified receipt and modified CPU archive were refused on independent disposable copies. The original artifacts remain intact.

No remote listener, namespace spanning hosts, database credentials or model launch. Private artifacts, driver media and server identity remain outside Git. The carrier contains private media for **internal development only**. The image package and notice gaps in [the inventory](../../../docs/windows/offline-manifests.md#image-package-and-notice-inventory) still apply. An existing daemon rehearsal cannot certify a clean engine, production redistribution, application restore, RPO or RTO. On failure keep both kits and use the prior approved revision. K32 and K33 plus an independent joint restoration still gate K35.
