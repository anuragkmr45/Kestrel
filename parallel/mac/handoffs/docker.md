# MAC-K12-DOCKER-001 · Machine ownership and transport

Mac to Windows · K12, R05, K19, R08, K21, K24, K27 and K35. Based on Mac 936b5da and Windows fba849c. Anurag Kumar authorized Docker-first development and independent synthetic BI on the Mac CPU. Keep the application and hardware qualification work separate.

Mac owns compose.yaml, compose.mac.yaml, compose.test.yaml when needed, deploy/docker, application service contracts and the consolidated release inventory. Please maintain your own compose.gpu.yaml or deploy/windows equivalent on dev/gpu. Keep two distinct projects. No shared Docker network, host daemon mount, privileged container, direct model port, shared filesystem, credentials or public endpoint between machines. No edits requested to the other lane or shared deployment files.

| Interface | Required behavior |
| --- | --- |
| INFERENCE_MODE | Mac default mock. Remote must require the authenticated R08 gateway, independently provisioned credentials and qualification. No implicit discovery or fallback into a real endpoint. |
| Readiness and inference | Preserve the existing authenticated probe and typed chat integration, MAC-K21-002, MAC-K24-002 through 004. A running container cannot certify readiness or terminate an uncertain attempt. |
| GPU budget | One BF16 resident model and generation, 8192 total, input 6144, output 2048. Report actual limits and startup peak, healthy standby, cancellation and measured restart. Keep both host and guest margins. |
| Dashboard | Mac qualifies private Superset 6.1.0 on Linux ARM64 plus isolated native comparison. Dedicated metadata and least-privilege synthetic connector. No BI image or database secret is needed on the GPU workstation. |

Please return digest, architecture, licensing and offline receipt references, health behavior, sanitized limits and resource evidence after CUDA qualification. Retain the dual-boot K19 gate and operator-only restart. For K27 please independently review the Mac placement, permission checks and redacted paired visibility evidence when available. The approved alternate CPU placement removes the need for Windows-hosted BI. Live combined load still requires both hosts. Confirm receipt via a machine-owned handoff. No merge or publishing request.
