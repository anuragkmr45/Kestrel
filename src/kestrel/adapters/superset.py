"""Closed templates for the 6.1.0 private comparison. Only approved connector IDs go on the wire."""

import json
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from .bi_query import query


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def valid_id(number):
    return type(number) is int and 0 < number <= 2147483647


@dataclass(frozen=True, repr=False, slots=True)
class Tile:
    operation: UUID
    dataset: int
    owner: int
    kind: str

    def __post_init__(self):
        if not (
            type(self.operation) is UUID
            and self.operation.version == 4
            and valid_id(self.dataset)
            and valid_id(self.owner)
            and self.kind in ("bar", "horizontal_bar", "table")
        ):
            raise ValueError("unapproved_tile")

    @property
    def template(self):
        return "table" if self.kind == "table" else "bar"

    @property
    def query(self):
        return query(self.dataset, self.template)

    @property
    def body(self):
        form = json.loads(self.query)["form_data"]
        form.update(row_limit=6, order_by_cols=[encode(["rank_order", True])])
        if self.kind == "table":
            form.update(all_columns=["product_id", "inr_2025", "inr_2024"])
        else:
            form.update(
                x_axis="product_id",
                metrics=["inr_2025", "inr_2024"],
                orientation="horizontal" if self.kind == "horizontal_bar" else "vertical",
            )
        return {
            "uuid": str(self.operation),
            "slice_name": "India · Retained products (INR)",
            "description": "Kestrel 6.1.0 · Private comparison v1",
            "viz_type": form["viz_type"],
            "datasource_id": self.dataset,
            "datasource_type": "table",
            "owners": [self.owner],
            "params": encode(form),
            "query_context": self.query.decode("ascii"),
            "dashboards": [],
        }

    @property
    def payload(self):
        return encode(self.body).encode("ascii")

    @property
    def digest(self):
        return sha256(self.payload).hexdigest()

    def matches(self, found: dict, native: int):
        """Validate independent retrieval by UUID, owner and definition, never by display name."""
        if type(found) is not dict or not valid_id(native):
            return False
        owners = found.get("owners")
        expected = self.body
        return (
            valid_id(found.get("id"))
            and found["id"] == native
            and valid_id(found.get("datasource_id"))
            and type(owners) is list
            and len(owners) == 1
            and type(owners[0]) is dict
            and valid_id(owners[0].get("id"))
            and owners[0]["id"] == self.owner
            and found.get("is_managed_externally") is False
            and all(found.get(k) == v for k, v in expected.items() if k != "owners")
        )
