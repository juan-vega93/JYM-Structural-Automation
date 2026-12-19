"""Validated load-pattern metadata; pattern_type is the unmodified CSI enum integer."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

_Name = Annotated[str, Field(min_length=1, pattern=r"\S")]


class LoadPatternInfo(BaseModel):
    """Adapter-owned because CSI pattern-type numbering is vendor specific."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    name: str = Field(min_length=1, pattern=r"\S")
    pattern_type: int
    self_weight_multiplier: FiniteFloat


class JointForceLoad(BaseModel):
    """Global force/moment vector in explicitly captured present SAP2000 units."""

    model_config = ConfigDict(
        frozen=True, strict=True, extra="forbid", revalidate_instances="always"
    )
    joint: _Name
    pattern: _Name
    values: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]
    units: _Name
    coordinate_system: _Name = "Global"
    load_step: int = 0


class StaticLinearPatternLoad(BaseModel):
    model_config = ConfigDict(
        frozen=True, strict=True, extra="forbid", revalidate_instances="always"
    )
    pattern: _Name
    scale_factor: FiniteFloat = 1.0


class StaticLinearCaseInfo(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    name: _Name
    loads: tuple[StaticLinearPatternLoad, ...]
