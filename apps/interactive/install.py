"""Private interactive extension. Only on the new, separate Compose stores."""

import os
import re
import sys
from hashlib import sha256
from pathlib import Path

from apps import migrate
from apps.session import SUBJECTS
from src.kestrel.deployment import require_runtime
from src.kestrel.http.auth import ISSUER


def profile():
    name = os.environ.get("KESTREL_INTERACTIVE", "")
    if (
        not re.fullmatch("kestrel-live(?:-(check|proof)-[a-f0-9]{12})?", name)
        or os.environ.get("INFERENCE_MODE") != "interactive"
        or any(
            k in os.environ for k in ("KESTREL_QA_PROJECT", "KESTREL_DRAFT_PROJECT", "KESTREL_QA_USERS")
        )
    ):
        raise RuntimeError("Dedicated interactive project required")
    return "local_test" if name.startswith("kestrel-live-check-") else "live"


BASE = Path(__file__).parent


def operator_id(c):
    key = c.execute("SELECT tenant_id,owner_id FROM kestrel.live_operator").fetchone()
    if not key:
        raise PermissionError("Session unconfigured")
    return key


def seed(c, files):
    raw = [(BASE / file).read_bytes() for file in files]
    marker = "interactive-v3-" + sha256(b"\x00".join(raw)).hexdigest()
    c.execute("SELECT pg_advisory_xact_lock(196023,55)")
    old = c.execute(
        "SELECT id FROM installation.seeds WHERE id LIKE 'interactive-v3-%' LIMIT 2"
    ).fetchall()
    if old:
        migrate.expect(old == [(marker,)], "Unrecognized interactive store")
        return False
    for file in raw:
        c.execute(file.decode())
    c.execute("INSERT INTO installation.seeds(id) VALUES(%s)", (marker,))
    return True


def extension(c, name):
    """Install an additional, immutable revision under the original publisher lock."""
    raw = (BASE / (name + ".sql")).read_bytes()
    prefix = "interactive-" + name + "-"
    digest = prefix + sha256(raw).hexdigest()
    existing = c.execute(
        "SELECT id FROM installation.seeds WHERE id LIKE %s LIMIT 2", (prefix + "%",)
    ).fetchall()
    if existing:
        migrate.expect(existing == [(digest,)], "Unexpected interactive extension")
        return False
    c.execute(raw.decode())
    c.execute("INSERT INTO installation.seeds(id) VALUES (%s)", (digest,))
    return True


def install(c):
    with c.transaction():
        c.execute("SET LOCAL ROLE k_control_owner")
        c.execute("SET LOCAL search_path=pg_catalog")
        if seed(c, ("store.sql",)):
            migrate.expect(
                c.execute("SELECT NOT EXISTS (SELECT FROM kestrel.threads LIMIT 1)").fetchone()
                == (True,),
                "A new workspace is required",
            )
            count = c.execute(
                """INSERT INTO kestrel.live_operator(tenant_id,owner_id,scope_ref)
                 SELECT p.tenant_id,p.principal_id,e.scope_ref FROM kestrel.principals p
                 JOIN kestrel.entitlements e USING (tenant_id,principal_id)
                 WHERE p.issuer=%s AND p.subject=%s AND p.disabled_at IS NULL
                 AND e.role_name='business_analyst' AND e.can_analyze AND e.read_result""",
                (ISSUER, SUBJECTS["analyst"]),
            ).rowcount
            migrate.expect(count == 1, "Ambiguous workspace subject")
        extension(c, "resident")
        extension(c, "terminal")
        extension(c, "isolation")
        extension(c, "freeze")
        extension(c, "feedback")
        extension(c, "feedbackscope")
        extension(c, "cardmeasure")
        extension(c, "holds")
        return c.execute("SELECT tenant_id,owner_id,scope_ref FROM kestrel.live_operator").fetchone()


