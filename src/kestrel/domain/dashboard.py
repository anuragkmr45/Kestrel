"""Private comparison commands and independently witnessed, bounded external effects."""

from hashlib import sha256
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Native = Annotated[int, Field(ge=1, le=2147483647)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Step = Literal["preview_bar", "preview_table", "chart_bar", "chart_table", "draft", "layout"]
STEPS: tuple[Step, ...] = ("preview_bar", "preview_table", "chart_bar", "chart_table", "draft", "layout")
TITLE = "India · Retained products (INR)"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Binding(Strict):
    """The service identity is stable across TLS rotations. All IDs are operator-selected."""

    instance: UUID
    dataset: Native
    owner: Native
    source: Digest


class Spec(Strict):
    schema_version: Literal[1] = 1
    dashboard: UUID
    revision: Native
    previous: Digest | None
    result: UUID
    cohort: UUID
    binding: Binding
    orientation: Literal["vertical", "horizontal"]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.previous is None) != (self.revision == 1) or self.result == self.cohort:
            raise ValueError("inconsistent_revision")
        if self.revision == 1 and self.orientation != "vertical":
            raise ValueError("invalid_initial_template")
        return self


class Receipt(Strict):
    native: Native
    version: Digest


class Intent(Strict):
    """Only references go into PostgreSQL. No URLs, raw data, free-form SQL or reusable credentials."""

    adapter: Literal["superset-6.1.0/v1"] = "superset-6.1.0/v1"
    spec: Spec
    step: Step
    marker: UUID
    wire: Digest

    @property
    def key(self):
        return "bi.v1." + self.step

    @property
    def kind(self):
        return "dashboard" if self.step in ("draft", "layout") else self.step.split("_")[0]

    @property
    def digest(self):
        return sha256(self.model_dump_json().encode()).hexdigest()

    @property
    def read(self):
        return self.kind == "preview"


class Conflict(Exception):
    """The original verified revision diverged. Preserve both native versions."""


class Pending(Exception):
    """The external effect is uncertain. Only read-only observation may proceed."""
