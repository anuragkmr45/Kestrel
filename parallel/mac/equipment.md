# K37 · Equipment assessment for the project owner

**Recommendation for synthetic development — retain the two current hosts.** No purchase, paid service or capacity increase requested. Do not use this assessment as a production sizing order.

| Resource | Current observations | Constraint on sizing |
|---|---|---|
| Application and warehouse | In mac-host-01 the largest combined container sample was 803.5 MiB. At 20 users the host CPU averaged 42.51% by observed ticks and peaked at 63.49% over a sampled interval. No swap growth or database spill was observed. | Preserve two warehouse sessions. Measure client, VM, working-set pressure, spill, BI refresh and competing work over longer runs. The earlier simple p95 breach remains open. |
| Inference | [R11](handoffs/R11.md) measured 17,031 MiB peak VRAM on both cold starts of the 4B BF16 worker. Windows reported 3,444 MiB remaining by the same host counter. The paired run peaked at 20,923 MiB host RAM. Both native FP8 arithmetic controls used no model weights. | Retain one model, one active sequence, 6,144 input and 2,048 reserved output. The single [K21](handoffs/K21.md) generation used 400 input and 64 output tokens. Require K25, K26, sustained demand and failure measurements before sizing. |
| Recovery | The application, both analytical stores and BI share one host. The gateway and sole proposed model share the other. | K38 must inventory actual site dependencies. Either host can break the integrated path. No redundancy credit. |

A future production request should attach observed demand including calls per turn and refresh traffic, minimum qualified per-replica rate, measured CPU, RAM, VRAM, storage growth and restore throughput, post-loss capacity in every pool and independent placement. Use [chapter 7](../../docs/07-Hardware.md) and [MAC-R15-001](handoffs/R15.md). Request pricing, count and authorization only from those measurements. The current evidence supplies no defensible production quantity.
