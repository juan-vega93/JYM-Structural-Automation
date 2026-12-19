"""Minimal MCP stdio tools, protocol 2025-06-18, synchronous COM-owning thread.

Only connect, inventory and existing-result queries are exposed. JSON-RPC input
is one UTF-8 message per line. No arbitrary Python execution or write commands.
"""

import json
import sys

from pydantic import ValidationError

from jym_structural.adapters.sap2000 import ComSap2000Gateway
from jym_structural.workflows.sap2000 import ResultsRequest, collect_results

EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}
TOOLS = [
    {
        "name": "sap2000_connect",
        "description": "Attach to existing SAP2000; never start a new instance.",
        "inputSchema": EMPTY,
    },
    {
        "name": "sap2000_inventory",
        "description": "Read existing sections, members, patterns and case names.",
        "inputSchema": EMPTY,
    },
    {
        "name": "sap2000_results",
        "description": "Read selected objects from an already analyzed case; temporarily select output then restore it. Never analyzes or writes loads.",
        "inputSchema": ResultsRequest.model_json_schema(),
    },
]


class Server:
    def __init__(self, gateway=None):
        self.gateway = gateway if gateway is not None else ComSap2000Gateway()
        self.initialized = False
        self.ready = False

    def dispatch(self, message):
        identifier = message.get("id") if isinstance(message, dict) else None

        def error(code, text):
            return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": text}}

        if (
            not isinstance(message, dict)
            or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str)
        ):
            return error(-32600, "Invalid Request")
        if "id" not in message:
            if message["method"] == "notifications/initialized" and self.initialized:
                self.ready = True
            return None
        if type(identifier) not in (int, str):
            return error(-32600, "Invalid request id")
        method, params = message["method"], message.get("params", {})
        if not isinstance(params, dict):
            return error(-32602, "params must be an object")
        if method == "ping":
            result = {}
        elif method == "initialize":
            if self.initialized:
                return error(-32600, "Already initialized")
            if (
                not isinstance(params.get("protocolVersion"), str)
                or not isinstance(params.get("capabilities"), dict)
                or not isinstance(params.get("clientInfo"), dict)
            ):
                return error(-32602, "Invalid initialize parameters")
            self.initialized = True
            result = {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "jym-sap2000", "version": "0.1.0"},
            }
        elif not self.ready:
            return error(-32000, "Initialize the session first")
        elif method == "tools/list":
            if params.get("cursor"):
                return error(-32602, "Invalid cursor")
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments", {})
            if name not in {tool["name"] for tool in TOOLS}:
                return error(-32602, "Unknown tool")
            if not isinstance(args, dict):
                return error(-32602, "arguments must be an object")
            try:
                if name != "sap2000_results" and args:
                    return error(-32602, "This tool accepts no arguments")
                if name == "sap2000_connect":
                    data = self.gateway.connect_to_running_instance().model_dump(mode="json")
                elif name == "sap2000_inventory":
                    data = {
                        "sections": [
                            x.model_dump(mode="json") for x in self.gateway.list_sections()
                        ],
                        "members": [x.model_dump(mode="json") for x in self.gateway.list_members()],
                        "patterns": [
                            x.model_dump(mode="json") for x in self.gateway.list_load_patterns()
                        ],
                        "cases": self.gateway.list_load_cases(),
                    }
                else:
                    data = collect_results(self.gateway, ResultsRequest.model_validate(args))
                result = {
                    "content": [{"type": "text", "text": json.dumps(data, allow_nan=False)}],
                    "isError": False,
                }
            except ValidationError as exc:
                return error(-32602, str(exc))
            except Exception as exc:  # noqa: BLE001 - tool failures must remain valid MCP responses
                result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        else:
            return error(-32601, "Method not found")
        return {"jsonrpc": "2.0", "id": identifier, "result": result}


def main():
    # Keep all COM creation and calls in this single thread; no async worker pool.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    server = Server()
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except ValueError:
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        else:
            response = server.dispatch(message)
        if response is not None:
            print(json.dumps(response, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
