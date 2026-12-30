# Reviewed analytical guidance

Choose **Explore data** and search a table, view or metric. **Metrics** shows the certified definition, operation, inputs, unit, currency field and calendar details. The display lists up to eight inputs and states how many additional inputs are present. **Reviewed notes** shows examples, explanations of calculations, patterns, rules and lineage for the selected source. Search within that source. Four notes fit on each page. An empty list means that no current review is available for that scope or topic.

The application treats notes as reading material. A fiscal policy in a note cannot change the compiler's calendar. An unavailable fiscal calculation requires clarification. Nothing in this repository authorizes an expression, a relationship, model input or a data grant. Only the synthetic warehouse and already published metadata are in scope.

## Publishing a review

Use the existing offline warehouse publisher transaction in the isolated development project. Never edit the personal database during a live interval. The additive `guidance.sql` extension is installed once by `apps.interactive.install`. Check that the catalogue is current. The [rollback-only example](../../checks/interactive_guidance.py) exercises the entire process on synthetic data under the check project guard.

1. An independent evaluator allocates a stable family for an example and its paraphrases. Use `guidance.reserve` before writing the first version. A reserved evaluation family can contain no runtime note. Do not copy holdout questions, variants, expected rows or private feedback. A reviewer must check for semantic overlap across families. The database cannot recognize a mislabeled paraphrase.
2. Prepare a `Review` with a nonpersonal author reference, business owner, review record, applicability, expiry within the source grant and optional freshness, exception and fiscal context. Retain the authoritative owner approval outside the application. Supply one to six current sources. Use the selected relation IDs, required columns, certified metric names and versions and the exact edges for joins. A lineage note may describe the origin of a projection without implying a join.
3. Call `propose` under the warehouse owner. Store the returned review reference privately. No reader sees a draft. The publisher binds referenced objects, fields, implied calculation inputs, approved paths, account and scope. Each new family revision has the next version number.
4. A different reviewer checks the proposed text, references, business scope, applicability and lack of private material. Record the documented decision with `decide`. The author and reviewer labels must differ. The operator verifies real reviewer identities against the independent approval record. Application roles cannot publish. Never turn a user report or a model suggestion directly into a rule.
5. Check visibility as the authorized analyst and denial under an unrelated scope. Recheck the selected page and a permitted definition. Do not expose internal reference identifiers or raw runtime evidence.

## Withdrawal and rollback

Use `decide(..., withdraw=True)` to withdraw the active revision. The old version stays superseded. Restoring an earlier explanation requires a new version and review against the current metadata. Expiry, a changed scope or a missing bound document prevents display. A changed publication stamp invalidates the old binding even if access is later restored. Only current relationships qualify. A dirty catalogue blocks discovery until the existing incremental refresh is complete.

To roll back the application, keep the installed additive extension and select the prior closed application snapshot through the existing release procedure. Do not alter migration digests, historical observations or personal volumes.
