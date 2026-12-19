from __future__ import annotations

import math
import sys
from collections.abc import Callable
from pathlib import PureWindowsPath
from typing import Any

from pydantic import ValidationError

from jym_structural.core.models import (
    AnalysisResult,
    FrameForces,
    Member,
    ModelInfo,
    Node,
    Point3D,
    ResultUnits,
    Section,
    StructuralModel,
)

from .contracts import (
    Sap2000AnalysisRunner,
    Sap2000ConnectionGateway,
    Sap2000JointLoadCommands,
    Sap2000JointResultsReader,
    Sap2000LoadPatternCommands,
    Sap2000ModelReader,
    Sap2000OutputSelectionCommands,
    Sap2000ResultsReader,
    Sap2000StaticLinearCaseCommands,
)
from .joint_results import JointResultRow, JointResults, OutputSelection
from .load_models import (
    JointForceLoad,
    LoadPatternInfo,
    StaticLinearCaseInfo,
    StaticLinearPatternLoad,
)


class Sap2000Error(RuntimeError):
    """An attachment or OAPI operation failed."""


_UNITS = dict(
    enumerate(
        (
            "lb_in_F",
            "lb_ft_F",
            "kip_in_F",
            "kip_ft_F",
            "kN_mm_C",
            "kN_m_C",
            "kgf_mm_C",
            "kgf_m_C",
            "N_mm_C",
            "N_m_C",
            "Ton_mm_C",
            "Ton_m_C",
            "kN_cm_C",
            "kgf_cm_C",
            "N_cm_C",
            "Ton_cm_C",
        ),
        start=1,
    )
)

# SAP2000 26.2.0: verified DLL, typelib, installed CHM and real typed comtypes call.
_FRAME_FORCE_OUTPUTS = (
    "NumberResults",
    "Obj",
    "ObjSta",
    "Elm",
    "ElmSta",
    "LoadCase",
    "StepType",
    "StepNum",
    "P",
    "V2",
    "V3",
    "T",
    "M2",
    "M3",
)


def _attach_running_instance() -> Any:
    if sys.platform != "win32":
        raise Sap2000Error("SAP2000 COM attachment requires Windows.")
    try:
        import comtypes.client
    except ImportError as exc:
        raise Sap2000Error("Install the sap2000 optional dependency to use COM.") from exc

    # Creating the helper does not start SAP2000. GetObject only attaches.
    helper = comtypes.client.CreateObject("SAP2000v1.Helper")
    from comtypes.gen import SAP2000v1

    helper = helper.QueryInterface(SAP2000v1.cHelper)
    return helper.GetObject("CSI.SAP2000.API.SapObject")


