# Roadmap

## Track A — Structural Core (parallel)

### A0.1 — Domain skeleton
- ModelInfo
- Member
- Section
- FrameForces
- AnalysisResult
- stable JSON serialization

### A0.2 — Result processing and traceable envelopes
- explicit ResultUnits context without unit conversion
- signed component extrema, min/max envelopes and absolute extrema
- preserve full object/element station, case label and step provenance
- deterministic ties, strict missing-value validation and pure Core functions

### A0.3 — Basic demand checks
- traceable demand/capacity ratio using caller-supplied positive capacity
- abs(demand)/capacity; passes when ratio <= 1
- no design standards, resistance factors, section capacity or interactions

See `docs/STRUCTURAL_CORE_RESULTS.md` for the public API and policies.
Deflection, serviceability and code-based design remain outside this block.

### A0.4 — Neutral Materials & Section Properties
- immutable material, section, unit and provenance value objects
- explicit supplied Fy/Fu/E/G, optional conventional Poisson ratio
- finite section properties and optional dimensions, without capacity calculations
- dimensional section units derived from one length label; no conversion
- catalog x/y axes remain unmapped to member local axes

See `docs/STRUCTURAL_CORE_PROPERTIES.md`. No catalogs, adapters or design standards
are added by this block.

### A0.5 — Neutral Capacity Abstractions
- frozen supplied CapacityValue with explicit component, positive magnitude and unit
- free-form limit state, optional PropertySource and member/section/material references
- DemandCheck accepts CapacityValue instead of an unlabelled scalar
- exact component/unit/member compatibility; computed finite ratio and pass flag
- no resistance formulas, unit conversions or reference resolution

See `docs/STRUCTURAL_CORE_CAPACITY.md` for the API and migration example.

### A0.6 — Steel Flexural Yield Capacity
- first calculated capacity, in the separate design.steel layer
- explicit factor * Fy * Zx/Zy returning the existing Core CapacityValue
- caller declares component m2/m3 and section axis x/y independently
- exact MPa/mm inputs produce N*mm; unsupported pairs fail without conversion
- no complete design-standard module, compactness, LTB or buckling checks

See `docs/STEEL_FLEXURAL_YIELD_CAPACITY.md` for the API, limitations and neutral
DemandCheck integration.

### A0.7 — Steel Axial Yield Capacity
- second calculated capacity, in design.steel, returning Core CapacityValue
- explicit factor * Fy * supplied area; fixed component p and N output
- exact MPa/mm inputs only, without scale changes or unit conversion
- positive yield magnitude for either demand sign, not complete axial design
- no compression buckling, fracture, net-area or design-standard checks

See `docs/STEEL_AXIAL_YIELD_CAPACITY.md` for validation, provenance and integration
with the existing DemandCheck.

### A0.8 — Steel Euler Elastic Buckling Capacity
- ideal elastic Euler capacity in design.steel, returning Core CapacityValue
- explicit axis x/y, physical length, effective-length K and capacity factor
- slenderness K*L/r, Fe = pi^2*E/slenderness^2, Pcr = Fe*A
- exact MPa/mm inputs; L uses section length units; output N without conversion
- independent of axial yielding, with no Fy cap or automatic governing selection
- no complete AISC/E.090 compression design or inelastic compression curve

See `docs/STEEL_EULER_BUCKLING_CAPACITY.md` for assumptions and validation.

### A0.9 — Governing Capacity Selection
- neutral governing selection among already-calculated compatible capacities
- minimum positive magnitude; original CapacityValue returned with provenance intact
- exact component/unit/member/section/material compatibility, including absent references
- deterministic limit-state/source tie breaking; single-pass iterable validation
- caller controls candidates and applicability; no calculators or design-standard semantics

See `docs/GOVERNING_CAPACITY_SELECTION.md` for compatibility, duplicates and ties.

