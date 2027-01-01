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
    deployment: str
    base_role: str = "Gamma"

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
        require(self.deployment and self.table and self.schema, "dataset_mapping")
        require(self.base_role in ("Gamma", "KestrelRead"), "role_profile")


@dataclass(frozen=True, repr=False)
class GrantReview:
    """Trusted, short-lived operator input independent of both HTTP responses."""

    fixture: Fixture
    username: str
    uid: int
    policy: str
    expires: datetime
    groups: tuple[str, ...]
    direct_and_inherited_approved: bool
    roles: dict
    permissions: dict


def grants(roles):
    # Neither SQL joins nor the Superset serializer guarantee ordering.
    require(type(roles) is dict, "grant_review")
    checked = {}
    for role, values in roles.items():
        require(type(values) is list and len(values) <= 256, "grant_review")
        pairs = set()
        for pair in values:
            require(
                type(pair) is list
                and len(pair) == 2
                and all(type(s) is str and 0 < len(s) <= 256 for s in pair)
                and tuple(pair) not in pairs,
                "grant_review",
            )
            pairs.add(tuple(pair))
        checked[role] = pairs
    return checked


def approved(review, fixture, uid, name, revision, remote):
    require(
        isinstance(review, GrantReview)
        and review.fixture == fixture
        and review.username == name
        and same_id(review.uid, uid)
        and review.policy == revision
        and review.expires > datetime.now(UTC)
        and review.groups == ()
        and review.direct_and_inherited_approved is True
        and grants(review.roles) == grants(remote.get("roles"))
        and type(review.permissions) is dict
        and review.permissions == remote.get("permissions"),
        "grant_review",
    )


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


def read(client, path, denied=False, *, outer_id=None, discovery=None):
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
        require(type(doc) is dict, "shape")
        if discovery is not None:
            items = doc.get("result")
            require(
                type(items) is list
                and len(items) == len(discovery)
                and same_id(doc.get("count"), len(discovery))
                and all(
                    type(row) is dict and same_id(row.get("id"), key)
                    for row, key in zip(items, discovery, strict=True)
                ),
                "discovery",
            )
            if "ids" in doc:
                require(
                    type(doc["ids"]) is list
                    and len(doc["ids"]) == len(items)
                    and all(
                        same_id(value, key) for value, key in zip(doc["ids"], discovery, strict=True)
                    ),
                    "discovery",
                )
            return
        require(type(doc.get("result")) is dict, "shape")
        if outer_id is not None:
            require(same_id(doc.get("id"), outer_id), "outer_id")
        return doc["result"]


def same_id(value, expected):
    return type(value) is int and value == expected


def check(fixture, resolve, revisions, tokens, *, operator_review, transport=None):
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
                    and ("groups" not in me or me["groups"] == []),
                    "identity",
                )
                require(
                    ids.setdefault(who, uid) == uid and len(set(ids.values())) == len(ids),
                    "session_pair",
                )
                remote = read(client, "me/roles/")
                require(
                    same_id(remote.get("userId"), uid)
                    and remote.get("username") == name
                    and remote.get("isActive") is True
                    and remote.get("isAnonymous") is False
                    and ("groups" not in remote or remote["groups"] == []),
                    "role_identity",
                )
                roles = remote.get("roles")
                require(type(roles) is dict and set(roles) == {fixture.base_role, role}, "roles")
                for kind, key in (("dataset", fixture.dataset), ("chart", fixture.chart)):
                    current()
                    approved(operator_review(who), fixture, uid, name, revisions[who], remote)
                    if fixture.base_role == "KestrelRead":
                        read(client, kind + "/", discovery=() if who == VIEWER else (key,))
                        current()
                        approved(operator_review(who), fixture, uid, name, revisions[who], remote)
                    row = read(
                        client,
                        f"{kind}/{key}",
                        who == VIEWER,
                        outer_id=key if kind == "dataset" else None,
                    )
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
                approved(operator_review(who), fixture, uid, name, revisions[who], remote)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, RecursionError):
        raise Unverified("unusable_response") from None
    return tuple(denials)


def login(fixture, ctx, who, password, *, transport=None):
    with httpx.Client(
        base_url=fixture.origin,
        verify=ctx,
        transport=transport,
        trust_env=False,
        timeout=5,
        headers={"Accept-Encoding": "identity"},
    ) as client:
        with client.stream(
            "POST",
            "/api/v1/security/login",
            json={
                "username": BINDINGS[who][2],
                "password": password,
                "provider": "db",
                "refresh": False,
            },
        ) as response:
            require(
                response.status_code == 200
                and response.headers.get("content-encoding", "identity") == "identity",
                "session",
            )
            body = bytearray()
            for chunk in response.iter_bytes(4096):
                require(len(body) + len(chunk) <= 8192, "token_limit")
                body.extend(chunk)
            token = json.loads(body, object_pairs_hook=distinct)["access_token"]
            require(type(token) is str and token.isascii() and 32 <= len(token) <= 4096, "token")
            return token
