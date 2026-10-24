from __future__ import annotations

from typing import Protocol

from jym_structural.core.models import AnalysisResult, Member, ModelInfo, Section, StructuralModel

from .load_models import LoadPatternInfo


class Sap2000ConnectionGateway(Protocol):
    """Read-only connection and health capability for B1.1."""

    def connect_to_running_instance(self) -> ModelInfo: ...

    def health_check(self) -> bool: ...


class Sap2000ModelReader(Protocol):
    """Read-only model capability, separate from connection."""

    def list_sections(self) -> list[Section]: ...

    def list_members(self) -> list[Member]: ...

    def read_structural_model(self) -> StructuralModel: ...


class Sap2000AnalysisRunner(Protocol):
    """B1.4 explicit analysis command, independent of queries and results."""

    def run_analysis(self) -> None: ...


class Sap2000ResultsReader(Protocol):
    """B1.5 frame forces for the existing output selection; never runs analysis."""

    def get_member_results(self, member_id: str) -> AnalysisResult: ...


class Sap2000LoadPatternCommands(Protocol):
    """B1.6 explicit load-pattern mutation boundary, with independent read queries."""

    def list_load_patterns(self) -> list[LoadPatternInfo]: ...

    def get_load_pattern(self, name: str) -> LoadPatternInfo: ...

    def create_load_pattern(
        self,
        name: str,
        *,
        pattern_type: int,
        self_weight_multiplier: float = 0.0,
        add_analysis_case: bool = False,
    ) -> LoadPatternInfo: ...
