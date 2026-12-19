from __future__ import annotations

from typing import Protocol

from jym_structural.core.models import AnalysisResult, Member, ModelInfo, Section, StructuralModel

from .joint_results import JointResults, OutputSelection
from .load_models import (
    JointForceLoad,
    LoadPatternInfo,
    StaticLinearCaseInfo,
    StaticLinearPatternLoad,
)


class Sap2000OutputSelectionCommands(Protocol):
    def get_output_selection(self) -> OutputSelection: ...

    def set_output_selection(self, selection: OutputSelection) -> OutputSelection: ...


class Sap2000JointResultsReader(Protocol):
    def get_joint_displacements(self, joint: str) -> JointResults: ...

    def get_joint_reactions(self, joint: str) -> JointResults: ...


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


class Sap2000JointLoadCommands(Protocol):
    """Global point-force assignment with collision rejection and read-back."""

    def get_joint_force_loads(self, joint: str) -> list[JointForceLoad]: ...

    def assign_joint_force_load(
        self,
        joint: str,
        pattern: str,
        *,
        values: tuple[float, float, float, float, float, float],
        expected_units: str,
    ) -> JointForceLoad: ...


class Sap2000StaticLinearCaseCommands(Protocol):
    """Create-only cases composed of existing load patterns."""

    def list_load_cases(self) -> list[str]: ...

    def get_static_linear_case(self, name: str) -> StaticLinearCaseInfo: ...

    def create_static_linear_case(
        self,
        name: str,
        *,
        loads: tuple[StaticLinearPatternLoad, ...],
    ) -> StaticLinearCaseInfo: ...
