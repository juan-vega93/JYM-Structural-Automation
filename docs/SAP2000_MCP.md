# SAP2000 query workflow and minimal MCP

## Scope

`workflows/sap2000.py` provides ResultsRequest and collect_results. It reads only
the requested frame/joints for one existing case and restores the previous output
selection in finally, including on selection/query failures. Restoration failures
propagate instead of claiming success. There are no load writes, automatic analysis,
file exports or conversions. Inputs and results retain adapter/Core validation.

The workflow deliberately requires existing analyzed results. Creating geometry,
orchestrating writes/analysis and exposing mutating commands through MCP are not
part of this initial transport. The adapter's explicit write methods remain
available to Python callers separately.

## Start the stdio server

```powershell
C:/Dev/JYM-Structural-Automation/.venv/Scripts/python.exe -m jym_structural.mcp
```

Use the installed/editable project environment, with comtypes available on Windows.
SAP2000 must already be open under an accessible Windows session/privilege level.
Launching the MCP server does not launch SAP2000. Call sap2000_connect explicitly
before queries. It returns the model path/version/units so the client can verify
the attached model; the server never silently reconnects after query failure.

Example stdio client configuration (merge manually into the chosen MCP client's
configuration; this task did not edit client settings):

```json
{
  "mcpServers": {
    "jym-sap2000": {
      "command": "C:/Dev/JYM-Structural-Automation/.venv/Scripts/python.exe",
      "args": ["-m", "jym_structural.mcp"]
    }
  }
}
```

## Tools

| Tool | Input | Behavior |
| --- | --- | --- |
| sap2000_connect | empty object | Explicit attach and model metadata |
| sap2000_inventory | empty object | Sections, members, load patterns, case names |
| sap2000_results | case, optional frame/displacement_joint/reaction_joint | At least one target required; collect existing results and restore output |

Names must be exact nonblank strings. Result arguments reject unknown fields and
type coercions. Example sap2000_results arguments:

```json
{"case":"HT_01","frame":"4","displacement_joint":"24","reaction_joint":"1"}
```

Selection is temporarily changed during the query and restored afterward; these
tools do not modify structural geometry or loads. Responses contain JSON encoded
in MCP text content, including captured units and source case/station/step metadata.
Errors use JSON-RPC errors for protocol/parameter failures and isError=true tool
content for operational failures. No arbitrary code, save, unlock, case creation,
load assignment, analysis or file-writing tool is exposed.

## Protocol and threading

The dependency-free minimal server explicitly supports MCP protocol 2025-06-18:
initialize, notifications/initialized, ping, tools/list and tools/call, using UTF-8
newline-delimited JSON-RPC over stdio. Only tool capability is advertised; no HTTP,
resources, prompts, subscriptions or sampling is implemented. Unsupported client
versions receive the supported version during negotiation and must decide whether
to continue. No claim of full optional-feature support or universal client
interoperability is made.

All COM creation/calls stay on the same synchronous server thread. stdout contains
only protocol responses. The implementation follows the official specification:
[stdio](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports),
[lifecycle](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle),
[tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).

## Validation

12 new tests, **881 total passing**. Tests cover workflow restoration on failures,
no implicit analysis, explicit connection, tool whitelist, invalid arguments,
operational errors, handshake and an actual stdio subprocess without SAP.
Ruff and git diff --check pass; one existing pytest cache permission warning remains.

Real stdio subprocess validation against the authorized open pm_corregido.sdb,
SAP2000 26.2.0, kgf_m_C: initialize, connect and sap2000_results all passed.
For HT_01 the workflow returned 3 force rows for frame 4, one displacement row
for joint 24 and one reaction row for joint 1, and restored the previous output.
No analysis, save or load write occurred. Full MCP response evidence is in
`docs/examples/sap2000_mcp_validation.json`. This tests the transport and real OAPI
end to end; registering it in a desktop MCP client is a separate configuration step.
