# K37 · Equipment assessment for the project owner

**Recommendation for synthetic development — retain the two current hosts.** No purchase, paid service or capacity increase requested. Do not use this assessment as a production sizing order.

| Resource | Current observations | Constraint on sizing |
|---|---|---|
| Application and warehouse | In mac-host-01 the largest combined container sample was 803.5 MiB. At 20 users the host CPU averaged 42.51% by observed ticks and peaked at 63.49% over a sampled interval. No swap growth or database spill was observed. | Preserve two warehouse sessions. Measure client, VM, working-set pressure, spill, BI refresh and competing work over longer runs. The earlier simple p95 breach remains open. |
| Inference | Windows GPU-K19-REPEAT-004 reported native BF16 and 19,243 of 20,474 MiB free in a **no-model** device check. GPU-K21-008 measured a 330 MiB hypothetical planner boundary. | Neither observation measures a resident engine. Keep 8,192 total, 6,144 input, 2,048 output, one generation and one model. Require K19, R08, K21 and K26 before recommending serving hardware. |
| Recovery | The application, both analytical stores and BI share one host. The gateway and sole proposed model share the other. | K38 must inventory actual site dependencies. Either host can break the integrated path. No redundancy credit. |

A future production request should attach observed demand including calls per turn and refresh traffic, minimum qualified per-replica rate, measured CPU, RAM, VRAM, storage growth and restore throughput, post-loss capacity in every pool and independent placement. Use [chapter 7](../../docs/07-Hardware.md) and [MAC-R15-001](handoffs/R15.md). Request pricing, count and authorization only from those measurements. The current evidence supplies no defensible production quantity.
