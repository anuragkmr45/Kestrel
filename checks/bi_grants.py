"""Independent operator check of K27 synthetic grants. No Superset HTTP data is trusted here."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

from checks.bi_visibility import BINDINGS, INDIA, GrantReview, require

ALLOWED = [
    ["can_read", "Chart"],
    ["can_read", "CurrentUserRestApi"],
    ["can_read", "Dataset"],
]


def connector(uri, socket, port):
    parsed = urlsplit(uri)
    require(
        parsed.scheme == "postgresql+psycopg2"
        and parsed.netloc == "k_bi_reader@"
        and parsed.path == "/kestrel_warehouse"
        and not parsed.fragment
        and parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
        == {"host": [socket], "port": [str(port)], "connect_timeout": ["4"]},
        "operator_source",
    )


def review(meta, who, fixture, revision, socket, port):
    _, _, username, role = BINDINGS[who]
    with meta.transaction():
        meta.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        meta.execute("SET LOCAL statement_timeout='1s'")
        # Require the observed role membership graph and the ownership graph independently.
        accounts = meta.execute(
            """SELECT u.id,u.username,u.active,EXISTS(
                SELECT 1 FROM ab_user_group ug WHERE ug.user_id=u.id)
            FROM ab_user u ORDER BY u.username LIMIT 3"""
        ).fetchall()
        require(
            len(accounts) == 2
            and {r[1] for r in accounts} == {v[2] for v in BINDINGS.values()}
            and all(r[2] and not r[3] for r in accounts),
            "operator_accounts",
        )
        ids = {row[1]: row[0] for row in accounts}
        uid = ids[username]
        owner = ids[BINDINGS[INDIA][2]]
        rows = meta.execute(
            """
            SELECT r.name,p.name,v.name FROM ab_user_role ur JOIN ab_role r ON r.id=ur.role_id
            LEFT JOIN ab_permission_view_role pr ON pr.role_id=r.id
            LEFT JOIN ab_permission_view pv ON pv.id=pr.permission_view_id
            LEFT JOIN ab_permission p ON p.id=pv.permission_id LEFT JOIN ab_view_menu v ON v.id=pv.view_menu_id
            WHERE ur.user_id=%s ORDER BY r.name,p.name,v.name LIMIT 6""",
            (uid,),
        ).fetchall()
        roles = {}
        for key, p, name in rows:
            active = roles.setdefault(key, [])
            if p is not None or name is not None:
                active.append([p, name])
        permission = f"[KestrelSynthetic].[{fixture.table}](id:{fixture.dataset})"
        expected = [["datasource_access", permission]] if who == INDIA else []
        require(roles == {"KestrelRead": ALLOWED, role: expected}, "operator_permissions")
        require(
            meta.execute("""SELECT NOT EXISTS (SELECT FROM ab_permission_view_role pr
            JOIN ab_role r ON r.id=pr.role_id WHERE r.name='Public')""").fetchone()
            == (True,),
            "operator_public",
        )
        sources = meta.execute("""SELECT id,sqlalchemy_uri FROM dbs WHERE database_name='KestrelSynthetic'
            AND NOT expose_in_sqllab AND NOT allow_file_upload AND NOT allow_dml
            AND NOT allow_ctas AND NOT allow_cvas AND NOT impersonate_user
            AND encrypted_extra IS NULL AND password IS NULL AND length(sqlalchemy_uri)<1024
            AND extra::jsonb->'engine_params'='{}'::jsonb LIMIT 2""").fetchall()
        require(len(sources) == 1 and sources[0][0] == fixture.database, "operator_connector")
        connector(sources[0][1], socket, port)
        require(
            meta.execute(
                """SELECT id FROM tables WHERE database_id=%s AND table_name=%s
            AND schema=%s AND coalesce(sql,'')='' AND catalog IS NULL LIMIT 2""",
                (fixture.database, fixture.table, fixture.schema),
            ).fetchall()
            == [(fixture.dataset,)],
            "operator_dataset",
        )
        require(
            meta.execute(
                """SELECT id FROM slices WHERE datasource_id=%s AND datasource_type='table'
            AND viz_type='table' LIMIT 2""",
                (fixture.dataset,),
            ).fetchall()
            == [(fixture.chart,)],
            "operator_chart",
        )
        require(
            meta.execute(
                "SELECT user_id FROM sqlatable_user WHERE table_id=%s LIMIT 2", (fixture.dataset,)
            ).fetchall()
            == [(owner,)]
            and meta.execute(
                "SELECT user_id FROM slice_user WHERE slice_id=%s LIMIT 2", (fixture.chart,)
            ).fetchall()
            == [(owner,)],
            "operator_owners",
        )
    return GrantReview(
        fixture,
        username,
        uid,
        revision,
        datetime.now(UTC) + timedelta(seconds=3),
        (),
        True,
        roles,
        {"datasource_access": [permission]} if who == INDIA else {},
    )
