"""K27 synthetic read-only probe. No endpoint, secrets or application routes by default."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from checks.identities import INDIA, TENANT, VIEWER
from src.kestrel.domain.identity import Principal

LIMIT = 256 * 1024
BINDINGS = {
    INDIA: ("business_analyst", "india:v1", "kestrel_india", "KestrelIndia"),
    VIEWER: ("restricted_viewer", "viewer:v1", "kestrel_viewer", "KestrelViewer"),
}


class Unverified(Exception):
    """Fixed reason codes only. Never include remote text."""


def require(ok, reason):
    if not ok:
        raise Unverified(reason)


@dataclass(frozen=True)
class Fixture:
    origin: str
    database: int
    dataset: int
    chart: int
    table: str
    schema: str

    def __post_init__(self):
        url = urlsplit(self.origin)
        require(
            url.scheme == "https"
            and url.hostname
            and not url.username
            and not url.password
            and self.origin == "https://" + url.netloc
            and "@" not in url.netloc
            and str(httpx.URL(self.origin)) == self.origin,
            "origin",
        )
        for value in (self.database, self.dataset, self.chart):
            require(type(value) is int and value > 0, "object_id")
        require(self.table and self.schema, "dataset_mapping")


def binding(p: Principal, expected, revision):
    role, scope, name, extra = BINDINGS[expected]
    require(
        p.tenant_id == TENANT
        and p.principal_id == expected
        and p.role == role
        and p.scope_ref == scope
        and revision
        and p.policy_revision == revision
        and p.expires_at > datetime.now(UTC)
        and p.allows("view_dashboard"),
        "local_policy",
    )
    return name, extra


def distinct(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, "duplicate_key")
        result[k] = v
    return result


def read(client, path, denied=False):
    with client.stream("GET", "/api/v1/" + path) as response:
        if denied:
            require(response.status_code in (403, 404), "viewer_access_unverified")
        else:
            require(response.status_code == 200, "read_failed")
        require(response.headers.get("content-encoding", "identity") == "identity", "media")
        data = bytearray()
        for chunk in response.iter_bytes(8192):
            require(len(data) + len(chunk) <= LIMIT, "oversize")
            data.extend(chunk)
        if denied and not data:
            return response.status_code
        require(
            response.headers.get("content-type", "").split(";")[0].strip() == "application/json", "media"
        )
        doc = json.loads(data, object_pairs_hook=distinct)
        if denied:
            require(
                doc in ({"message": "Forbidden"}, {"message": "Not found"}, {"message": "Not Found"}),
                "denial_body",
            )
            return response.status_code
        require(type(doc) is dict and type(doc.get("result")) is dict, "shape")
        return doc["result"]


def same_id(value, expected):
    return type(value) is int and value == expected


def check(fixture, resolve, revisions, tokens, *, transport=None):
    """Use server-selected fixture, current principal resolver and independently issued tokens."""
    require(tokens[INDIA] and tokens[VIEWER] and tokens[INDIA] != tokens[VIEWER], "session_pair")
    ids = {}
    denials = []
    try:
        for who in (INDIA, VIEWER, INDIA):

            def current(who=who):
                return binding(resolve(who), who, revisions[who])

            name, role = current()
            with httpx.Client(
                base_url=fixture.origin,
                transport=transport,
                trust_env=False,
                follow_redirects=False,
                timeout=3,
                headers={
                    "Authorization": "Bearer " + tokens[who],
                    "Accept-Encoding": "identity",
                    "Accept": "application/json",
                    "Cache-Control": "no-store",
                },
            ) as client:
                me = read(client, "me/")
                uid = me.get("id")
                require(
                    type(uid) is int
                    and uid > 0
                    and me.get("username") == name
                    and me.get("is_active") is True
                    and me.get("is_anonymous") is False
                    and me.get("groups") == [],
                    "identity",
                )
                require(
                    ids.setdefault(who, uid) == uid and len(set(ids.values())) == len(ids),
                    "session_pair",
                )
                roles = read(client, "me/roles/").get("roles")
                require(type(roles) is dict and set(roles) == {"Gamma", role}, "roles")
                for kind, key in (("dataset", fixture.dataset), ("chart", fixture.chart)):
                    current()
                    row = read(client, f"{kind}/{key}", who == VIEWER)
                    if who == VIEWER:
                        denials.append(row)
                        continue
                    require(same_id(row.get("id"), key), "object_id")
                    if kind == "dataset":
                        require(
                            same_id(row["database"]["id"], fixture.database)
                            and row.get("table_name") == fixture.table
                            and row.get("schema") == fixture.schema
                            and "sql" in row
                            and row["sql"] in (None, ""),
                            "dataset_mapping",
                        )
                    else:
                        require(
                            same_id(row.get("datasource_id"), fixture.dataset)
                            and row.get("datasource_type") == "table",
                            "chart_mapping",
                        )
                current()
    except (httpx.HTTPError, ValueError, KeyError, TypeError, RecursionError):
        raise Unverified("unusable_response") from None
    return tuple(denials)
