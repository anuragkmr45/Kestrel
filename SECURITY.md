# Security and private reporting

Treat all Kestrel data as private unless explicitly approved for distribution. Record a problem in the authorized internal review channel using the task ID, affected version, impact and a synthetic reproduction. Keep credentials, personal information, raw queries, result cells and model transcripts out of reports and telemetry. Do not file a public issue.

Use the synthetic profile on loopback only. Keep development overrides in ignored files or process environments. Inject secrets at runtime and never use browser-exposed environment variables for service tokens. Do not disable TLS verification, alter restricted SSH or relax host security to obtain dependencies. The GPU host never receives database credentials.

If an exposure is suspected, stop the affected path, withhold the branch and any bundle from distribution, preserve evidence privately and notify the accountable owner through the approved channel. Request credential revocation and independent review. Reconcile outstanding effects before resuming. Never retry an uncertain write, rewrite shared history or publish a remediation without authorization.
