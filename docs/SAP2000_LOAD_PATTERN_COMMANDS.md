# SAP2000 load pattern commands (B1.6)

This capability extracts only LoadPatterns operations from the real-validated
spike `d2ce287f20dd7f5bb4e73e36c2715811df7aed26`, branch
`spike/sap2000-ht-hl-load-workflow`. It does not depend on the spike at runtime.

## Public contract and result

```python
from jym_structural.adapters.sap2000 import (
    ComSap2000Gateway, LoadPatternInfo, Sap2000LoadPatternCommands,
)

# list_load_patterns(self) -> list[LoadPatternInfo]
# get_load_pattern(self, name: str) -> LoadPatternInfo
# create_load_pattern(
#     self, name: str, *, pattern_type: int,
#     self_weight_multiplier: float = 0.0, add_analysis_case: bool = False,
# ) -> LoadPatternInfo
```

Sap2000LoadPatternCommands is a separate Protocol explicitly implemented by
ComSap2000Gateway. Existing ConnectionGateway, ModelReader, AnalysisRunner and
ResultsReader contracts remain unchanged. No query triggers a write or reconnect.
The gateway must be connected explicitly and used on its initializing COM thread.

LoadPatternInfo lives in `adapters/sap2000/load_models.py`, rather than Core:
`pattern_type` retains vendor-specific CSI enum numbering. It has only name,
pattern_type and self_weight_multiplier; no COM objects or inferred metadata.
The DTO is frozen, strict, rejects extra fields and supports JSON round trips.
Core imports no adapter, comtypes or proprietary enum.

## Validation and behavior

- Name is a strict nonblank string, preserved exactly. No trimming/case folding.
  `HT_01`, `ht_01`, and ` HT_01` are distinct adapter lookup names.
- Pattern type is a strict integer, rejecting booleans, floats and numeric strings.
  No unverified enum-range restriction is imposed. CSI validates supported values.
- Self weight is a finite number; numeric integers are validated into floats.
  Negatives are allowed. NaN/Inf, booleans and strings are rejected.
- AddAnalysisCase is a strict bool, default False. True explicitly permits CSI's
  own automatic case side effect; no StaticLinear API is called by this adapter.

Invalid input raises Sap2000Error before model access. All methods require an
existing connection via `_model()`; they never attach implicitly. List preserves
SAP's inventory order. Get requires exact name presence and raises Sap2000Error
when absent. Reads use separate GetLoadType and GetSelfWTMultiplier queries.

Create checks the existing inventory and rejects collisions before Add. No existing
pattern is interpreted as successful creation. It calls Add exactly once with all
four arguments, validates its scalar return, then rereads the inventory. The
inventory must equal all previous names plus exactly the requested name. Type
and self weight must match the supplied validated values. Only then is the
validated read-back DTO returned.

All available CSI return codes are checked. Nonzero/malformed responses, bad tuple
sizes, invalid metadata, inconsistent counts, duplicate names and COM exceptions
fail explicitly as Sap2000Error with operation context. Legacy geometry inventory
sorting is preserved; the private names helper has an opt-in preserve-order mode
only for this new load-pattern inventory.

CSI is not transactional. If Add succeeds but read-back fails, a pattern may
already exist. Any failure once Add is invoked warns that mutation may have
occurred and requires inspection. There is no automatic retry, rollback, Delete,
overwrite, replace or upsert. This also covers ambiguous COM failures and bad
Add responses.

## Confirmed installed SAP2000 26.2.0 signatures

Generated comtypes `SAP2000v1.cLoadPatterns._methods_` was inspected locally:

| Method | Parameters and return |
| --- | --- |
| Add | Name, MyType, SelfWTMultiplier=0.0, AddAnalysisCase=True; scalar pRetVal |
| GetNameList | NumberNames and MyName in/out; (count, names, pRetVal) |
| GetLoadType | Name, MyType in/out; (MyType, pRetVal) |
| GetSelfWTMultiplier | Name, SelfWTMultiplier in/out; (value, pRetVal) |

The typelib confirms `eLoadPatternType_Other = 8`; the smoke obtains the constant
from the installed module, rather than duplicating a numeric enum in production.
The formal adapter passes AddAnalysisCase=False by default, overriding CSI's True
default deliberately. Existing typed query decoding encapsulates the return shapes.

