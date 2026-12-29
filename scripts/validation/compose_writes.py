"""R12 private chart loss. No retry, durable BI write or user control of a request."""

import asyncio
import json
from decimal import Decimal
from uuid import uuid4

from scripts.validation.compose_core import require
from scripts.validation.compose_drafts import counts, prepared, sql
from scripts.validation.project import ROOT, disposable, loopback
from src.kestrel.adapters.bi_draft import comparison
from src.kestrel.adapters.superset import Tile


def run_probe(run, phase, *, reject=None):
    result = run("run", "--rm", "--no-deps", "-T", "bi-check", "apps.bi_loss", phase, check=False)
    if reject:
        require(result.returncode != 0 and reject in result.stderr, "closed observation")
        return
    if result.returncode:
        where = next(
            (x.decode() for x in result.stderr.splitlines() if x.startswith(b"R12 refused")), "observer"
        )
        raise RuntimeError(where)
    require(len(result.stdout) < 1024, "bounded observation")
    return json.loads(result.stdout)


def reserve(run, name):
    actor, dataset = map(
        int,
        sql(
            run,
            "bi-db",
            """SELECT u.id,t.id FROM ab_user u CROSS JOIN tables t
         WHERE u.username='kestrel_india' AND t.table_name='sales' LIMIT 2""",
        ).split(b"|"),
    )
    tile = Tile(uuid4(), dataset, actor, "bar")
    statement = (ROOT / "scripts/validation/permit.sql").read_text().replace(
        "-- INSERT REVIEWED AUTHORITY VIEW", (ROOT / "deploy/docker/superset/authority.sql").read_text()
    )
    require(
        sql(
            run,
            "bi-db",
            statement,
            project=name,
            marker=tile.operation,
            actor=actor,
            dataset=dataset,
            digest=tile.digest,
        )
        == b"1",
        "one reserved",
    )
    return tile


async def verify(trial):
    run = trial.compose
    async with prepared(trial, ("/opt/kestrel/read_profile.py",)) as (api, pair, saved):
        tile = reserve(run, trial.name)
        require(saved == await comparison(api, *pair), "source")
        require(run_probe(run, "lose") == {"dropped": True}, "dropped")
        require(counts(run) == b"2|0|0|2", "one effect after loss")
        require(
            sql(
                run,
                "bi-db",
                """UPDATE qa_write.permit SET state='unknown'
              WHERE state='dispatching' AND digest=:'digest' RETURNING 1""",
                digest=tile.digest,
            )
            == b"1",
            "state",
        )
        print(
            "PASS R12 reserved, dispatched once, response dropped. One new chart. Unknown.", flush=True
        )
        # Run a new process with separate logins and no reference from the previous response.
        result = run_probe(run, "inspect")
        saved.match(
            [
                dict(product_id=p, inr_2025=Decimal(a), inr_2024=Decimal(b))
                for p, a, b in result["series"]
            ]
        )
        require(result["direct"] in (403, 404) and result["data"] in (403, 404), "denials")
        print(
            "PASS R12 five independent lookups, exact private chart, 350/180. Viewer direct/data",
            result["direct"],
            result["data"],
            "discovery empty.",
            flush=True,
        )
        require(counts(run) == b"2|0|0|2", "no repeat")
        require(
            sql(
                run,
                "bi-db",
                """SELECT qa_write.consume(project,actor,digest)
                   FROM qa_write.permit WHERE state='unknown'""",
            )
            == b"f",
            "unused write required",
        )
        require(
            sql(
                run,
                "bi-db",
                """UPDATE slices SET description='Changed by synthetic operator'
                  WHERE uuid=(SELECT marker FROM qa_write.permit) RETURNING 1""",
            )
            == b"1",
            "mutation",
        )
        run_probe(run, "inspect", reject=b"changed_chart")
        sql(run, "bi-db", "UPDATE ab_user SET active=false WHERE username='kestrel_india'")
        run_probe(run, "inspect", reject=b"ambiguous_or_stale")
        require(
            sql(run, "bi-db", "SELECT state FROM qa_write.permit") == b"unknown"
            and counts(run) == b"2|0|0|2",
            "unsettled",
        )
        print(
            "PASS R12 altered definition and stale grant held. No retry, publication or persistence.",
            flush=True,
        )


if __name__ == "__main__":
    with disposable(
        "compose.drafts.yaml", "compose.write-test.yaml", KESTREL_WEB_PORT=loopback()
    ) as trial:
        asyncio.run(verify(trial))