def search_index(c):
    """Install once inside the private publisher transaction. No grants on startup replay."""
    c.execute("SET LOCAL ROLE k_warehouse_owner")
    c.execute("SELECT pg_advisory_xact_lock(196023,58)")
    raw = (BASE / "search.sql").read_bytes()
    tag = "interactive-search-" + sha256(raw).hexdigest()
    installed = c.execute(
        "SELECT id FROM installation.seeds WHERE id LIKE 'interactive-search-%' LIMIT 2"
    ).fetchall()
    if not installed:
        c.execute(raw.decode())
        c.execute("INSERT INTO installation.seeds(id) VALUES(%s)", (tag,))
    else:
        migrate.expect(installed == [(tag,)], "Unexpected search release")
    added = extension(c, "discovery")
    notes = extension(c, "guidance")
    bound = extension(c, "guidekeys")
    members = extension(c, "members")
    return not installed or added or notes or bound or members


def sync(c):
    search_index(c)
    c.execute((BASE / "sync.sql").read_text())
    migrate.expect(c.execute("SELECT NOT dirty FROM insight.epoch").fetchone() == (True,), "Unpublished")


def warehouse(c, subject):
    with c.transaction():
        c.execute("SET LOCAL search_path=pg_catalog")
        if seed(c, ("catalogue.sql", "fixtures/domains.sql")):
            c.execute(
                """INSERT INTO insight.subject(tenant,principal,scope,expires_at,locale,zone,can_inspect)
                   VALUES(%s,%s,%s,clock_timestamp()+interval '14 days','en-US','UTC',true)""",
                subject,
            )
            sync(c)
        elif search_index(c):
            sync(c)
        migrate.expect(
            c.execute("SELECT tenant,principal,scope FROM insight.subject").fetchone() == subject,
            "Warehouse subject changed",
        )


def ensure_core():
    """A resumed workspace must not replay initial GRANTs or invalidate its own snapshots."""
    for label, dbname in (("control", migrate.CONTROL), ("warehouse", migrate.WAREHOUSE)):
        with migrate.admin(label, "postgres") as c:
            present = c.execute(
                "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=%s", (dbname,)
            ).fetchone()
        if not present:
            migrate.prepare(label)
            continue
        migrate.expect(present == (migrate.OWNER[dbname],), "Database owner changed")
        with migrate.admin(label, dbname) as c:
            installed = c.execute(
                "SELECT path,digest FROM installation.ledger ORDER BY version"
            ).fetchall()
            migrate.expect(
                installed == migrate.manifest(migrate.MIGRATIONS[dbname]), "Unexpected baseline"
            )
            for name, limit in migrate.ROLES[label].items():
                privileges = c.execute(
                    """SELECT rolcanlogin,rolconnlimit,
                      rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolinherit OR rolreplication
                      OR EXISTS(SELECT FROM pg_auth_members m WHERE m.member=r.oid)
                      FROM pg_roles r WHERE rolname=%s""",
                    (name,),
                ).fetchone()
                migrate.expect(privileges == (bool(limit), limit or -1, False), "Role changed")


if __name__ == "__main__":
    try:
        require_runtime(11003)
        profile()
        if sys.argv[1:] == ["refresh"]:
            with migrate.admin("warehouse", migrate.WAREHOUSE) as data, data.transaction():
                sync(data)
        elif not sys.argv[1:]:
            ensure_core()
            with migrate.admin("control", migrate.CONTROL) as control:
                account = install(control)
            with migrate.admin("warehouse", migrate.WAREHOUSE) as data:
                warehouse(data, account)
        else:
            raise ValueError("Unexpected operation")
        print("READY interactive synthetic stores")
    except Exception as exc:  # noqa: BLE001 - redact private migration diagnostics.
        print(
            "Interactive migration held",
            type(exc).__name__,
            getattr(exc, "sqlstate", None),
            file=sys.stderr,
        )
        raise SystemExit(1) from None
