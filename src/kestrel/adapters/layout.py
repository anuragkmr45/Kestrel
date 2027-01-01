"""Render only the reviewed two-tile private Superset 6.1.0 layout. No user-native IDs."""

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from ..domain.dashboard import TITLE, Intent, Receipt, Spec, Step
from .superset import Tile, encode


@dataclass(frozen=True, slots=True, repr=False)
class Request:
    method: str
    path: str
    body: bytes

    @property
    def digest(self):
        return sha256((self.method + " " + self.path + "\n").encode() + self.body).hexdigest()


@dataclass(frozen=True, slots=True)
class Completed:
    intent: Intent
    receipt: Receipt


History = dict[Step, Completed]


def positions(marker: UUID, history: History):
    """Superset attaches persisted charts when positions are supplied to the layout update."""
    row = "ROW-" + marker.hex
    a, b = "CHART-bar", "CHART-table"
    positions = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
        "GRID_ID": {"type": "GRID", "id": "GRID_ID", "parents": ["ROOT_ID"], "children": [row]},
        row: {
            "type": "ROW",
            "id": row,
            "parents": ["ROOT_ID", "GRID_ID"],
            "children": [a, b],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        },
    }
    for name, key in ((a, "chart_bar"), (b, "chart_table")):
        entry = history[key]
        positions[name] = {
            "type": "CHART",
            "id": name,
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID", row],
            "meta": {
                "chartId": entry.receipt.native,
                "uuid": str(entry.intent.marker),
                "width": 6,
                "height": 52,
            },
        }
    return positions


def request(spec: Spec, step: Step, marker: UUID, history: History) -> Request:
    binding = spec.binding
    if step in ("draft", "layout"):
        data = {"dashboard_title": TITLE, "owners": [binding.owner], "roles": [], "published": False}
        if step == "draft":
            data.update(uuid=str(marker), slug="kestrel-" + marker.hex)
            return Request("POST", "/api/v1/dashboard/", encode(data).encode())
        draft = history["draft"]
        data.update(json_metadata=encode({"positions": positions(marker, history)}))
        return Request("PUT", f"/api/v1/dashboard/{draft.receipt.native}", encode(data).encode())
    kind = (
        "table"
        if step.endswith("_table")
        else "horizontal_bar"
        if spec.orientation == "horizontal"
        else "bar"
    )
    tile = Tile(marker, binding.dataset, binding.owner, kind)
    if step in ("preview_bar", "preview_table"):
        return Request("POST", "/api/v1/chart/data", tile.query)
    if step not in ("chart_bar", "chart_table"):
        raise ValueError("unsupported_step")
    return Request("POST", "/api/v1/chart/", tile.payload)
