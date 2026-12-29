"""Bind a sales turn to the current approved semantic release before any dispatch."""


def require_sales(c, row, *, pin=False):
    # All publisher transactions take the exclusive side. Do not retain this
    # lock across warehouse, model or dashboard calls.
    c.execute("SELECT pg_advisory_xact_lock_shared(196023,20)")
    active = c.execute(
        """SELECT catalogue_id FROM catalogue_releases
           WHERE tenant_id=%s AND domain='sales' AND status='active'
             AND source_revision='synthetic-sales-v2' AND sales_evidence(catalogue_id)""",
        (row["tenant_id"],),
    ).fetchone()
    if not active:
        raise PermissionError("evidence_unavailable")
    release = active[0]
    if row["catalogue_id"] is None and pin:
        if row["checkpoint"].get("catalogue_id") is not None:
            raise PermissionError("stale_catalogue")
        if (
            c.execute(
                """UPDATE turns SET catalogue_id=%s WHERE tenant_id=%s AND turn_id=%s
               AND catalogue_id IS NULL""",
                (release, row["tenant_id"], row["turn_id"]),
            ).rowcount
            != 1
        ):
            raise PermissionError("changed_catalogue")
        row["catalogue_id"] = release
    if row["catalogue_id"] != release or row["checkpoint"].get("catalogue_id", str(release)) != str(
        release
    ):
        raise PermissionError("changed_catalogue")
    return release
