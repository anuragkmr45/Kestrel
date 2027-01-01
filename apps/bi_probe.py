"""Independent read-only acceptance from a private observer container."""

import json
import ssl
import sys
from pathlib import Path

import httpx
import psycopg

from checks.bi_grants import review
from checks.bi_visibility import INDIA, VIEWER, Fixture, Unverified, check, login, require
from src.kestrel.deployment import PORT, socket_path
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.store import service_pool

SHARED = Path("/run/kestrel/bi-client")


def connection():
    for name in ("issuer.crt", "worker.key", "worker.crt", "binding", "bi.sock"):
        f = SHARED / name
        require(
            not f.is_symlink()
            and f.stat().st_uid == 1000
            and not f.stat().st_mode & 0o007
            and f.stat().st_size <= 8192,
            "private_bi",
        )
    ctx = ssl.create_default_context(cafile=SHARED / "issuer.crt")
    ctx.load_cert_chain(SHARED / "worker.crt", SHARED / "worker.key")
    value = json.loads((SHARED / "binding").read_bytes())
    fixture = Fixture(
        "https://127.0.0.1", *value["ids"], "sales", "bi_fixture", value["deployment"], "KestrelRead"
    )
    return fixture, ctx, dict(zip((INDIA, VIEWER), value["identities"], strict=True))


def transport(ctx):
    return httpx.HTTPTransport(verify=ctx, uds=str(SHARED / "bi.sock"), trust_env=False, retries=0)


def exercise():
    fixture, ctx, passwords = connection()
    with (
        psycopg.connect(
            host=str(socket_path("k_bi_review")),
            port=PORT,
            user="k_bi_review",
            dbname="kestrel_bi_meta",
            autocommit=True,
            connect_timeout=3,
        ) as meta,
        service_pool("k_api") as pool,
    ):
        require(
            meta.execute("""SELECT current_user='k_bi_review' AND current_setting('transaction_read_only')='on'
            AND NOT has_table_privilege(current_user,'public.ab_user','select')""").fetchone()
            == (True,),
            "observer",
        )
        issuer = SyntheticIssuer(environment="development")
        resolver = Identity(issuer, pool)
        local = {INDIA: issuer.issue("synthetic-india"), VIEWER: issuer.issue("synthetic-viewer")}

        def resolve(who):
            return resolver.resolve(local[who], "getDashboard")

        revisions = {who: resolve(who).policy_revision for who in local}

        def operator(who):
            return review(meta, who, fixture, revisions[who], "/run/kestrel/warehouse", PORT)

        # Deny unexpected account, role and connector changes before issuing either token.
        for who in local:
            operator(who)
        tokens = {
            who: login(fixture, ctx, who, passwords.pop(who), transport=transport(ctx)) for who in local
        }
        denials = check(
            fixture, resolve, revisions, tokens, operator_review=operator, transport=transport(ctx)
        )
        with httpx.Client(
            base_url=fixture.origin, transport=transport(ctx), timeout=3, trust_env=False
        ) as c:
            c.headers["Authorization"] = "Bearer " + tokens[INDIA]
            for path in ("chart/", "dashboard/", "sqllab/execute/"):
                require(c.post("/api/v1/" + path, json={}).status_code == 405, "writable_route")
        print(
            "PASS K27 independent grants, two authenticated users, discovery, owner repeat, viewer",
            *denials,
        )


if __name__ == "__main__":
    try:
        exercise()
    except Exception as error:
        print(
            "BI probe failed",
            type(error).__name__,
            str(error) if isinstance(error, Unverified) else "",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
