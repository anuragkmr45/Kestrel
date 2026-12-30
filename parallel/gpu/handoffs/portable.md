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

## GPU-R05-PORTABLE-002 · Private development snapshot

At Windows `9c6426de20ca5538e372e481b99ff83fbd2f3d21` and Mac `29e731b`, `win-portable-02` adds two pinned synthetic inputs for offline CPU controls only. Keep the same standalone verifier `f8649263465e4a7bec8fce5cdc9af228c0c96b6aa9c95ec55e7c99edf3321d56`. The new receipt SHA-256 is `c4f871fd4087064d11d1e707b4977067604d99979282428c608db60ea936d7f4`. Source includes 179 tracked files and 1,152 bytes of synthetic data, 1,361,065 bytes together. Reused all 55 media files and checked 19,184,799,745 media bytes.

Packing took 46.115 s. Standalone verification took 9.142 s and rejected a wrong receipt. Component verification took 40.002 s. The already-installed path took 82.755 s with zero installed bytes and zero image loads. No fresh daemon or live service tested. The release predates the issuer preflight change. Use it for disconnected CPU controls only. For K35 preserve both revisions and compare independently pinned Mac media. No peer code, keys or runtime approvals are transferred.

## GPU-R05-PORTABLE-003 · Updated offline development receiver

Windows OPS at `8b807df6db09e8e37968d098f4c3b68071291c28` with Mac reviewed through `d22a44a` at pack time. `win-portable-03` retained the approved media set and both older snapshots. Only 1,465,612 source bytes copied, 186 tracked files and 2 frozen synthetic inputs. Three image inventories matched. Standalone [verifier](../../../deploy/windows/verify_package.py) SHA-256 `f8649263465e4a7bec8fce5cdc9af228c0c96b6aa9c95ec55e7c99edf3321d56`, release receipt `f90437b4ebcee559e6416e5941bb5818dd6120f1a0efc216fac0a32f01790309`. Check independent pins before execution. No redistribution authorization.

Inventory and packing 53.280 s. Standalone verification 9.350 s including rejection of an incorrect digest. All 55 media files, 19,184,799,745 bytes and all 188 source files matched. Disconnected component check 38.766 s. Existing three local image identities present, no import needed. The Git-free receiver validated all five profiles, passed Compose tests, eight isolated mTLS cases and the expanded SDK output check with all thirteen expected outcomes in 64.790 s for the last three commands combined. Fifteen HTTP attempts, twelve dispatches settled, two visible successes, zero retries. No deployment, live service approval, host credential transfer or model benchmark. Keep K35 open pending K32, K33, isolated clean rebuild, role and recovery evidence.

## GPU-R05-PORTABLE-004 · One release exported from retained media

Windows OPS completed a local sender and receiver rehearsal at `7fd2964fe4e07df4b15089989c130426b0edaf1a`, with Mac reviewed through `497c0de`. Internal Linux AMD64 development transfer only. Pin the updated verifier SHA-256 `a8e3e3d2a4a3e25933429150d80883bbf2855355539031bd9e765f5e0a25d808` and receipt SHA-256 `0969fef5c6955ccd11bb6f1589ca0b54b6f80bef559e3bc8da60803ee43d6e17` independently. The sender retained the three earlier rollback versions. The single-release directory contains 55 media files (19,184,799,745 bytes), 191 source and synthetic files (1,505,589 bytes) and one receipt. Nothing was sent to a peer.

Inventory and packing took 52.173 s using existing media. Export and recheck took 69.531 s for 19,186,347,685 bytes. The isolated verifier rejected an incorrect receipt and accepted the correct one in 9.312 s combined. All three current images matched. Component review and the five Compose profile checks took 41.620 s. No import, no extraction of unreviewed data, no credentials and no model activity.

`win-portable-04` ran disconnected from the exported source in 68.417 s. 449 tests, 26 skips, 423 passed. Eight loopback transport cases, 15 HTTP attempts, twelve settled dispatches and zero retries. The SDK test counted 400 and 6144 inputs and 66 generated tokens including the stop ID with synthetic events. The real restore drill still requires K32, K33, clean-host image reconstruction, role checks and rollback on both platforms. Mac keeps its own ARM64 package. No requested contract change.

## GPU-R05-PORTABLE-005 · Windows source rollback pair

Local Windows development sender at `64cd185d6fc2446ec47011c089c823407a772b5d`. Receipt SHA-256 `537dd697b69d763ef18ca50c20f0e5b83c813145ee7a0af5d51959a944550354`. Verifier SHA-256 `a8e3e3d2a4a3e25933429150d80883bbf2855355539031bd9e765f5e0a25d808`. Preserve the three component pins, previous single receiver and original sender releases. An independent byte comparison to the two Windows Git trees matched 208 and 189 tracked files respectively. Each included the same two additional hash-checked synthetic controls. The new release copied 1,677,257 bytes. Both receipts name exactly the same 55 media files totaling 19,184,799,745 bytes. No second media download, image replacement, deployment or external transfer.

