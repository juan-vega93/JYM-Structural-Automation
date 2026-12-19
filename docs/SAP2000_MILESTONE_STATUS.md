# SAP2000 initial milestone: validated scope

This milestone supports work on existing SAP2000 models. It does not claim full
coverage of the SAP2000 API or a complete structural-design application.

## Accepted capabilities

- Attach to an existing instance; metadata and units, no application launch.
- Read sections, frame members and neutral endpoint geometry.
- Explicit load-pattern creation, global joint-force assignment and pattern-based
  static linear case creation, each with collision rejection and API read-back.
- Explicit analysis command (not automatically invoked by result queries).
- Frame force, joint displacement and joint reaction readers with provenance.
- Explicit case/combo output selection and read-back.
- Query workflow with output restoration on success/failure.
- Registered minimal stdio MCP exposing connect, inventory and existing results.

All mutations remain explicit Python adapter commands. The initial MCP exposes no
load writes, save, unlock, geometry changes or analysis tool. Units are never
changed or converted automatically. The caller controls applicability and workflow.

## Final real acceptance from the registered MCP

The client-loaded MCP connected to SAP2000 26.2.0 and the authorized open
`C:\Users\Usuario\Downloads\pm_corregido.sdb`, in kgf_m_C. Inventory contained
449 members, 19 sections, 39 load patterns and 38 cases. For HT_01 it returned:

- frame 4: three force rows at object stations 0, 2.93, 5.86 m;
- joint 24: U1 = 0.01756036386993035 m, plus all other displacement/rotation values;
- support joint 1: F1 = -608.7816373843272 kgf, plus all other reaction values.

The workflow reported restored output selection. No analysis, save, unlock or
structural writes were performed during final acceptance. Earlier complete
snapshots are retained in `docs/examples/sap2000_mcp_validation.json` and
`docs/examples/sap2000_joint_results_analyzed_validation.json`.

Offline acceptance: **881 tests pass**, Ruff checks src/tests/scripts, and
git diff --check passes. A pre-existing pytest cache permission warning remains.
CI now includes scripts in lint checks. Fake tests require no proprietary software;
real COM validation is recorded separately and cannot run on hosted Linux CI.

## Retained validation objects

The authorized working copy contains these intentionally retained test objects:

- JYM_B16_TEST_01: load pattern, Other, zero self weight, no automatic case.
- JYM_B17_LOAD_01: load pattern with a 1 kgf Global X force on joint 24.
- JYM_B18_CASE_01: static linear case using JYM_B17_LOAD_01 at scale 1.

They are not production loads. They were not deleted automatically. Before using
the working copy for engineering delivery, the model owner must account for these
objects and their participation in any subsequent analysis/combinations. The
source repository contains no .sdb model. On-disk fingerprints and in-memory
changes are distinguished in the individual smoke records.

## Deliberately deferred

Geometry/material/section creation, section/support/release assignment, distributed
frame/area loads, combination creation, shell/stress results, unit conversion,
mutating MCP tools and full write-to-analysis orchestration are separate future
work. Nothing here constitutes complete AISC/E.090 code design. These capabilities
are not prerequisites for prototyping a second solver adapter against neutral Core.

## Next solver

Start the next adapter on a separate branch after review of this milestone.
Begin with connection/model identification and a minimal neutral geometry/result
mapping, then test equivalent units, IDs, axes and result provenance. Do not reuse
CSI numeric enums or COM return shapes as cross-solver Core contracts. Choose
Robot for an existing desktop-model workflow, or investigate OpenSees for a
script-defined solver workflow; the API/environment must be verified separately.
