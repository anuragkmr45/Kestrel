# K37 · Equipment assessment for the project owner

**Recommendation for synthetic development — retain the two current hosts.** No purchase, paid service or capacity increase requested. Do not use this assessment as a production sizing order.

| Resource | Current observations | Constraint on sizing |
|---|---|---|
| Application and warehouse | In mac-host-01 the largest combined container sample was 803.5 MiB. At 20 users the host CPU averaged 42.51% by observed ticks and peaked at 63.49% over a sampled interval. No swap growth or database spill was observed. | Preserve two warehouse sessions. Measure client, VM, working-set pressure, spill, BI refresh and competing work over longer runs. The earlier simple p95 breach remains open. |
| Inference | [R11](handoffs/R11.md) measured 17,031 MiB peak VRAM on both 4B BF16 starts. [K25](handoffs/K25.md) used 16,787 MiB peak VRAM and 19,649 MiB peak host RAM. Service median was 2,386.665 ms over ten generations. Maximum was 4,406.587 ms. | Retain one model and one active sequence with 6,144 input and 2,048 reserved output. Keep the 5,225.348 ms K32 gateway observation separate from end-to-end p95. R14 and sustained failure measurements remain open. |
| Challenger | Windows GPU-K26-004 at b793238 measured 16,755 MiB peak VRAM and 22,999 MiB peak RAM for 9B FP8. One correct answer, one unresolved and eight omitted. A separate 4B restoration verified normal and maximum-budget controls, peaking at 17,031 MiB VRAM. | Keep the 4B baseline. A single common answer cannot establish a speed or cost ranking. No second simultaneous model or further acquisition. |
| Recovery | The application, both analytical stores and BI share one host. The gateway and sole proposed model share the other. | K38 must inventory actual site dependencies. Either host can break the integrated path. No redundancy credit. |

A future production request should attach observed demand including calls per turn and refresh traffic, minimum qualified per-replica rate, measured CPU, RAM, VRAM, storage growth and restore throughput, post-loss capacity in every pool and independent placement. Use [chapter 7](../../docs/07-Hardware.md) and [MAC-R15-001](handoffs/R15.md). Request pricing, count and authorization only from those measurements. The current evidence supplies no defensible production quantity.