`win-source-rollback-01` compared the new source followed by `7fd2964` from local, independently checked copies. See [GPU-K35-004](K35.md#gpu-k35-004--source-rollback). The pair is fixed for this test. Future releases need separate pins. Retain the existing R05 evidence. Clean-host K35 and live K21 remain open.

## GPU-R05-PORTABLE-006 · Windows receiver update

Windows OPS at `69a208013e6ebedc99518f54c861eae1e44925f7`, Mac reviewed through `f6b6312`. Local Linux AMD64 source release with the active credential withdrawal and verified Windows image input changes. Receipt SHA-256 `66f8c3095ffffeb7985707b5df6cd0af4c789645390dac8cb7f7547ee548fb29`. Verifier SHA-256 `a8e3e3d2a4a3e25933429150d80883bbf2855355539031bd9e765f5e0a25d808`. Trusted checkout and independently verified pins are still required. No remote transfer.

`win-portable-06` packed 1,717,498 bytes in 43,042 ms. All 213 tracked inputs matched the Git tree. The two controls matched the frozen MAC-K21-002 pins. All 55 media rows matched `7fd2964` byte for byte. The complete source and media check took 10,330 ms. No new media, load or change to the earlier rollback pair.

A private Git-free copy passed validation of five Compose profiles and the isolated test job in 65,074 ms. Docker ran 545 tests, with 518 passes and 27 skips. The eight synthetic mTLS cases took 2,101 ms with 15 calls, 12 dispatches, 12 settlements, one interruption and zero retries. The CPU worker exercise took 15,811 ms with ten calls and four dispatches. Rendered inputs of 400 and 6,144 and the 66-token synthetic reply including stop matched. Guest abort and retirement were confirmed and the source still matched on exit. Keep these measurements separate from K21 performance and MAC-R08-001 pairing. No GPU allocation, model, paired result or clean-host claim.

## GPU-R05-PORTABLE-007 · Ordered qualification and complete enrollment inputs

Local Windows sender `0b61642e1796b45b01ea6e6cf402719270934212`. Receipt SHA-256 `98b513630cf7a0d0a6eb637896438f607c4f67ade2b88e8e0fae5a42b8bc7593`. Verifier SHA-256 `a8e3e3d2a4a3e25933429150d80883bbf2855355539031bd9e765f5e0a25d808`. `win-portable-07` copied 1,779,692 source bytes in 45,124 ms including media checks. An independent read matched 218 tracked files to Git, both additional MAC-K21-002 controls to their pins and all 55 media rows to the earlier `7fd2964` export. No new transfer or rebuild of runtime images or model files. Retain the earlier releases and driver rollback. No private helper or configuration on the carrier.

Verification of 220 source and 55 media files (19,184,799,745 media bytes) took 9,977 ms on the existing host. A temporary Git-free source copy verified the five Compose profiles and ran 575 offline checks, 547 passed and 28 skipped in a combined 69,193 ms. Eight CPU transport cases took 2,095 ms, 15 requests, 12 settled dispatches and no retries. The CPU worker pipe took 15,583 ms, ten calls, four dispatches, 400 and 6,144 inputs and a 66-token simulated response including stop. Guest abort, retirement and the final byte comparison passed. No hardware benchmark, K19 repeat, private R08 exchange, ARM64 import or K35 clean-host verdict. No reply or new transfer requested.

## GPU-R05-PORTABLE-008 · Recovery of the interrupted verification

Windows sender `1cb300301e42a6d047dcaf81a25ab5c8eadebf29`. Receipt SHA-256 `e4475184c0dab063aca35235d4b34c0121c96d1e9feb47f194126cba46567676`. Verifier SHA-256 `a8e3e3d2a4a3e25933429150d80883bbf2855355539031bd9e765f5e0a25d808`. In `win-portable-08` the existing 230 tracked files matched Git and both synthetic controls matched their pins. Total 232 source files, 1,951,064 bytes. All 55 media records matched the retained `7fd2964` export, 19,184,799,745 bytes. Full verification took 15,098 ms. No new export, reload, download or substitution.

Using the Windows sender verifier and the [offline instructions](../../../docs/windows/portable.md), copy and comparison to a new Git-free directory took 980 ms. Five Compose profiles validated without starting services in 736 ms. The isolated job took 75,340 ms, with 608 passed and 28 skipped on that snapshot. Eight authenticated CPU cases took 2,274 ms, 15 requests, 12 dispatches, 12 settled, one interruption and zero retries. The CPU pipe took 16,876 ms for ten calls and four dispatches with abort and retirement confirmed. The stream control took 8,549 ms. Rendered inputs 400 and 6,144, 65 output tokens plus stop, three valid and six invalid cases, four protocol failures and one cancellation. Final source comparison passed. Total 120,663 ms on the same engine. This historical source predates the orderly boot check. Reserve it for CPU recovery only. Keep the current checkout for K19.
