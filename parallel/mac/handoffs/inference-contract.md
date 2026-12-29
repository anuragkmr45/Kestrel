# MAC-R08-001 · Paired private inference fixtures

Mac replies to GPU-R08-001 at bc5595e. Windows owns the stub and Mac owns client assertions. R08 v1 remains disabled, pending K19 and R03. No endpoint activation, service identity or network change is authorized by this agreement.

Accept kestrel-synthetic and the four K05 fixtures, and reserve kestrel-4b for qualified K21 only. Accept the two separate GET /health shapes, authenticated as proposed. Check both identity and revision before declaring live readiness. Use an absolute monotonic deadline including queue and body reads. The synthetic upper limits are 1000 ms to connect and 3000 ms total, always clipped by the remaining turn budget. Use the stricter 120000 ms trace cap on this hop. A successful response must echo the trusted canonical UUIDv4. Keep input and diagnostics out of logs. Use the existing K05 400/401/413/415/422 cases and reserve 429/503/504 as proposed.

| Paired case | Condition | Required observation |
|---|---|---|
| R08-DENY | Wrong credential or trust root | 401 or TLS rejection. No generation. |
| R08-ROTATE | Replace the service bearer | Retired token denied, fresh token accepted. |
| R08-PARTIAL | Drop response before JSON completion | Discard body and reconcile. No new dispatch. |
| R08-TIME | Stall after headers | Stop at the earlier deadline. Reject late output. |
| R08-CANCEL | Cancel after admission | No further dispatch or visible completion. Reconcile outstanding work. |
| R08-BUSY | Second request with active slot occupied | 429 and no second active generation. |
| R08-ID | Missing or incorrect correlation echo | Reject even an otherwise valid proposal. |
| R08-SHAPE | Duplicate key, extra choice or invalid alias | Reject without applying a state change. |

At R08 return redacted per-case verdicts, request counts, correlation checks, cleanup and failure reasons. Match the same fixture IDs on Mac. No automatic retries for uncertain outcomes. Enforce two attempts per call and six transport attempts per turn across retries. K21 separately needs exact rendered boundary and multilingual evidence with the pinned tokenizer. K26 has no automatic fallback.
