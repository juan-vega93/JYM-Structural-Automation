# B1.7/B1.8 — Joint forces and static linear cases

Two separate capabilities are explicitly implemented by ComSap2000Gateway:
Sap2000JointLoadCommands and Sap2000StaticLinearCaseCommands. They operate on the
existing connection in its COM thread and never reconnect automatically.

Public API (all exported through jym_structural.adapters.sap2000):

```python
# get_joint_force_loads(joint: str) -> list[JointForceLoad]
# assign_joint_force_load(joint, pattern, *, values, expected_units) -> JointForceLoad
# list_load_cases() -> list[str]
# get_static_linear_case(name: str) -> StaticLinearCaseInfo
# create_static_linear_case(name, *, loads: tuple[StaticLinearPatternLoad, ...]) -> StaticLinearCaseInfo
from jym_structural.adapters.sap2000 import StaticLinearPatternLoad

loads = (StaticLinearPatternLoad(pattern="existing pattern", scale_factor=1.0),)
```

## Joint loads

values is a strict tuple of six finite numbers in CSI order F1,F2,F3,M1,M2,M3.
Integers are accepted as numbers; booleans, numeric strings and nonfinite values
are rejected. Both joint and pattern must already exist. Names are preserved
exactly. expected_units must equal the present SAP2000 unit label exactly before
writing. Model metadata/units are rechecked around reads and assignment.

Writes support Global only. Read queries preserve other coordinate system labels;
SAP's GLOBAL output is normalized to Global only at this COM boundary. Returned
JointForceLoad includes captured units, coordinate_system and load_step for
traceability. Units are not inferred from magnitudes or converted.

Any existing force assignment on the joint in the requested pattern is a collision,
even if its vector is zero or matches the request. SetLoadForce uses Replace=False
but never intentionally accumulates on an existing assignment. Read-back must
match all six values, global system and step zero, and retain other assignments.

## Static linear cases

list_load_cases retains SAP inventory order and includes names of all case types.
get_static_linear_case checks CSI GetTypeOAPI CaseType=1 (static linear) before
calling StaticLinear.GetLoads. This limited DTO supports Load entries referring
to patterns; acceleration entries fail explicitly instead of being misrepresented.

Case creation requires a nonempty tuple of validated StaticLinearPatternLoad
objects with unique pattern names and finite scale factors. Negative/zero scales
are allowed. Existing case names are collisions, irrespective of type. All pattern
references are checked before SetCase. SetLoads uses only Load entries, with
verified input/output arrays and exact ordered GetLoads read-back. Inventory must
equal the previous names plus exactly the new case.

Models remain adapter-owned, frozen, strict, without COM objects. Existing Core
and A0.x contracts are unchanged. There is no new generic unit/command framework.

## CSI signatures and failure policy

The generated SAP2000v1 typelib installed for 26.2.0 was inspected:

- PointObj.GetLoadForce returns count, ten arrays, CSI code.
- PointObj.SetLoadForce returns the in/out Value array then CSI code.
- StaticLinear.SetCase returns scalar CSI code.
- StaticLinear.SetLoads returns LoadType, LoadName, SF arrays then CSI code.
- StaticLinear.GetLoads returns count, those three arrays, then CSI code.
- LoadCases.GetTypeOAPI returns CaseType, SubType, CSI code.

Every available CSI code is validated. COM exceptions, malformed arrays/counts,
nonfinite values and read-back discrepancies produce Sap2000Error. Once a write
is attempted errors warn that mutation may have occurred: there is no rollback,
retry or automatic deletion. The APIs are not transactional; inspect partial data
before any intentional retry. No SetPresentUnits, save, unlock, analysis or output
selection is called. Read operations never trigger those commands.

## Real smoke: PASS

Used the authorized open C:\Users\Usuario\Downloads\pm_corregido.sdb copy,
SAP2000 26.2.0, kgf_m_C, unlocked by the user. Formal adapter operations created:

- JYM_B17_LOAD_01: Other, self weight zero, no automatic case.
- Joint 24: Global [1,0,0,0,0,0] in that pattern (1 kgf test force).
- JYM_B18_CASE_01: one Load entry for JYM_B17_LOAD_01, scale 1.

All three read-backs passed. Pattern count 38 -> 39; case count 37 -> 38.
The original joint's HT_01/HL_01 loads remained unchanged. Lock False -> False.
Test objects remain in the open model; no save or analysis was performed.
On-disk SHA256 before/after was unchanged:
24aa84c3a7d8bdb8405d4450339dfbd8ee1ffaca4574781208d470f2a6425e59,
size 132640, mtime_ns 1793025708793807400. This does not imply the in-memory
model was unchanged; the test load/case must be considered before a later analysis.
Full evidence: docs/examples/sap2000_joint_case_validation.json.

38 new fake-COM tests plus all 805 existing tests pass: **843 total**.
Tests cover strict preflight, collisions, CSI errors, malformed reads/writes,
ambiguous partial mutations, no retries, case types and real-shaped read-backs.
One existing pytest cache permission warning remains. Ruff and git diff --check
pass. Geometry creation, distributed loads, combinations, displacement/reaction
readers, output selection workflow and MCP remain separate future capabilities.
