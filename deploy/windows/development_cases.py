"""Bounded development controls. No holdout or warehouse data and no model invocation."""
from copy import deepcopy

from . import fixture


def context(action="analysis"):
    state = {"year": 2025, "population": "rank", "top_n": 5,
             "comparison": "none", "products": [], "excluded": []}
    aliases = {"analysis": ["e1", "e2", "e3"], "create_draft": ["e1", "e2", "e4"],
               "edit_draft": ["e1", "e2", "e4"], "lookup": ["e4"], "clarify": ["e3"]}
    return {"version": 1, "action": action, "request": "fixture:" + action, "summary": "",
            "aliases": aliases[action], "state": state,
            "editable": ["period"] if action == "analysis" else []}


def exclusion():
    data = context()
    data["state"].update(population="all_permitted", top_n=None, excluded=["e8"])
    data.update(aliases=["e1", "e2", "e5", "e6", "e7", "e8", "e9"])
    return data


def controls():
    for key, example in fixture.FIXTURES.items():
        yield key.split(":")[1], context(example["action"]), deepcopy(example)
    edit = dict(deepcopy(fixture.FIXTURES["fixture:t5"]), action="edit_draft")
    yield "edit", context("edit_draft"), edit
    annual = dict(deepcopy(fixture.FIXTURES["fixture:t4"]), dimensions=[], population="all_permitted", source=None)
    yield "retention", exclusion(), annual
    data = exclusion()
    data["editable"].append("products")
    update = dict(annual, changes=[{"field": "e2", "operation": "exclude", "values": ["e8", "e9"]}])
    yield "exclude", data, update
    rank = dict(annual, population="rank", top_n=5, dimensions=["e2"])
    data = exclusion()
    data["editable"].append("population")
    yield "rank", data, rank
    monthly = dict(annual, period={"start": "2025-01-01", "end_exclusive": "2026-01-01"},
                   comparison="prior_year", dimensions=["e5"])
    data = exclusion()
    data["editable"] = ["comparison"]
    yield "monthly", data, monthly
