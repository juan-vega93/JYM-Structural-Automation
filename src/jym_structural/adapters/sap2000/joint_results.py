"""Validated joint output snapshots and explicit output selection."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

_Name = Annotated[str, Field(min_length=1, pattern=r"\S")]
_Vector = tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]


class OutputSelection(BaseModel):
    model_config = ConfigDict(
        frozen=True, strict=True, extra="forbid", revalidate_instances="always"
    )
    cases: tuple[_Name, ...] = ()
    combinations: tuple[_Name, ...] = ()


class JointResultRow(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    joint: _Name
    element: _Name
    load_case: _Name
    step_type: str | None
    step_num: FiniteFloat
    values: _Vector


class JointResults(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    joint: _Name
    kind: str
    coordinate_system: str
    components: tuple[str, ...]
    component_units: tuple[str, ...]
    present_units: _Name
    rows: tuple[JointResultRow, ...]
