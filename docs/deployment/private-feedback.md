# Private corrections on interactive responses

In a release with **Report an issue**, open an answer, clarification or unsupported response. Select one or more categories. Describe the expected behavior in up to 300 characters if useful. Omit names, secrets, SQL and private data. Only use the authorized synthetic workspace. The report stays attached to that single response. For an unresolved request, leave it untouched and report the approximate time and symptom to the operator.

## Save and reconcile

The analyst must still be authorized to read the result and analyze its source. The interactive feedback action uses the existing submitFeedback authorization, scoped to a dynamic command. PostgreSQL rejects access through a different owner, an archived thread or a stale policy. The application also checks the current warehouse snapshot and scope. There is one report per response. An identical ID and body have the same receipt. Changed inputs or a second ID conflict. If the connection drops, reopen the conversation. A **Reported** line confirms the categories. Do not repeat an uncertain submission.

The optional comment is available for the private review only. It never goes to the GPU or the ordinary history, dashboard, log or evaluation export. The form clears on close or sign-out. Report visibility ends with access to the source response. Original data follows the current private development retention policy. No external notifications are sent.

## Review and rollback

An authorized operator verifies the report against permitted data and source definitions, then checks an independent review record. Record a reviewed annotation using `apps.interactive.feedback.review` in a protected control-owner transaction. Supply the original scope and report, the next sequential revision, a unique review reference and a short verified explanation. The UI labels the correction separately. Numerical answers, prior SQL, analytical state and dashboards remain unchanged.

To withdraw an annotation, append the next revision with a fresh reference and `explanation=None`. An older correction cannot resurface automatically. To restore one, verify it again and add a new reviewed revision. Global metric or policy changes require separate review. For a release rollback, retain the additive tables and select the previous closed application snapshot. The [QA verification](../../checks/interactive_feedback.py) is restricted to a separate rollback-only database transaction.