class ComSap2000Gateway(
    Sap2000ConnectionGateway,
    Sap2000JointResultsReader,
    Sap2000OutputSelectionCommands,
    Sap2000ModelReader,
    Sap2000AnalysisRunner,
    Sap2000ResultsReader,
    Sap2000LoadPatternCommands,
    Sap2000JointLoadCommands,
    Sap2000StaticLinearCaseCommands,
):
    """Read-only queries and an explicit analysis command boundary.

    Keep the gateway on the COM-initialized thread that created it. Attachment
    is explicit; health checks never start SAP2000 or silently reconnect.
    """

    def __init__(self, *, attach: Callable[[], Any] | None = None) -> None:
        self._attach = attach if attach is not None else _attach_running_instance
        self._application: Any = None

    def connect_to_running_instance(self) -> ModelInfo:
        self._application = None
        try:
            application = self._attach()
            if application is None:
                raise Sap2000Error("No accessible running SAP2000 instance was found.")
            info = self._read_model_info(application)
        except Sap2000Error:
            raise
        except Exception as exc:
            raise Sap2000Error("Could not attach to or read a running SAP2000 instance.") from exc
        self._application = application
        return info

    def health_check(self) -> bool:
        if self._application is None:
            return False
        try:
            self._read_model_info(self._application)
        except Exception:  # noqa: BLE001 - health probes report COM/transport failures as False
            return False
        return True

    @staticmethod
    def _validate_load_pattern_name(name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise Sap2000Error("Load pattern name must be a nonblank string.")

    def _load_pattern_names(self, model: Any) -> list[str]:
        return self._names(
            "LoadPatterns.GetNameList",
            model.LoadPatterns.GetNameList,
            preserve_order=True,
        )

    def _read_load_pattern(self, model: Any, name: str) -> LoadPatternInfo:
        pattern_type = self._query(
            f"LoadPatterns.GetLoadType({name!r})",
            model.LoadPatterns.GetLoadType,
            ("MyType",),
            Name=name,
        )["MyType"]
        weight = self._query(
            f"LoadPatterns.GetSelfWTMultiplier({name!r})",
            model.LoadPatterns.GetSelfWTMultiplier,
            ("SelfWTMultiplier",),
            Name=name,
        )["SelfWTMultiplier"]
        try:
            return LoadPatternInfo(
                name=name, pattern_type=pattern_type, self_weight_multiplier=weight
            )
        except ValidationError as exc:
            raise Sap2000Error(
                f"LoadPatterns read-back({name!r}) returned invalid metadata."
            ) from exc

    def list_load_patterns(self) -> list[LoadPatternInfo]:
        """Read all patterns, retaining SAP2000 inventory order and exact names."""
        model = self._model()
        return [self._read_load_pattern(model, name) for name in self._load_pattern_names(model)]

    def get_load_pattern(self, name: str) -> LoadPatternInfo:
        """Exact lookup; an absent pattern is an error, not None."""
        self._validate_load_pattern_name(name)
        model = self._model()
        if name not in self._load_pattern_names(model):
            raise Sap2000Error(f"Load pattern {name!r} does not exist.")
        return self._read_load_pattern(model, name)

    def create_load_pattern(
        self,
        name: str,
        *,
        pattern_type: int,
        self_weight_multiplier: float = 0.0,
        add_analysis_case: bool = False,
    ) -> LoadPatternInfo:
        """Create once and verify; failures after Add require inspection, not retry.

        No rollback, unit change, save or auto-unlock. AddAnalysisCase is passed
        explicitly to CSI; False prevents its automatic analysis-case side effect.
        """
        try:
            expected = LoadPatternInfo(
                name=name,
                pattern_type=pattern_type,
                self_weight_multiplier=self_weight_multiplier,
            )
        except ValidationError as exc:
            raise Sap2000Error(f"Invalid load pattern creation inputs: {exc}") from exc
        if type(add_analysis_case) is not bool:
            raise Sap2000Error("add_analysis_case must be a strict bool.")
        model = self._model()
        before = self._load_pattern_names(model)
        if name in before:
            raise Sap2000Error(f"Load pattern {name!r} already exists; no overwrite is allowed.")
        operation = f"LoadPatterns.Add({name!r})"
        try:
            code = model.LoadPatterns.Add(
                Name=name,
                MyType=expected.pattern_type,
                SelfWTMultiplier=expected.self_weight_multiplier,
                AddAnalysisCase=add_analysis_case,
            )
            if type(code) is not int or code != 0:
                raise Sap2000Error(f"{operation} failed with CSI return code {code!r}.")
            after = self._load_pattern_names(model)
            if len(after) != len(before) + 1 or set(after) != set(before) | {name}:
                raise Sap2000Error(
                    f"{operation}: read-back inventory does not equal previous names plus new name."
                )
            created = self._read_load_pattern(model, name)
            if created != expected:
                raise Sap2000Error(
                    f"{operation}: read-back metadata does not match requested values."
                )
            return created
        except Exception as exc:
            raise Sap2000Error(
                f"{operation}: {exc} Mutation may have occurred; inspect the model before retrying. "
                "No rollback or automatic retry was performed."
            ) from exc

    @staticmethod
    def _command(operation: str, method: Callable[..., Any], **inputs: Any) -> None:
        try:
            code = method(**inputs)
        except Exception as exc:
            raise Sap2000Error(f"{operation} COM command failed.") from exc
        if type(code) is not int or code != 0:
            raise Sap2000Error(f"{operation} failed with CSI return code {code!r}.")

    def get_joint_force_loads(self, joint: str) -> list[JointForceLoad]:
        self._validate_load_pattern_name(joint)
        model = self._model()
        if joint not in self._names("PointObj.GetNameList", model.PointObj.GetNameList):
            raise Sap2000Error(f"Joint {joint!r} does not exist.")
        before = self._read_model_info(self._application)
        fields = (
            "NumberItems",
            "PointName",
            "LoadPat",
            "LcStep",
            "CSys",
            "F1",
            "F2",
            "F3",
            "M1",
            "M2",
            "M3",
        )
        result = self._query(
            f"PointObj.GetLoadForce({joint!r})",
            model.PointObj.GetLoadForce,
            fields,
            Name=joint,
            ItemType=0,
        )
        count = result["NumberItems"]
        if type(count) is not int or count < 0:
            raise Sap2000Error("PointObj.GetLoadForce returned invalid count.")
        arrays = []
        for field in fields[1:]:
            array = result[field]
            if array is None and count == 0:
                array = ()
            if not isinstance(array, (tuple, list)) or len(array) != count:
                raise Sap2000Error(f"PointObj.GetLoadForce returned invalid {field} array.")
            arrays.append(array)
        loads = []
        for point, pattern, step, system, *values in zip(*arrays, strict=True):
            if point != joint or not isinstance(system, str) or not system.strip():
                raise Sap2000Error(
                    "PointObj.GetLoadForce returned invalid joint/coordinate system."
                )
            try:
                loads.append(
                    JointForceLoad(
                        joint=point,
                        pattern=pattern,
                        load_step=step,
                        coordinate_system="Global" if system in ("Global", "GLOBAL") else system,
                        values=tuple(values),
                        units=before.units,
                    )
                )
            except ValidationError as exc:
                raise Sap2000Error("PointObj.GetLoadForce returned invalid load metadata.") from exc
        if self._read_model_info(self._application) != before:
            raise Sap2000Error("Model metadata/units changed while reading joint loads.")
        return loads

    def assign_joint_force_load(
        self,
        joint: str,
        pattern: str,
        *,
        values: tuple[float, float, float, float, float, float],
        expected_units: str,
    ) -> JointForceLoad:
        try:
            expected = JointForceLoad(
                joint=joint, pattern=pattern, values=values, units=expected_units
            )
        except ValidationError as exc:
            raise Sap2000Error(f"Invalid joint load inputs: {exc}") from exc
        model = self._model()
        before = self._read_model_info(self._application)
        if before.units != expected_units:
            raise Sap2000Error(
                f"Present units {before.units!r} differ from expected {expected_units!r}."
            )
        self.get_load_pattern(pattern)
        previous = self.get_joint_force_loads(joint)
        if any(load.pattern == pattern for load in previous):
            raise Sap2000Error(
                f"Joint {joint!r} already has forces in pattern {pattern!r}; no overwrite."
            )
        if self._read_model_info(self._application) != before:
            raise Sap2000Error("Model metadata/units changed before joint load assignment.")
        operation = f"PointObj.SetLoadForce({joint!r}, {pattern!r})"
        try:
            returned = self._query(
                operation,
                model.PointObj.SetLoadForce,
                ("Value",),
                Name=joint,
                LoadPat=pattern,
                Value=list(expected.values),
                Replace=False,
                CSys="Global",
                ItemType=0,
            )["Value"]
            if not isinstance(returned, (tuple, list)) or tuple(returned) != expected.values:
                raise Sap2000Error("SetLoadForce changed its input vector.")
            after = self.get_joint_force_loads(joint)
            matches = [load for load in after if load.pattern == pattern]
            if (
                matches != [expected]
                or [load for load in after if load.pattern != pattern] != previous
            ):
                raise Sap2000Error(
                    "Joint force read-back mismatch or previous assignments changed."
                )
            if self._read_model_info(self._application) != before:
                raise Sap2000Error("Model metadata/units changed during assignment.")
            return matches[0]
        except Exception as exc:
            raise Sap2000Error(
                f"{operation}: {exc} Mutation may have occurred; inspect before retrying. No rollback/retry."
            ) from exc

    def list_load_cases(self) -> list[str]:
        model = self._model()
        return self._names(
            "LoadCases.GetNameList", model.LoadCases.GetNameList, preserve_order=True
        )

    def get_static_linear_case(self, name: str) -> StaticLinearCaseInfo:
        self._validate_load_pattern_name(name)
        model = self._model()
        if name not in self.list_load_cases():
            raise Sap2000Error(f"Load case {name!r} does not exist.")
        kind = self._query(
            f"LoadCases.GetTypeOAPI({name!r})",
            model.LoadCases.GetTypeOAPI,
            ("CaseType", "SubType"),
            Name=name,
        )
        if (
            type(kind["CaseType"]) is not int
            or kind["CaseType"] != 1
            or type(kind["SubType"]) is not int
        ):
            raise Sap2000Error(f"Case {name!r} is not a static linear case.")
        result = self._query(
            f"StaticLinear.GetLoads({name!r})",
            model.LoadCases.StaticLinear.GetLoads,
            ("NumberLoads", "LoadType", "LoadName", "SF"),
            Name=name,
        )
        count = result["NumberLoads"]
        arrays = [result[field] for field in ("LoadType", "LoadName", "SF")]
        if (
            type(count) is not int
            or count <= 0
            or any(not isinstance(a, (tuple, list)) or len(a) != count for a in arrays)
        ):
            raise Sap2000Error("StaticLinear.GetLoads returned invalid arrays/count.")
        loads = []
        for load_type, pattern, scale in zip(*arrays, strict=True):
            if load_type != "Load":
                raise Sap2000Error(
                    "Only pattern-based static linear loads are supported; acceleration entries are not mapped."
                )
            try:
                loads.append(StaticLinearPatternLoad(pattern=pattern, scale_factor=scale))
            except ValidationError as exc:
                raise Sap2000Error("StaticLinear.GetLoads returned invalid metadata.") from exc
        return StaticLinearCaseInfo(name=name, loads=tuple(loads))

    def create_static_linear_case(
        self,
        name: str,
        *,
        loads: tuple[StaticLinearPatternLoad, ...],
    ) -> StaticLinearCaseInfo:
        self._validate_load_pattern_name(name)
        if (
            not isinstance(loads, tuple)
            or not loads
            or any(not isinstance(x, StaticLinearPatternLoad) for x in loads)
        ):
            raise Sap2000Error("loads must be a nonempty tuple of StaticLinearPatternLoad.")
        try:
            expected = StaticLinearCaseInfo(name=name, loads=loads)
        except ValidationError as exc:
            raise Sap2000Error(f"Invalid static linear case inputs: {exc}") from exc
        if len({x.pattern for x in expected.loads}) != len(expected.loads):
            raise Sap2000Error("Duplicate patterns are not allowed in one case.")
        model = self._model()
        before = self.list_load_cases()
        if name in before:
            raise Sap2000Error(f"Load case {name!r} already exists; no overwrite.")
        patterns = set(self._load_pattern_names(model))
        if any(load.pattern not in patterns for load in expected.loads):
            raise Sap2000Error("A referenced load pattern does not exist.")
        try:
            self._command(
                f"StaticLinear.SetCase({name!r})", model.LoadCases.StaticLinear.SetCase, Name=name
            )
            types = ["Load"] * len(expected.loads)
            names = [x.pattern for x in expected.loads]
            scales = [x.scale_factor for x in expected.loads]
            result = self._query(
                f"StaticLinear.SetLoads({name!r})",
                model.LoadCases.StaticLinear.SetLoads,
                ("LoadType", "LoadName", "SF"),
                Name=name,
                NumberLoads=len(types),
                LoadType=types.copy(),
                LoadName=names.copy(),
                SF=scales.copy(),
            )
            if any(
                not isinstance(result[f], (tuple, list)) or list(result[f]) != value
                for f, value in (("LoadType", types), ("LoadName", names), ("SF", scales))
            ):
                raise Sap2000Error("StaticLinear.SetLoads changed its input arrays.")
            after = self.list_load_cases()
            if len(after) != len(before) + 1 or set(after) != set(before) | {name}:
                raise Sap2000Error("Case inventory changed unexpectedly.")
            created = self.get_static_linear_case(name)
            if created != expected:
                raise Sap2000Error("Static linear case read-back mismatch.")
            return created
        except Exception as exc:
            raise Sap2000Error(
                f"StaticLinear creation({name!r}): {exc} Mutation may have occurred; inspect before retrying. No rollback/retry."
            ) from exc

    def _output_names(self) -> tuple[list[str], list[str]]:
        model = self._model()
        return (
            self.list_load_cases(),
            self._names("RespCombo.GetNameList", model.RespCombo.GetNameList, preserve_order=True),
        )

    def get_output_selection(self) -> OutputSelection:
        model = self._model()
        cases, combinations = self._output_names()
        selected = []
        for names, getter, operation in (
            (cases, model.Results.Setup.GetCaseSelectedForOutput, "GetCaseSelectedForOutput"),
            (
                combinations,
                model.Results.Setup.GetComboSelectedForOutput,
                "GetComboSelectedForOutput",
            ),
        ):
            group = []
            for name in names:
                value = self._query(
                    f"Results.Setup.{operation}({name!r})", getter, ("Selected",), Name=name
                )["Selected"]
                if type(value) is not bool:
                    raise Sap2000Error(f"Results.Setup.{operation} returned an invalid bool.")
                if value:
                    group.append(name)
            selected.append(tuple(group))
        return OutputSelection(cases=selected[0], combinations=selected[1])

    def set_output_selection(self, selection: OutputSelection) -> OutputSelection:
        if not isinstance(selection, OutputSelection):
            raise Sap2000Error("Expected OutputSelection.")
        try:
            selection = OutputSelection.model_validate(selection)
        except ValidationError as exc:
            raise Sap2000Error("Invalid OutputSelection.") from exc
        if len(set(selection.cases)) != len(selection.cases) or len(
            set(selection.combinations)
        ) != len(selection.combinations):
            raise Sap2000Error("Duplicate output selection names.")
        model = self._model()
        cases, combinations = self._output_names()
        if not set(selection.cases) <= set(cases) or not set(selection.combinations) <= set(
            combinations
        ):
            raise Sap2000Error("Output selection references missing cases/combinations.")
        try:
            self._command(
                "Results.Setup.DeselectAllCasesAndCombosForOutput",
                model.Results.Setup.DeselectAllCasesAndCombosForOutput,
            )
            for names, setter, operation in (
                (
                    selection.cases,
                    model.Results.Setup.SetCaseSelectedForOutput,
                    "SetCaseSelectedForOutput",
                ),
                (
                    selection.combinations,
                    model.Results.Setup.SetComboSelectedForOutput,
                    "SetComboSelectedForOutput",
                ),
            ):
                for name in names:
                    self._command(
                        f"Results.Setup.{operation}({name!r})", setter, Name=name, Selected=True
                    )
            actual = self.get_output_selection()
            if set(actual.cases) != set(selection.cases) or set(actual.combinations) != set(
                selection.combinations
            ):
                raise Sap2000Error("Output selection read-back mismatch.")
            return actual
        except Exception as exc:
            raise Sap2000Error(
                f"Output selection may be partially changed; inspect/restore explicitly. {exc}"
            ) from exc

    def _read_joint_results(self, joint: str, *, reactions: bool) -> JointResults:
        self._validate_load_pattern_name(joint)
        model = self._model()
        if joint not in self._names("PointObj.GetNameList", model.PointObj.GetNameList):
            raise Sap2000Error(f"Joint {joint!r} does not exist.")
        before = self._read_model_info(self._application)
        selection = self.get_output_selection()
        operation = "JointReact" if reactions else "JointDispl"
        components = (
            ("F1", "F2", "F3", "M1", "M2", "M3")
            if reactions
            else ("U1", "U2", "U3", "R1", "R2", "R3")
        )
        fields = ("NumberResults", "Obj", "Elm", "LoadCase", "StepType", "StepNum", *components)
        result = self._query(
            f"Results.{operation}({joint!r})",
            getattr(model.Results, operation),
            fields,
            Name=joint,
            ItemTypeElm=0,
        )
        count = result["NumberResults"]
        if type(count) is not int or count <= 0:
            raise Sap2000Error(
                f"Results.{operation}: no results or invalid count; check existing analysis and output selection. Analysis was not run."
            )
        arrays = [result[field] for field in fields[1:]]
        if any(not isinstance(a, (list, tuple)) or len(a) != count for a in arrays):
            raise Sap2000Error(f"Results.{operation}: inconsistent arrays.")
        rows = []
        for obj, element, case, step_type, step, *values in zip(*arrays, strict=True):
            if obj != joint or case not in (*selection.cases, *selection.combinations):
                raise Sap2000Error(f"Results.{operation}: unexpected joint or output case.")
            try:
                rows.append(
                    JointResultRow(
                        joint=obj,
                        element=element,
                        load_case=case,
                        step_type=step_type,
                        step_num=step,
                        values=tuple(values),
                    )
                )
            except ValidationError as exc:
                raise Sap2000Error(f"Results.{operation}: invalid result metadata.") from exc
        if (
            self._read_model_info(self._application) != before
            or self.get_output_selection() != selection
        ):
            raise Sap2000Error(
                f"Results.{operation}: model units/metadata or selection changed during query."
            )
        rows.sort(
            key=lambda r: (
                r.load_case,
                r.step_type is not None,
                r.step_type or "",
                r.step_num,
                r.element,
                r.values,
            )
        )
        force, length, _ = before.units.split("_")
        units = (
            (force,) * 3 + (f"{force}*{length}",) * 3 if reactions else (length,) * 3 + ("rad",) * 3
        )
        return JointResults(
            joint=joint,
            kind="reactions" if reactions else "displacements",
            coordinate_system="Global" if reactions else "JointLocal",
            components=components,
            component_units=units,
            present_units=before.units,
            rows=tuple(rows),
        )

    def get_joint_displacements(self, joint: str) -> JointResults:
        """Read existing selected results only; no selection, analysis or unit changes."""
        return self._read_joint_results(joint, reactions=False)

    def get_joint_reactions(self, joint: str) -> JointResults:
        return self._read_joint_results(joint, reactions=True)

    def run_analysis(self) -> None:
        """Explicit command; CSI may change analysis state and files on disk.

        Run once with the model's existing case settings. Never retry, reconnect,
        save, change units or lock/unlock the model on the caller's behalf.
        """
        if self._application is None:
            raise Sap2000Error("Connect to a running SAP2000 instance before running analysis.")
        try:
            return_code = self._application.SapModel.Analyze.RunAnalysis()
        except Exception as exc:
            raise Sap2000Error("Analyze.RunAnalysis COM command failed.") from exc
        # Verified SAP2000v1 signature: no inputs, scalar Int32 pRetVal.
        if type(return_code) is not int:
            raise Sap2000Error("Analyze.RunAnalysis returned an unexpected CSI response.")
        if return_code != 0:
            raise Sap2000Error(f"Analyze.RunAnalysis failed with CSI return code {return_code}.")

    def get_member_results(self, member_id: str) -> AnalysisResult:
        """Read one object's element forces for the CURRENT output selection.

        Never selects output, analyzes, saves or converts present units. A zero
        row response is an explicit error, not a request to generate results.
        """
        model = self._model()
        if not isinstance(member_id, str) or not member_id.strip():
            raise Sap2000Error("Results.FrameForce requires a nonempty member ID.")
        operation = f"Results.FrameForce({member_id!r})"
        try:
            before = self._read_model_info(self._application)
            result = self._query(
                operation,
                model.Results.FrameForce,
                _FRAME_FORCE_OUTPUTS,
                Name=member_id,
                ItemTypeElm=0,  # ObjectElm: elements belonging to this object.
            )
            if self._read_model_info(self._application) != before:
                raise Sap2000Error(f"{operation}: model metadata or present units changed.")
        except Sap2000Error:
            raise
        except Exception as exc:
            raise Sap2000Error(f"{operation} COM query failed.") from exc

        count = result["NumberResults"]
        if type(count) is not int or count < 0:
            raise Sap2000Error(f"{operation}: invalid NumberResults {count!r}.")
        arrays = []
        for name in _FRAME_FORCE_OUTPUTS[1:]:
            values = result[name]
            if values is None and count == 0:
                values = ()
            if not isinstance(values, (list, tuple)) or len(values) != count:
                raise Sap2000Error(
                    f"{operation}: {name} length does not match NumberResults {count}."
                )
            arrays.append(values)
        if count == 0:
            raise Sap2000Error(
                f"{operation}: no results for the current output selection; "
                "check existing analysis and selected cases/combinations. Analysis was not run."
            )

        forces = []
        for index, values in enumerate(zip(*arrays, strict=True)):
            row = dict(zip(_FRAME_FORCE_OUTPUTS[1:], values, strict=True))
            if row["Obj"] != member_id:
                raise Sap2000Error(f"{operation}: row {index} returned an unexpected object ID.")
            for name in ("Obj", "Elm", "LoadCase"):
                if not isinstance(row[name], str) or not row[name].strip():
                    raise Sap2000Error(f"{operation}: row {index} has invalid {name}.")
            # Unused StepType is a null BSTR in the verified SAP2000 response.
            if row["StepType"] is not None and not isinstance(row["StepType"], str):
                raise Sap2000Error(f"{operation}: row {index} has invalid StepType.")
            for name in ("ObjSta", "ElmSta", "StepNum", "P", "V2", "V3", "T", "M2", "M3"):
                value = row[name]
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise Sap2000Error(f"{operation}: row {index} has non-finite/invalid {name}.")
            forces.append(
                FrameForces(
                    object_id=row["Obj"],
                    station=row["ObjSta"],
                    element_id=row["Elm"],
                    element_station=row["ElmSta"],
                    load_case=row["LoadCase"],
                    step_type=row["StepType"],
                    step_num=row["StepNum"],
                    p=row["P"],
                    v2=row["V2"],
                    v3=row["V3"],
                    t=row["T"],
                    m2=row["M2"],
                    m3=row["M3"],
                )
            )
        # Include all force components to break same-station ties deterministically;
        # retain repeated rows (e.g. element boundaries), never deduplicate/envelope.
        forces.sort(
            key=lambda row: (
                row.load_case,
                row.step_type or "",
                row.step_num,
                row.station,
                row.element_id,
                row.element_station,
                row.p,
                row.v2,
                row.v3,
                row.t,
                row.m2,
                row.m3,
                row.step_type is not None,
            )
        )
        force_unit, length_unit, _temperature = before.units.split("_")
        return AnalysisResult(
            member_id=member_id,
            forces=forces,
            units=ResultUnits(force=force_unit, length=length_unit),
        )

    def _model(self) -> Any:
        if self._application is None:
            raise Sap2000Error("Connect to a running SAP2000 instance before reading inventory.")
        try:
            return self._application.SapModel
        except Exception as exc:
            raise Sap2000Error("Could not access the connected SAP2000 model.") from exc

    @staticmethod
    def _query(
        operation: str, method: Callable[..., Any], outputs: tuple[str, ...], **inputs: Any
    ) -> dict[str, Any]:
        """Decode typed SAP2000v1 output order verified against the installed typelib.

        COM [in,out] parameters precede pRetVal. Do not infer positions from
        value types (counts, coordinates and CSI status can all be numeric).
        """
        try:
            response = method(**inputs)
        except Exception as exc:
            raise Sap2000Error(f"{operation} COM query failed.") from exc
        if not isinstance(response, (list, tuple)) or len(response) != len(outputs) + 1:
            raise Sap2000Error(f"{operation} returned an unexpected COM response shape.")
        *values, return_code = response
        if type(return_code) is not int or return_code != 0:
            raise Sap2000Error(f"{operation} failed with CSI return code {return_code!r}.")
        return dict(zip(outputs, values, strict=True))

    @classmethod
    def _names(
        cls,
        operation: str,
        method: Callable[..., Any],
        *,
        preserve_order: bool = False,
    ) -> list[str]:
        result = cls._query(operation, method, ("NumberNames", "MyName"))
        count, names = result["NumberNames"], result["MyName"]
        # An empty SAFEARRAY may be marshalled as None, () or [].
        if count == 0 and names is None:
            names = ()
        if (
            type(count) is not int
            or count < 0
            or not isinstance(names, (list, tuple))
            or len(names) != count
            or any(not isinstance(name, str) or not name.strip() for name in names)
            or len(set(names)) != count
        ):
            raise Sap2000Error(f"{operation} returned invalid names/count.")
        return list(names) if preserve_order else sorted(names)

    def list_sections(self) -> list[Section]:
        model = self._model()
        sections = []
        for name in self._names("PropFrame.GetNameList", model.PropFrame.GetNameList):
            result = self._query(
                f"PropFrame.GetMaterial({name})",
                model.PropFrame.GetMaterial,
                ("MatProp",),
                Name=name,
            )
            material = result["MatProp"]
            if not isinstance(material, str):
                raise Sap2000Error(f"PropFrame.GetMaterial({name}) returned an invalid material.")
            sections.append(Section(name=name, material=material or None))
        return sections

    def list_members(self) -> list[Member]:
        """Length is the Global I-J chord in present length units, not analysis length.

        Section is CSI PropName (current concrete property), not SAuto (the
        auto-select list). Material is available by joining Section.name.
        """
        members, _nodes = self._read_members_and_nodes(self._model())
        return members

    def _read_members_and_nodes(self, model: Any) -> tuple[list[Member], list[Node]]:
        nodes: dict[str, Node] = {}

        def point_coordinates(name: str) -> tuple[float, float, float]:
            if name not in nodes:
                result = self._query(
                    f"PointObj.GetCoordCartesian({name})",
                    model.PointObj.GetCoordCartesian,
                    ("X", "Y", "Z"),
                    Name=name,
                    CSys="Global",
                )
                try:
                    position = Point3D(x=result["X"], y=result["Y"], z=result["Z"])
                except ValidationError as exc:
                    raise Sap2000Error(
                        f"PointObj.GetCoordCartesian({name}) returned invalid XYZ."
                    ) from exc
                nodes[name] = Node(id=name, position=position)
            position = nodes[name].position
            return position.x, position.y, position.z

        members = []
        for name in self._names("FrameObj.GetNameList", model.FrameObj.GetNameList):
            points = self._query(
                f"FrameObj.GetPoints({name})",
                model.FrameObj.GetPoints,
                ("Point1", "Point2"),
                Name=name,
            )
            start, end = points["Point1"], points["Point2"]
            if any(not isinstance(point, str) or not point.strip() for point in (start, end)):
                raise Sap2000Error(f"FrameObj.GetPoints({name}) returned invalid endpoints.")
            assignment = self._query(
                f"FrameObj.GetSection({name})",
                model.FrameObj.GetSection,
                ("PropName", "SAuto"),
                Name=name,
            )
            section = assignment["PropName"]
            if not isinstance(section, str) or not isinstance(assignment["SAuto"], str):
                raise Sap2000Error(f"FrameObj.GetSection({name}) returned an invalid assignment.")
            length = math.dist(point_coordinates(start), point_coordinates(end))
            if not math.isfinite(length):
                raise Sap2000Error(f"Frame {name} has a non-finite derived length.")
            members.append(
                Member(
                    id=name,
                    name=name,
                    section=None if section in ("", "None") else section,
                    start_node=start,
                    end_node=end,
                    length=length,
                )
            )
        return members, [nodes[name] for name in sorted(nodes)]

    def read_structural_model(self) -> StructuralModel:
        """Build a validated snapshot of frame endpoints in present units.

        Does not enumerate isolated points or convert coordinates/lengths.
        """
        model = self._model()
        try:
            info = self._read_model_info(self._application)
            sections = self.list_sections()
            members, nodes = self._read_members_and_nodes(model)
            if self._read_model_info(self._application) != info:
                raise Sap2000Error(
                    "Model metadata or present units changed while reading geometry."
                )
        except (Sap2000Error, ValidationError):
            raise
        except Exception as exc:
            raise Sap2000Error("Could not read SAP2000 structural geometry.") from exc
        return StructuralModel(
            model_info=info,
            length_unit=info.units.split("_")[1],
            nodes=nodes,
            sections=sections,
            members=members,
        )

    @staticmethod
    def _read_model_info(application: Any) -> ModelInfo:
        model = application.SapModel
        # Typed comtypes returns output parameters followed by the CSI return code.
        version, _version_number, return_code = model.GetVersion()
        if return_code != 0:
            raise Sap2000Error(f"GetVersion failed with CSI return code {return_code}.")
        if not isinstance(version, str) or not version.strip():
            raise Sap2000Error("GetVersion returned an empty or invalid version.")
        # These two OAPI methods return values directly, not CSI status codes.
        path = model.GetModelFilename(True)
        if not isinstance(path, str) or not path.strip():
            raise Sap2000Error("No saved model is loaded; open an existing .sdb model.")
        unit_code = model.GetPresentUnits()
        if unit_code not in _UNITS:
            raise Sap2000Error(f"GetPresentUnits returned unsupported units: {unit_code!r}.")
        return ModelInfo(
            software="SAP2000",
            version=version,
            model_name=PureWindowsPath(path).name,
            model_path=path,
            units=_UNITS[unit_code],
        )
