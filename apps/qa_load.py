"""Fixed K36 principals. Only disposable, isolated synthetic stages may select them."""

import os
import re
from dataclasses import dataclass
from uuid import UUID

import psycopg

from checks.identities import TENANT, add_subject

STAGES = (1, 5, 10, 20)


@dataclass(frozen=True, slots=True)
class Profile:
    role: str
    subject: str
    owner: UUID


def roster():
    value = os.environ.get("KESTREL_QA_USERS")
    if value is None:
        return ()
    if (
        value not in {str(n) for n in STAGES}
        or not re.fullmatch("kestrel-qa-[0-9a-f]{16}", os.environ.get("KESTREL_QA_PROJECT", ""))
        or os.environ.get("KESTREL_RUNTIME") != "compose_synthetic"
        or os.environ.get("KESTREL_DATA_CLASS") != "synthetic_only"
        or os.environ.get("KESTREL_ENVIRONMENT") != "development"
        or os.environ.get("KESTREL_DASHBOARDS", "off") != "off"
        or os.environ.get("INFERENCE_MODE") not in ("mock", "paired-qa")
        or os.environ.get("KESTREL_OBSERVE") != "local"
    ):
        raise RuntimeError("Invalid disposable load profile")
    return tuple(
        Profile(f"load-{n:02d}", f"synthetic-load-{n:02d}", UUID(f"40000000-0000-4000-8000-{n:012d}"))
        for n in range(1, int(value) + 1)
    )


def owners():
    return tuple((TENANT, p.owner) for p in roster())


def seed():
    from apps.migrate import DATABASE, admin, expect

    profiles = roster()
    expect(profiles, "Explicit stage required")
    # Only the one-shot setup role can connect as installer. Refuse modified
    # data, partial stages or reuse. The launcher never selects existing volumes.
    with (
        admin("control", DATABASE["control"]) as control,
        admin("warehouse", DATABASE["warehouse"]) as warehouse,
        control.transaction(),
        warehouse.transaction(),
    ):
        for db in (control, warehouse):
            db.execute("SELECT pg_advisory_xact_lock(196023,6)")
        expect(
            control.execute("""SELECT NOT EXISTS(SELECT FROM kestrel.threads)
            AND (SELECT count(*) FROM (SELECT FROM kestrel.principals LIMIT 7) p)=6
            AND NOT EXISTS(SELECT FROM kestrel.principals WHERE subject LIKE 'synthetic-load-%')""").fetchone()
            == (True,),
            "Fresh control required",
        )
        expect(
            warehouse.execute("""SELECT NOT EXISTS(SELECT FROM kestrel_jobs.receipts)
            AND (SELECT count(*) FROM (SELECT FROM sales_source.grants LIMIT 5) g)=4""").fetchone()
            == (True,),
            "Fresh warehouse required",
        )
        for profile in profiles:
            add_subject(
                control, profile.subject, principal=profile.owner, rights=(True, True, False, False)
            )
            warehouse.execute(
                """INSERT INTO sales_source.grants
                    (tenant_id,principal_id,scope_ref,country) VALUES (%s,%s,'india:v1','India')""",
                (TENANT, profile.owner),
            )
    print("READY", len(profiles))


if __name__ == "__main__":
    try:
        seed()
    except (RuntimeError, ValueError, OSError, psycopg.Error):
        raise SystemExit("Load fixture unavailable") from None
