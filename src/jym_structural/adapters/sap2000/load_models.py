"""Validated load-pattern metadata; pattern_type is the unmodified CSI enum integer."""

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat


class LoadPatternInfo(BaseModel):
    """Adapter-owned because CSI pattern-type numbering is vendor specific."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    name: str = Field(min_length=1, pattern=r"\S")
    pattern_type: int
    self_weight_multiplier: FiniteFloat
