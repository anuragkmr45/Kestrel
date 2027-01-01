# IS-068 v2 offline review

This text-only patch is for review. It is not deployed and does not alter current runtime behavior. Apply it only after verifying the exact base, Windows dependency, and frozen v1 layer in `MANIFEST.txt`.

The v2 adapter preserves the current Mac Bridge's original typed `Context` and authorization `Fragment` for existing completion parsing, context equality, and database answer execution. It serializes a bounded v4 model input containing the same original question and authorized projection plus only relevant approved aliases. The trusted snapshot is retained out of band on Mac and is not presented as fresh merely because the GPU parser sees a matching snapshot label.

The current Mac integrated contract suite passes 452 cases, and an independent integrated candidate run including the 33 v2 cases passed all 485. This does not establish Windows tokenizer behavior, actual GPU inference, or browser acceptance. Keep the patch inactive pending the listed peer and caller gates.
