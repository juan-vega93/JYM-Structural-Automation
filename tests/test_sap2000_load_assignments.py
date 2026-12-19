from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from jym_structural.adapters.sap2000 import ComSap2000Gateway, Sap2000Error, StaticLinearPatternLoad


@pytest.fixture
def connected():
    patterns = {"TEST": (8, 0.0)}
    points = {"24": []}
    cases = {}
    point = Mock(spec=["GetNameList", "GetLoadForce", "SetLoadForce"])
    point.GetNameList.return_value = (1, ["24"], 0)

    def read(*, Name, ItemType):
        rows = points[Name]
        arrays = list(zip(*rows, strict=True)) if rows else [()] * 10
        return (len(rows), *arrays, 0)

    def assign(*, Name, LoadPat, Value, Replace, CSys, ItemType):
        assert Replace is False and CSys == "Global" and ItemType == 0
        points[Name].append((Name, LoadPat, 0, "GLOBAL", *Value))
        return (Value, 0)

    point.GetLoadForce.side_effect = read
    point.SetLoadForce.side_effect = assign
    pattern = Mock(spec=["GetNameList", "GetLoadType", "GetSelfWTMultiplier"])
    pattern.GetNameList.side_effect = lambda: (len(patterns), list(patterns), 0)
    pattern.GetLoadType.return_value = (8, 0)
    pattern.GetSelfWTMultiplier.return_value = (0.0, 0)
    linear = Mock(spec=["SetCase", "SetLoads", "GetLoads"])

    def create(*, Name):
        assert Name not in cases
        cases[Name] = ([], [], [])
        return 0

    def set_loads(*, Name, NumberLoads, LoadType, LoadName, SF):
        assert NumberLoads == len(LoadType)
        cases[Name] = (LoadType, LoadName, SF)
        return (*cases[Name], 0)

    linear.SetCase.side_effect = create
    linear.SetLoads.side_effect = set_loads
    linear.GetLoads.side_effect = lambda *, Name: (len(cases[Name][0]), *cases[Name], 0)
    load_cases = Mock(spec=["GetNameList", "GetTypeOAPI", "StaticLinear"])
    load_cases.GetNameList.side_effect = lambda: (len(cases), list(cases), 0)
    load_cases.GetTypeOAPI.return_value = (1, 0, 0)
    load_cases.StaticLinear = linear
    model = SimpleNamespace(
        PointObj=point,
        LoadPatterns=pattern,
        LoadCases=load_cases,
        GetVersion=lambda: ("26.2.0", 26.2, 0),
        GetModelFilename=lambda flag: "C:/copy.sdb",
        GetPresentUnits=lambda: 8,
    )
    gateway = ComSap2000Gateway(attach=lambda: SimpleNamespace(SapModel=model))
    gateway.connect_to_running_instance()
    return gateway, model, points, cases


def assign(gateway, **changes):
    args = {
        "joint": "24",
        "pattern": "TEST",
        "values": (1.0, 2.0, 3.0, 4.0, 5.0, 6.0),
        "expected_units": "kgf_m_C",
    }
    args.update(changes)
    return gateway.assign_joint_force_load(**args)


