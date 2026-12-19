# B1.9 — Output selection and joint results

The adapter now explicitly implements Sap2000OutputSelectionCommands and
Sap2000JointResultsReader. No Core, design calculator or existing command contract
is changed. New adapter-owned snapshots are frozen, strict and reject extra fields.

Public exports:

```python
from jym_structural.adapters.sap2000 import OutputSelection

# gateway.get_output_selection() -> OutputSelection
# gateway.set_output_selection(selection: OutputSelection) -> OutputSelection
# gateway.get_joint_displacements(joint: str) -> JointResults
# gateway.get_joint_reactions(joint: str) -> JointResults

# Capture and restore explicitly, including when a result query fails:
# saved = gateway.get_output_selection()
# try:
#     gateway.set_output_selection(OutputSelection(cases=("existing case",)))
#     result = gateway.get_joint_displacements("existing joint")
# finally:
#     gateway.set_output_selection(saved)
```

Selection accepts exact existing case/combo names; duplicates and missing names
fail before deselection. Empty selection explicitly deselects everything. Read-back
must equal the requested sets; returned order follows SAP inventory. All CSI codes
and strict boolean readbacks are checked. If a command fails after deselection,
the selection may be partially changed: the error requires explicit inspection/
restoration. No automatic retry or guessed rollback is introduced.

Joint readers require an existing exact joint ID and read current selected output.
They never select output, analyze, save, unlock, reconnect or convert units.
No results, CSI errors, malformed shapes/counts, nonfinite numbers, unexpected
joint/case labels or changed metadata/selection produce Sap2000Error.
Repeated rows are retained and sorted deterministically. JointResultRow preserves
joint, analysis element, load case/combo, step type (including None), step number
and six signed component values. JointResults records component labels, individual
unit labels, source axes and present unit context; JSON round trips are supported.

JointDispl components are U1/U2/U3 (present length unit) and R1/R2/R3 (rad), in
the point local system. JointReact components are F1/F2/F3 (present force unit)
and M1/M2/M3 (force*length), in Global. No axis rotation is performed.

Installed SAP2000v1 typelib signatures were inspected directly: JointDispl and
JointReact take Name, ItemTypeElm and in/out NumberResults plus eleven arrays;
comtypes returns those twelve outputs followed by CSI status. Setup selection
setters return scalar status; selection getters return Selected then status.

## Validation

26 new tests, **869 total passing**. Coverage includes set/get/restore, missing/
duplicate names, partial-command failures, strict bools, array errors, CSI errors,
provenance, units and snapshot JSON. One existing pytest cache permission warning
remains. Ruff and git diff --check pass.

Real validation used SAP2000 26.2.0 on the authorized open
C:\Users\Usuario\Downloads\pm_corregido.sdb in kgf_m_C. Existing output HL_11
was captured, HT_01 selected and verified, then HL_11 restored and verified in
finally. **Output selection/restoration PASS.** JointDispl("24") and JointReact("1")
both returned CSI status 1: **real result reads BLOCKED**, not PASS. No valid
displacement/reaction rows are claimed. No analysis was run to regenerate results.
Evidence: `docs/examples/sap2000_joint_results_validation.json`.

The previous user-authorized unlock and model edits can invalidate results; this
record does not assert a specific cause for CSI status 1. A successful real query
requires valid existing analyzed results and appropriate joints/output cases.
MCP, geometry creation and integrated analysis workflows remain outside this block.

## Successful follow-up after user-run analysis

After the user explicitly ran analysis, both real queries passed on the same
authorized model and SAP2000 26.2.0. For HT_01, joint 24 returned one displacement
row: U1=0.01756036386993035 m, U2=0.0002491249987170449 m,
U3=-0.002067050118213889 m, with rotations in rad. Joint 1 returned one reaction
row: F1=-608.7816373843272 kgf, F2=48.610675185774895 kgf,
F3=-168.24479194172017 kgf, with moments in kgf*m.
All six components, element/case/step provenance and units were validated by
the adapter. Output HL_11 was captured and restored after querying HT_01.
No analysis, save, unlock or unit change was performed by this validation.
**REAL RESULT READS PASS.** Full snapshots are in
`docs/examples/sap2000_joint_results_analyzed_validation.json`; the earlier
blocked record is preserved as historical evidence.
