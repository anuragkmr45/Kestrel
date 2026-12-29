"""Synthetic principals for the isolated pilot. No passwords or signing material."""

from uuid import UUID, uuid4

from src.kestrel.http.auth import ISSUER

TENANT = UUID("10000000-0000-4000-8000-000000000001")
OTHER = UUID("10000000-0000-4000-8000-000000000002")
INDIA = UUID("30000000-0000-4000-8000-000000000001")
REGIONAL = UUID("30000000-0000-4000-8000-000000000002")
VIEWER = UUID("30000000-0000-4000-8000-000000000003")


def add_subject(
    admin,
    subject,
    *,
    tenant=TENANT,
    principal=None,
    scope="india:v1",
    role="business_analyst",
    rights=(True, True, True, True),
):
    principal = principal or uuid4()
    with admin.transaction():
        admin.execute(
            "INSERT INTO kestrel.principals VALUES (%s,%s,%s,%s)", (tenant, principal, ISSUER, subject)
        )
        admin.execute(
            """INSERT INTO kestrel.entitlements
            (tenant_id,principal_id,role_name,scope_ref,can_analyze,read_result,view_dashboard,edit_dashboard)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
            (tenant, principal, role, scope, *rights),
        )
    return principal


def seed(admin):
    with admin.transaction():
        add_subject(admin, "synthetic-india", principal=INDIA)
        add_subject(admin, "synthetic-regional", principal=REGIONAL, scope="regional:v1")
        add_subject(
            admin,
            "synthetic-viewer",
            principal=VIEWER,
            scope="viewer:v1",
            role="restricted_viewer",
            rights=(False, True, True, False),
        )
        add_subject(admin, "synthetic-other", tenant=OTHER, scope="other:v1")
        for role in ("administrator", "data_steward"):
            add_subject(
                admin,
                "synthetic-" + role.replace("_", "-"),
                role=role,
                scope="none:v1",
                rights=(False, False, False, False),
            )