## Controlled real smoke — 24 October 2026, America/Lima

**OFFLINE TESTS PASS; REAL SMOKE BLOCKED.**

After the offline tests passed, the thin script
`scripts/validate_sap2000_load_pattern.py` used the formal adapter on the existing
authorized `C:\Users\Usuario\Downloads\pm_corregido.sdb` copy. It neither imports
the crane spike nor its positions. Model path/version are checked before creation;
it observes the lock and fingerprints the file without changing either explicitly.

```powershell
.venv/Scripts/python.exe scripts/validate_sap2000_load_pattern.py --expected-model-path C:/Users/Usuario/Downloads/pm_corregido.sdb --record docs/examples/sap2000_load_pattern_validation.json
```

The supplied record already exists and is preserved. A future intentional smoke
needs a new record path. Inspect the model first; use a new explicit pattern name
when the previous test pattern exists. Do not repeat Add automatically after error.

| Observation | Actual result |
| --- | --- |
| SAP version | 26.2.0 |
| Present units | kgf_m_C, unchanged |
| Test name | JYM_B16_TEST_01, initially absent |
| Requested type | Other = 8, confirmed installed constant |
| Self-weight multiplier | 0.0 |
| AddAnalysisCase | False |
| Inventory before / after | 37 / 37; every previous name retained |
| LoadPatterns.Add | Called once; CSI return code 1 |
| Pattern read-back | Not performed after failed Add; name remains absent |
| Lock before / after | True / True |
| File size before / after | 128974 / 128974 bytes |
| File mtime before / after | 2026-10-22T07:50:20.661552+00:00, both |
| File mtime_ns before / after | 1792655420661552200, both |

SHA256 before and after was identical for this **rejected** mutation attempt:
`01a3b52cf7cc58f5e2bcd560503b7d1ecaca50eeecd086c68ba760c351183b71`.
This is not a claim that successful load-pattern creation preserves file contents.
The full inventories/fingerprints and exact error are in
`docs/examples/sap2000_load_pattern_validation.json`.

GetNameList/GetLoadType/GetSelfWTMultiplier queries before and after passed the
adapter's CSI-zero validation. The Add failure propagated with code 1. The observed
lock was True; CSI supplies a status code, not a specific textual cause. No unlock
or second attempt was made, and no created-pattern PASS is claimed.

## Scope and automated validation

### Follow-up: successful smoke after manual unlock

The user subsequently unlocked the same authorized model manually. The follow-up
record `docs/examples/sap2000_load_pattern_validation_unlocked.json` confirms
**REAL SMOKE PASS**: JYM_B16_TEST_01 was created once, with type Other (8), self
weight 0.0 and AddAnalysisCase=False. Adapter read-back matched all requested fields;
all CSI codes consumed on the successful path were zero. Inventory increased from
37 to 38 with all previous names preserved. Lock remained False before/after;
the adapter did not unlock or relock. Units remained kgf_m_C, version 26.2.0.

The file fingerprint before/after was identical:
SHA256 `24aa84c3a7d8bdb8405d4450339dfbd8ee1ffaca4574781208d470f2a6425e59`,
132640 bytes, mtime_ns 1793025708793807400. The successful mutation exists in the
open model; no explicit save was performed, so unchanged on-disk bytes do not mean
the model was unmodified. The test pattern remains as validation evidence.
The intervening locked attempt is preserved separately in
`docs/examples/sap2000_load_pattern_validation_completed.json` as BLOCKED.

64 new fake-COM tests cover list/get/create, SAP order, strict inputs, empty data,
exact names, collisions, malformed/failed responses, read-back mismatch, previous
inventory preservation, ambiguous mutation reporting, connection and no retry.
Restrictive model fakes expose only LoadPatterns and connection reads; tests assert
no other model operation is used by the commands. Cold Core import remains clean.

**805 tests pass**, including all 741 previous tests. One existing pytest cache
permission warning remains. `ruff check src tests scripts` and `git diff --check`
pass. No SetPresentUnits, File.Save/SaveAs, SetModelIsLocked, point/frame/area load
assignments, StaticLinear case configuration, Analyze.RunAnalysis, Results.Setup
or FrameForce was added to this capability. A0.x is untouched; B1.7 is not implemented.
