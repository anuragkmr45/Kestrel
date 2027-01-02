# A06 procurement spill qualification

PostgreSQL 17.12 executed the synthetic business query on one million orders and two million lines. The test used a disposable network-isolated container with 0.75 CPU, a 2 GiB memory cap, 32 MiB shared buffers, default work_mem, single-process query execution and a memory-backed data directory. Existing development databases were separate.

The baseline sorted 1,285,714 joined line rows using an external merge. Its order hash used eight batches. The top plan node reported 19,759 cumulative temporary blocks written. The revised query uses the indexed order ID to aggregate matching lines per order, filters out orders without lines and counts each qualifying order once. The regional totals remain separated by currency. The final sort handled nine groups in memory.

On the same database the revised EXPLAIN ANALYZE reported 2,377.975 ms and zero temporary blocks. All nine results matched the independent Python reference. Inserting a qualifying order without lines in a disposable transaction preserved those results. The existing plan validator passed with verbose EXPLAIN supplying qualified index operands. The correctness run used psql. This measures one isolated business workload and does not establish production latency, concurrency or the full catalogue and facts matrix.
