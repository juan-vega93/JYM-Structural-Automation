import subprocess
import sys
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from jym_structural.adapters.sap2000 import (
    ComSap2000Gateway,
    LoadPatternInfo,
    Sap2000Error,
    Sap2000LoadPatternCommands,
)


@pytest.fixture
def connected():
    patterns = Mock(spec=["GetNameList", "GetLoadType", "GetSelfWTMultiplier", "Add"])
    data = {"z": (8, 0.0), "A": (1, -1.0)}
    patterns.GetNameList.side_effect = lambda: (len(data), list(data), 0)
    patterns.GetLoadType.side_effect = lambda *, Name: (data[Name][0], 0)
    patterns.GetSelfWTMultiplier.side_effect = lambda *, Name: (data[Name][1], 0)

    def add(*, Name, MyType, SelfWTMultiplier, AddAnalysisCase):
        assert Name not in data
        data[Name] = (MyType, SelfWTMultiplier)
        return 0

    patterns.Add.side_effect = add
    model = Mock(spec=["LoadPatterns", "GetVersion", "GetModelFilename", "GetPresentUnits"])
    model.LoadPatterns = patterns
    model.GetVersion.return_value = ("26.2.0", 26.2, 0)
    model.GetModelFilename.return_value = r"C:\Models\copy.sdb"
    model.GetPresentUnits.return_value = 8
    attach = Mock(return_value=Mock(SapModel=model))
    gateway = ComSap2000Gateway(attach=attach)
    gateway.connect_to_running_instance()
    model.reset_mock()
    return gateway, model, patterns, data, attach


def test_list_preserves_order_and_metadata(connected):
    gateway, model, _, _, attach = connected
    commands: Sap2000LoadPatternCommands = gateway
    result = commands.list_load_patterns()
    assert [p.name for p in result] == ["z", "A"]
    assert result[1].self_weight_multiplier == -1
    assert all(isinstance(p, LoadPatternInfo) for p in result)
    assert {call[0] for call in model.mock_calls} == {
        "LoadPatterns.GetNameList",
        "LoadPatterns.GetLoadType",
        "LoadPatterns.GetSelfWTMultiplier",
    }
    attach.assert_called_once()


@pytest.mark.parametrize("names", [None, [], ()])
def test_empty_inventory(connected, names):
    gateway, _, patterns, _, _ = connected
    patterns.GetNameList.side_effect = None
    patterns.GetNameList.return_value = (0, names, 0)
    assert gateway.list_load_patterns() == []


def test_get_exact_and_missing(connected):
    gateway, _, patterns, _, _ = connected
    assert gateway.get_load_pattern("A").pattern_type == 1
    for name in ("a", " A", "missing"):
        with pytest.raises(Sap2000Error, match="does not exist"):
            gateway.get_load_pattern(name)
    patterns.Add.assert_not_called()


@pytest.mark.parametrize("weight", [0, -2.0, 0.125])
@pytest.mark.parametrize("case", [False, True])
def test_create_readback_and_only_loadpattern_operations(connected, weight, case):
    gateway, model, patterns, data, attach = connected
    before = dict(data)
    created = gateway.create_load_pattern(
        " HT_01 ", pattern_type=8, self_weight_multiplier=weight, add_analysis_case=case
    )
    assert created == LoadPatternInfo(name=" HT_01 ", pattern_type=8, self_weight_multiplier=weight)
    patterns.Add.assert_called_once_with(
        Name=" HT_01 ", MyType=8, SelfWTMultiplier=float(weight), AddAnalysisCase=case
    )
    assert {name: data[name] for name in before} == before
    assert all(call[0].startswith("LoadPatterns.") for call in model.mock_calls)
    attach.assert_called_once()
    assert LoadPatternInfo.model_validate_json(created.model_dump_json()) == created
    with pytest.raises(ValidationError, match="frozen"):
        created.name = "changed"


def test_create_defaults_and_case_sensitive_names(connected):
    gateway, _, patterns, _, _ = connected
    assert gateway.create_load_pattern("a", pattern_type=-1).name == "a"
    patterns.Add.assert_called_once_with(
        Name="a", MyType=-1, SelfWTMultiplier=0.0, AddAnalysisCase=False
    )


def test_collision_never_writes(connected):
    gateway, _, patterns, _, _ = connected
    with pytest.raises(Sap2000Error, match="already exists"):
        gateway.create_load_pattern("A", pattern_type=8)
    patterns.Add.assert_not_called()


@pytest.mark.parametrize("name", ["", " \t", None, 1])
@pytest.mark.parametrize("method", ["get", "create"])
def test_invalid_name(connected, name, method):
    gateway, model, _, _, _ = connected
    with pytest.raises(Sap2000Error):
        if method == "get":
            gateway.get_load_pattern(name)
        else:
            gateway.create_load_pattern(name, pattern_type=8)
    assert not model.mock_calls


