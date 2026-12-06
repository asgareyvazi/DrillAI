"""Revisioned declared equipment placement and ordered BHA inputs.

These are planning records, not verified installed equipment or qualified mechanical designs.
No flow passage or hydraulic loss is implied by an equipment envelope.
"""

from __future__ import annotations

import math
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class RevisionRef(_Model):
    artifact_id: str = Field(min_length=1, max_length=64)
    revision_id: str = Field(min_length=1, max_length=64)


class ComponentInstance(_Model):
    component_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    product: RevisionRef
    state: Literal[
        "planned",
        "available",
        "assembled",
        "installed",
        "observed",
        "retrieved",
        "replaced",
        "disposed",
        "unknown",
    ]
    serial_number: str | None = Field(default=None, max_length=200)
    top_md_si: float = Field(ge=0)
    bottom_md_si: float = Field(gt=0)
    installed_length_si: float = Field(gt=0)
    placement_basis: str = Field(min_length=1, max_length=500)
    top_connection: str | None = Field(default=None, max_length=200)
    bottom_connection: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def valid_interval(self) -> ComponentInstance:
        if not self.placement_basis.strip():
            raise ValueError("a declared placement basis is required")
        if self.bottom_md_si <= self.top_md_si or not math.isclose(
            self.bottom_md_si - self.top_md_si, self.installed_length_si, rel_tol=1e-9, abs_tol=1e-7
        ):
            raise ValueError("component length must equal bottom MD minus top MD")
        return self


class BHAAssembly(_Model):
    configuration: Literal["planned", "installed"]
    components: list[RevisionRef] = Field(min_length=1, max_length=200)
    basis: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def valid_references(self) -> BHAAssembly:
        if not self.basis.strip():
            raise ValueError("BHA basis must not be blank")
        if len({c.artifact_id for c in self.components}) != len(self.components):
            raise ValueError("each component instance can appear only once")
        return self


def check_order_and_state(assembly: BHAAssembly, components: list[ComponentInstance]) -> None:
    if len({c.component_id for c in components}) != len(components):
        raise ValueError("component instance identities must be unique within the BHA")
    for first, second in pairwise(components):
        if not math.isclose(first.bottom_md_si, second.top_md_si, rel_tol=0, abs_tol=1e-7):
            raise ValueError("ordered component MD intervals must be contiguous and non-overlapping")
    allowed = (
        {"planned", "available", "assembled"}
        if assembly.configuration == "planned"
        else {"installed", "observed"}
    )
    if any(c.state not in allowed for c in components):
        raise ValueError("component state is inconsistent with the planned or installed configuration")
