from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from jym_structural.adapters.sap2000 import (
    ComSap2000Gateway,
    JointResults,
    OutputSelection,
    Sap2000Error,
)


@pytest.fixture
def connected():
    state = {"cases": {"A"}, "combinations": set()}
    setup = Mock(
        spec=[
            "GetCaseSelectedForOutput",
            "GetComboSelectedForOutput",
            "SetCaseSelectedForOutput",
            "SetComboSelectedForOutput",
            "DeselectAllCasesAndCombosForOutput",
        ]
    )
    setup.GetCaseSelectedForOutput.side_effect = lambda *, Name: (Name in state["cases"], 0)
    setup.GetComboSelectedForOutput.side_effect = lambda *, Name: (Name in state["combinations"], 0)

    def clear():
        state["cases"].clear()
        state["combinations"].clear()
        return 0

    setup.DeselectAllCasesAndCombosForOutput.side_effect = clear
    setup.SetCaseSelectedForOutput.side_effect = lambda *, Name, Selected: (
        state["cases"].add(Name) or 0
    )
    setup.SetComboSelectedForOutput.side_effect = lambda *, Name, Selected: (
        state["combinations"].add(Name) or 0
    )
    reply = (1, ["24"], ["e"], ["A"], [None], [0.0], *[[float(n)] for n in range(1, 7)], 0)
    results = Mock(spec=["Setup", "JointDispl", "JointReact"])
    results.Setup = setup
    results.JointDispl.return_value = reply
    results.JointReact.return_value = reply
    model = SimpleNamespace(
        Results=results,
        PointObj=SimpleNamespace(GetNameList=lambda: (1, ["24"], 0)),
        LoadCases=SimpleNamespace(GetNameList=lambda: (2, ["A", "B"], 0)),
        RespCombo=SimpleNamespace(GetNameList=lambda: (1, ["C"], 0)),
        GetVersion=lambda: ("26.2.0", 26.2, 0),
        GetModelFilename=lambda flag: "C:/copy.sdb",
        GetPresentUnits=lambda: 8,
    )
    gateway = ComSap2000Gateway(attach=lambda: SimpleNamespace(SapModel=model))
    gateway.connect_to_running_instance()
    return gateway, model


def test_selection_roundtrip_restore(connected):
    gateway, _ = connected
    original = gateway.get_output_selection()
    assert original.cases == ("A",)
    selected = gateway.set_output_selection(OutputSelection(cases=("B",), combinations=("C",)))
    assert selected == OutputSelection(cases=("B",), combinations=("C",))
    assert gateway.set_output_selection(original) == original
    assert gateway.set_output_selection(OutputSelection()) == OutputSelection()


@pytest.mark.parametrize(
    "selection",
    [
        None,
        {},
        OutputSelection(cases=("missing",)),
        OutputSelection(cases=("A", "A")),
        OutputSelection(combinations=("missing",)),
    ],
)
def test_invalid_selection_preflight(connected, selection):
    gateway, model = connected
    with pytest.raises(Sap2000Error):
        gateway.set_output_selection(selection)
    model.Results.Setup.DeselectAllCasesAndCombosForOutput.assert_not_called()


@pytest.mark.parametrize("reply", [None, 1, True, (0,)])
def test_selection_csi_error_no_retry(connected, reply):
    gateway, model = connected
    method = model.Results.Setup.DeselectAllCasesAndCombosForOutput
    method.side_effect = None
    method.return_value = reply
    with pytest.raises(Sap2000Error, match="partially changed"):
        gateway.set_output_selection(OutputSelection(cases=("B",)))
    method.assert_called_once()


@pytest.mark.parametrize("value", [1, "true", None])
def test_invalid_selection_bool(connected, value):
    gateway, model = connected
    model.Results.Setup.GetCaseSelectedForOutput.side_effect = None
    model.Results.Setup.GetCaseSelectedForOutput.return_value = (value, 0)
    with pytest.raises(Sap2000Error, match="invalid bool"):
        gateway.get_output_selection()


@pytest.mark.parametrize("reactions", [True, False])
def test_read_joint_snapshots_units_and_no_mutations(connected, reactions):
    gateway, model = connected
    result = (
        gateway.get_joint_reactions("24") if reactions else gateway.get_joint_displacements("24")
    )
    assert result.rows[0].values == (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
    assert result.rows[0].step_type is None
    assert result.component_units == (
        ("kgf",) * 3 + ("kgf*m",) * 3 if reactions else ("m",) * 3 + ("rad",) * 3
    )
    assert JointResults.model_validate_json(result.model_dump_json()) == result
    model.Results.Setup.DeselectAllCasesAndCombosForOutput.assert_not_called()


@pytest.mark.parametrize(
    "reply", [None, (0,), (0, *[[]] * 11, 0), (1, *[[]] * 11, 0), (1, *[[]] * 11, 2)]
)
def test_bad_joint_response(connected, reply):
    gateway, model = connected
    model.Results.JointDispl.return_value = reply
    with pytest.raises(Sap2000Error):
        gateway.get_joint_displacements("24")


@pytest.mark.parametrize(
    "index,value",
    [(1, ["other"]), (3, ["unselected"]), (5, [float("nan")]), (6, [True]), (2, [""])],
)
def test_invalid_row_data(connected, index, value):
    gateway, model = connected
    reply = list(model.Results.JointDispl.return_value)
    reply[index] = value
    model.Results.JointDispl.return_value = reply
    with pytest.raises(Sap2000Error):
        gateway.get_joint_displacements("24")


def test_missing_joint_and_connection(connected):
    gateway, model = connected
    with pytest.raises(Sap2000Error, match="does not exist"):
        gateway.get_joint_reactions("missing")
    model.Results.JointReact.assert_not_called()
    unconnected = ComSap2000Gateway(attach=Mock())
    with pytest.raises(Sap2000Error, match="Connect to a running"):
        unconnected.get_joint_displacements("24")
