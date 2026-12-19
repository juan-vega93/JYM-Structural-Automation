import json
import subprocess
import sys
from unittest.mock import Mock

import pytest

from jym_structural.adapters.sap2000 import OutputSelection
from jym_structural.core import ModelInfo
from jym_structural.mcp.__main__ import Server
from jym_structural.workflows.sap2000 import ResultsRequest, collect_results


def message(method, params=None, identifier=1):
    return {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params or {}}


def ready(gateway):
    server = Server(gateway)
    result = server.dispatch(
        message(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        )
    )
    assert result["result"]["protocolVersion"] == "2025-06-18"
    assert server.dispatch({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    return server


@pytest.mark.parametrize("failure", [False, True])
def test_workflow_restores_even_on_query_failure(failure):
    gateway = Mock()
    saved = OutputSelection(cases=("old",))
    gateway.get_output_selection.return_value = saved
    gateway.get_member_results.return_value = ModelInfo(software="fixture")
    if failure:
        gateway.get_member_results.side_effect = RuntimeError("no results")
        with pytest.raises(RuntimeError, match="no results"):
            collect_results(gateway, ResultsRequest(case="A", frame="1"))
    else:
        result = collect_results(gateway, ResultsRequest(case="A", frame="1"))
        assert result["output_selection_restored"]
    assert gateway.set_output_selection.call_args.args == (saved,)
    gateway.run_analysis.assert_not_called()


def test_workflow_restores_if_selection_fails():
    gateway = Mock()
    gateway.get_output_selection.return_value = OutputSelection()
    gateway.set_output_selection.side_effect = [RuntimeError("partial"), None]
    with pytest.raises(RuntimeError, match="partial"):
        collect_results(gateway, ResultsRequest(case="A", frame="1"))
    assert gateway.set_output_selection.call_count == 2


def test_workflow_requires_result_target():
    gateway = Mock()
    with pytest.raises(ValueError):
        collect_results(gateway, ResultsRequest(case="A"))
    gateway.get_output_selection.assert_not_called()


def test_tools_are_queries_only_and_connect_explicit():
    gateway = Mock()
    gateway.connect_to_running_instance.return_value = ModelInfo(software="SAP2000")
    server = ready(gateway)
    tools = server.dispatch(message("tools/list"))["result"]["tools"]
    assert {x["name"] for x in tools} == {"sap2000_connect", "sap2000_inventory", "sap2000_results"}
    gateway.connect_to_running_instance.assert_not_called()
    response = server.dispatch(message("tools/call", {"name": "sap2000_connect"}))
    assert not response["result"]["isError"]
    assert json.loads(response["result"]["content"][0]["text"])["software"] == "SAP2000"


@pytest.mark.parametrize(
    "params",
    [
        {"name": "run_analysis"},
        {"name": "sap2000_connect", "arguments": {"x": 1}},
        {"name": "sap2000_results", "arguments": {"case": "A", "frame": 12}},
        {"name": "sap2000_inventory", "arguments": []},
    ],
)
def test_invalid_calls(params):
    server = ready(Mock())
    assert server.dispatch(message("tools/call", params))["error"]["code"] == -32602


def test_tool_failure_is_mcp_error_content():
    gateway = Mock()
    gateway.connect_to_running_instance.side_effect = RuntimeError("No SAP instance")
    server = ready(gateway)
    assert server.dispatch(message("tools/call", {"name": "sap2000_connect"}))["result"]["isError"]


def test_lifecycle_and_invalid_requests():
    server = Server(Mock())
    assert server.dispatch(message("tools/list"))["error"]["code"] == -32000
    assert server.dispatch([])["error"]["code"] == -32600
    assert server.dispatch(message("ping"))["result"] == {}
    server = ready(Mock())
    assert server.dispatch(message("unknown"))["error"]["code"] == -32601
    assert server.dispatch(message("tools/list", {"cursor": "bad"}))["error"]["code"] == -32602


def test_stdio_subprocess_real_framing_without_sap():
    lines = [
        message(
            "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {}}
        ),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        message("tools/list", identifier=2),
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "jym_structural.mcp"],
        input="bad JSON\n" + "\n".join(json.dumps(x) for x in lines) + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    replies = [json.loads(x) for x in proc.stdout.splitlines()]
    assert replies[0]["error"]["code"] == -32700
    assert replies[1]["result"]["serverInfo"]["name"] == "jym-sap2000"
    assert len(replies[2]["result"]["tools"]) == 3