@pytest.mark.parametrize(
    "changes",
    [
        {"pattern_type": True},
        {"pattern_type": 8.0},
        {"pattern_type": "8"},
        *[
            {"self_weight_multiplier": x}
            for x in (float("nan"), float("inf"), -float("inf"), True, "0")
        ],
        *[{"add_analysis_case": x} for x in (1, 0, "true", None)],
    ],
)
def test_strict_creation_inputs(connected, changes):
    gateway, model, _, _, _ = connected
    args = {"pattern_type": 8, **changes}
    with pytest.raises(Sap2000Error):
        gateway.create_load_pattern("new", **args)
    assert not model.mock_calls


@pytest.mark.parametrize("operation", ["list", "get", "create"])
def test_connection_required_no_automatic_attach(operation):
    attach = Mock()
    gateway = ComSap2000Gateway(attach=attach)
    with pytest.raises(Sap2000Error, match="Connect to a running"):
        if operation == "list":
            gateway.list_load_patterns()
        elif operation == "get":
            gateway.get_load_pattern("A")
        else:
            gateway.create_load_pattern("new", pattern_type=8)
    attach.assert_not_called()


@pytest.mark.parametrize("reply", [7, None, (0,), False, "0"])
def test_add_failure_or_malformed_no_retry(connected, reply):
    gateway, _, patterns, _, _ = connected
    patterns.Add.side_effect = None
    patterns.Add.return_value = reply
    with pytest.raises(Sap2000Error, match="LoadPatterns.Add.*Mutation may have occurred"):
        gateway.create_load_pattern("new", pattern_type=8)
    patterns.Add.assert_called_once()


def test_com_add_error_reports_ambiguous_mutation(connected):
    gateway, _, patterns, _, _ = connected
    patterns.Add.side_effect = OSError("COM disconnected")
    with pytest.raises(Sap2000Error, match="COM disconnected.*Mutation may have occurred"):
        gateway.create_load_pattern("new", pattern_type=8)
    patterns.Add.assert_called_once()


@pytest.mark.parametrize(
    "reply",
    [
        None,
        (0,),
        (2, ["A"], 0),
        (2, ["A", "A"], 0),
        (1, ["A"], 5),
        (True, ["A"], 0),
        (1, [None], 0),
    ],
)
def test_malformed_inventory(connected, reply):
    gateway, _, patterns, _, _ = connected
    patterns.GetNameList.side_effect = None
    patterns.GetNameList.return_value = reply
    with pytest.raises(Sap2000Error, match="LoadPatterns.GetNameList"):
        gateway.list_load_patterns()
    patterns.Add.assert_not_called()


@pytest.mark.parametrize(
    "method,reply",
    [
        ("GetLoadType", None),
        ("GetLoadType", (8,)),
        ("GetLoadType", (8, 4)),
        ("GetLoadType", (True, 0)),
        ("GetLoadType", (8.0, 0)),
        ("GetSelfWTMultiplier", (0, 5)),
        ("GetSelfWTMultiplier", (None, 0)),
        ("GetSelfWTMultiplier", (float("nan"), 0)),
        ("GetSelfWTMultiplier", ("0", 0)),
    ],
)
def test_malformed_or_failed_get(connected, method, reply):
    gateway, _, patterns, _, _ = connected
    query = getattr(patterns, method)
    query.side_effect = None
    query.return_value = reply
    with pytest.raises(Sap2000Error, match="LoadPatterns"):
        gateway.get_load_pattern("A")


@pytest.mark.parametrize("failure", ["missing", "removed", "type", "weight", "read_code"])
def test_post_add_validation_failure_warns_no_rollback(connected, failure):
    gateway, _, patterns, data, _ = connected

    def add(**kwargs):
        if failure != "missing":
            data[kwargs["Name"]] = (
                9 if failure == "type" else 8,
                1.0 if failure == "weight" else 0.0,
            )
        if failure == "removed":
            data.pop("A")
        if failure == "read_code":
            patterns.GetLoadType.side_effect = lambda **kw: (8, 6)
        return 0

    patterns.Add.side_effect = add
    with pytest.raises(Sap2000Error, match="Mutation may have occurred"):
        gateway.create_load_pattern("new", pattern_type=8)
    patterns.Add.assert_called_once()


def test_core_cold_import_does_not_load_adapter_or_comtypes():
    script = """
import sys
import jym_structural.core
assert not any(n.startswith(('comtypes', 'jym_structural.adapters')) for n in sys.modules)
"""
    subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True)