### A0.10 — Design Standard Metadata & Applicability Context
- neutral metadata and caller-supplied applicability decisions for future standard-specific design workflows
- frozen strict DesignStandard, ApplicabilityDecision and ordered tuple DesignContext
- exact strings and one decision per exact limit-state label; absence means unknown
- exact query helper without inference, filtering or governing selection
- no normative equations, standard-specific Core dependencies or unit conversion

See `docs/DESIGN_STANDARD_CONTEXT.md` for fields, provenance and validation.

## Track B — SAP2000 Adapter (parallel)

### B1.1 — Read-only connection spike
- attach to a running SAP2000 instance
- report version/model name/path/units
- no writes

### B1.2 — Read model
- list frame objects
- frame section assignment
- endpoints and length

### B1.3 — Structural Core Geometry
- neutral Point3D, Node and StructuralModel
- unique identifiers and validated node/section references
- read-only geometry from frame endpoints, in explicit present length units

### B1.4 — SAP2000 Analysis Command
- run analysis as an explicit Command
- validate CSI return codes
- require an established connection; no retries or silent reconnection
- queries never trigger analysis; no results reading

### B1.5 — SAP2000 Frame Results Reader
- explicit query for one frame's P/V2/V3/T/M2/M3
- current output selection only; never analyze or select cases implicitly
- preserve object/element stations, case/combo, step and present units
- strict arrays validation and deterministic neutral output

### B1.6 — SAP2000 Load Pattern Commands
- explicit creation and verified read-back of SAP2000 load patterns
- dedicated Sap2000LoadPatternCommands capability, separate from ModelReader
- exact list/get queries, strict inputs, collision rejection and one Add per intent
- inventory preservation and type/self-weight read-back; no retry or rollback
- no automatic unlock, save, unit change, load assignments or analysis

See `docs/SAP2000_LOAD_PATTERN_COMMANDS.md` for API and real smoke evidence.

### B1.7 — Joint force load commands
- exact joint/pattern lookup, Global six-component force/moment assignment
- explicit expected present units, no conversion or overwrite/accumulation
- validated read-back with original assignments preserved

### B1.8 — Static linear case commands
- create-only cases containing existing load patterns and explicit finite scale factors
- case-type checks, strict arrays, inventory preservation and read-back
- no analysis, automatic unlock, save, selection or retries

See `docs/SAP2000_JOINT_LOADS_AND_CASES.md` for API and real validation.

### B1.9 — Output selection and joint result queries
- explicit case/combo selection with read-back and caller-controlled restoration
- joint U1/U2/U3/R1/R2/R3 displacement and F1/F2/F3/M1/M2/M3 reaction snapshots
- present units, joint/element/case/step provenance, no conversion or analysis
- offline validated; real selection/restoration and joint result queries PASS after user-run analysis

See `docs/SAP2000_JOINT_RESULTS.md` for limitations and real evidence.

### Query workflow and initial MCP transport
- reusable case/object results collection with output restoration in finally
- minimal single-thread stdio MCP: explicit attach, inventory, existing result queries
- no write/analysis tools; real protocol-to-OAPI smoke PASS

See `docs/SAP2000_MCP.md` for startup, client configuration and validation.

The initial SAP2000 milestone is validated for existing models. See
`docs/SAP2000_MILESTONE_STATUS.md` for acceptance, retained test objects and
explicitly deferred capabilities before starting another solver adapter.

### Future results
- further result capabilities and integrated workflows, separately scoped

## Track C — Existing Tekla MCP (parallel)

Continue current capability expansion independently:
- read quantities
- create members
- components/connections
- reports/drawings

Constraint: avoid coupling Tekla code directly to SAP2000. Integration happens through
Structural Core contracts once stabilized.

## Next milestone

A reproducible vertical slice:

SAP2000 open model -> connect -> list frames/sections -> run analysis -> read
P/V2/V3/T/M2/M3 + displacement -> normalized JSON -> tests/validation record.
