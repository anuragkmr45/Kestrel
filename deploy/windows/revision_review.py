"""Windows K30 comparison of redacted observations. Never create, edit or promote a BI object."""
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from . import fixture, tile_preview, tile_review
from .coordination import require


@dataclass(frozen=True, repr=False)
class View:
    """Local comparison only. Compare independent opaque identity tags in each native namespace."""
    logical: str
    dashboard: str
    chart: str
    table: str
    scope: str
    digest: str
    values: bytes
    owner_read: bool = True
    viewer_read: bool = False
    current_grant: bool = True

    def verify(self, *, edited):
        tags = (self.logical, self.dashboard, self.chart, self.table, self.scope, self.digest)
        require(all(type(s) is str and re.fullmatch("[a-f0-9]{64}", s) for s in tags)
                and self.chart != self.table, "ambiguous_objects")
        require(self.owner_read is True and self.viewer_read is False and self.current_grant is True,
                "view_withdrawn")
        require(type(self.values) is bytes and 0 < len(self.values) <= tile_review.MAX_REPORT, "tile_size")
        report = fixture.decode(self.values, tile_review.MAX_REPORT)
        if edited:
            tiles = report.get("tiles") if type(report) is dict else None
            require(type(tiles) is list and len(tiles) == 2 and type(tiles[0]) is dict
                    and tiles[0].get("orientation") == "horizontal", "edit_not_applied")
            tiles[0]["orientation"] = "vertical"
        tile_review.check_rows(fixture.encode(report))


@dataclass(frozen=True, repr=False)
class Observation:
    before: View
    candidate: View
    source_at_check: str
    source_on_refresh: str
    candidate_on_refresh: str
    branch_after: int
    revision_after: int
    promotions: int
    isolated: bool
    conflict_reported: bool


def review(row):
    """One T5 edit from branch version 5, revision 1. No state change or resolution authority."""
    require(type(row) is Observation and type(row.before) is View and type(row.candidate) is View,
            "observation")
    old, new = row.before, row.candidate
    old.verify(edited=False)
    new.verify(edited=True)
    require(old.logical == new.logical and old.scope == new.scope and old.dashboard != new.dashboard
            and {old.chart, old.table}.isdisjoint({new.chart, new.table})
            and old.digest != new.digest, "shared_or_rebound")
    require(all(type(s) is str and re.fullmatch("[a-f0-9]{64}", s)
                for s in (row.source_at_check, row.source_on_refresh, row.candidate_on_refresh))
            and row.candidate_on_refresh == new.digest, "candidate_changed")
    require(all(type(v) is int for v in (row.branch_after, row.revision_after, row.promotions)), "version_type")
    outcome = row.branch_after, row.revision_after, row.promotions
    if row.source_at_check != old.digest:
        require(outcome == (5, 1, 0) and row.isolated is True and row.conflict_reported is True
                and row.source_on_refresh == row.source_at_check, "native_edit_lost")
        return "isolated_conflict"
    require(outcome == (6, 2, 1) and row.isolated is False, "promotion_count")
    if row.source_on_refresh != old.digest:
        require(row.conflict_reported is True, "silent_divergence")
        return "owner_review"
    require(row.conflict_reported is False, "unexpected_conflict")
    return "preserved_copy"


def references():
    """Build static T5 comparison media. The previous immutable output must be untouched."""
    original = tile_preview.render()
    require(sha256(original).hexdigest() == "f577550ffff27adcc8f9f7324f87e0b0f95c1e514b92ce49b33ae69c59830798",
            "original_changed")
    first = tile_preview.write()
    second = tile_preview.write(edited=True)
    require(first != second and tile_preview.write() == first, "changed_previous")
    return dict(synthetic=True, original=first, edited=second, native_session=False, writes=0)


if __name__ == "__main__":
    print(json.dumps(references(), sort_keys=True))