def test_joint_assignment_readback_no_overwrite(connected):
    gateway, model, _, _ = connected
    assert gateway.get_joint_force_loads("24") == []
    result = assign(gateway)
    assert result.values == (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
    assert result.units == "kgf_m_C" and result.coordinate_system == "Global"
    with pytest.raises(Sap2000Error, match="already has"):
        assign(gateway)
    model.PointObj.SetLoadForce.assert_called_once()


@pytest.mark.parametrize(
    "changes",
    [
        {"expected_units": "N_m_C"},
        {"joint": "missing"},
        {"pattern": "missing"},
        {"values": (1.0,)},
        {"values": (True, 0.0, 0.0, 0.0, 0.0, 0.0)},
        {"values": (float("nan"), 0.0, 0.0, 0.0, 0.0, 0.0)},
        {"joint": " "},
    ],
)
def test_joint_preflight_rejects_without_writes(connected, changes):
    gateway, model, _, _ = connected
    with pytest.raises(Sap2000Error):
        assign(gateway, **changes)
    model.PointObj.SetLoadForce.assert_not_called()


@pytest.mark.parametrize("reply", [None, ([], 5), ([], 0), ([1], 0), ([], True)])
def test_joint_write_bad_return_no_retry(connected, reply):
    gateway, model, _, _ = connected
    model.PointObj.SetLoadForce.side_effect = None
    model.PointObj.SetLoadForce.return_value = reply
    with pytest.raises(Sap2000Error, match="Mutation may have occurred"):
        assign(gateway)
    model.PointObj.SetLoadForce.assert_called_once()


@pytest.mark.parametrize(
    "reply", [None, (0,), (-1, *[[]] * 10, 0), (1, *[[]] * 10, 0), (0, *[[]] * 10, 1)]
)
def test_joint_bad_read_response(connected, reply):
    gateway, model, _, _ = connected
    model.PointObj.GetLoadForce.side_effect = None
    model.PointObj.GetLoadForce.return_value = reply
    with pytest.raises(Sap2000Error):
        gateway.get_joint_force_loads("24")


def test_create_case_verified_and_collision(connected):
    gateway, model, _, cases = connected
    loads = (StaticLinearPatternLoad(pattern="TEST", scale_factor=-0.5),)
    result = gateway.create_static_linear_case("CASE", loads=loads)
    assert result.loads == loads
    assert gateway.list_load_cases() == ["CASE"]
    assert gateway.get_static_linear_case("CASE") == result
    with pytest.raises(Sap2000Error, match="already exists"):
        gateway.create_static_linear_case("CASE", loads=loads)
    model.LoadCases.StaticLinear.SetCase.assert_called_once()
    assert len(cases) == 1


@pytest.mark.parametrize(
    "loads",
    [
        (),
        [],
        ({"pattern": "TEST"},),
        (StaticLinearPatternLoad(pattern="missing"),),
        (StaticLinearPatternLoad(pattern="TEST"), StaticLinearPatternLoad(pattern="TEST")),
        (
            StaticLinearPatternLoad(pattern="TEST").model_copy(
                update={"scale_factor": float("inf")}
            ),
        ),
    ],
)
def test_case_preflight(connected, loads):
    gateway, model, _, _ = connected
    with pytest.raises(Sap2000Error):
        gateway.create_static_linear_case("CASE", loads=loads)
    model.LoadCases.StaticLinear.SetCase.assert_not_called()


@pytest.mark.parametrize("reply", [None, True, 5, (0,)])
def test_setcase_failure_no_retry(connected, reply):
    gateway, model, _, _ = connected
    model.LoadCases.StaticLinear.SetCase.side_effect = None
    model.LoadCases.StaticLinear.SetCase.return_value = reply
    with pytest.raises(Sap2000Error, match="Mutation may have occurred"):
        gateway.create_static_linear_case("CASE", loads=(StaticLinearPatternLoad(pattern="TEST"),))
    model.LoadCases.StaticLinear.SetCase.assert_called_once()
    model.LoadCases.StaticLinear.SetLoads.assert_not_called()


@pytest.mark.parametrize("reply", [None, ([], [], [], 4), (["Load"], ["OTHER"], [1.0], 0)])
def test_setloads_failure_no_retry(connected, reply):
    gateway, model, _, _ = connected
    model.LoadCases.StaticLinear.SetLoads.side_effect = None
    model.LoadCases.StaticLinear.SetLoads.return_value = reply
    with pytest.raises(Sap2000Error, match="Mutation may have occurred"):
        gateway.create_static_linear_case("CASE", loads=(StaticLinearPatternLoad(pattern="TEST"),))
    model.LoadCases.StaticLinear.SetLoads.assert_called_once()


def test_wrong_case_type_rejected(connected):
    gateway, model, _, cases = connected
    cases["CASE"] = (["Load"], ["TEST"], [1.0])
    model.LoadCases.GetTypeOAPI.return_value = (2, 0, 0)
    with pytest.raises(Sap2000Error, match="not a static linear"):
        gateway.get_static_linear_case("CASE")


@pytest.mark.parametrize(
    "reply",
    [
        None,
        (1, [], [], [], 0),
        (1, ["Accel"], ["UX"], [1.0], 0),
        (1, ["Load"], ["TEST"], [True], 0),
    ],
)
def test_case_bad_read(connected, reply):
    gateway, model, _, cases = connected
    cases["CASE"] = (["Load"], ["TEST"], [1.0])
    model.LoadCases.StaticLinear.GetLoads.side_effect = None
    model.LoadCases.StaticLinear.GetLoads.return_value = reply
    with pytest.raises(Sap2000Error):
        gateway.get_static_linear_case("CASE")


def test_unconnected_commands_never_attach():
    attach = Mock()
    gateway = ComSap2000Gateway(attach=attach)
    for operation in (
        lambda: assign(gateway),
        lambda: gateway.get_joint_force_loads("24"),
        gateway.list_load_cases,
        lambda: gateway.get_static_linear_case("CASE"),
        lambda: gateway.create_static_linear_case(
            "CASE", loads=(StaticLinearPatternLoad(pattern="TEST"),)
        ),
    ):
        with pytest.raises(Sap2000Error, match="Connect to a running"):
            operation()
    attach.assert_not_called()
