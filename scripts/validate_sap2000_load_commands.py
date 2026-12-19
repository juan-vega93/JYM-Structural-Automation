"""B1.7/B1.8 smoke: tiny global test load and pattern-based static linear case.

Only the previously authorized open pm_corregido.sdb copy is permitted.
Never unlock, save, analyze, delete or overwrite. Keep the test data as evidence.
"""

import json
from pathlib import Path

from validate_sap2000_load_pattern import fingerprint

from jym_structural.adapters.sap2000 import ComSap2000Gateway, StaticLinearPatternLoad


def main():
    evidence = Path("docs/examples/sap2000_joint_case_validation.json")
    if evidence.exists():
        raise RuntimeError("Evidence exists; no automatic retry")
    gateway = ComSap2000Gateway()
    info = gateway.connect_to_running_instance()
    expected = Path("C:/Users/Usuario/Downloads/pm_corregido.sdb").resolve(strict=True)
    if Path(info.model_path).resolve(strict=True) != expected or info.version != "26.2.0":
        raise RuntimeError("Unauthorized model/version")
    if info.units != "kgf_m_C":
        raise RuntimeError("Unexpected units; no unit conversion")
    model = gateway._model()
    if model.GetModelIsLocked():
        raise RuntimeError("Model locked; no automatic unlock")
    pattern, case, joint = "JYM_B17_LOAD_01", "JYM_B18_CASE_01", "24"
    before = gateway.list_load_patterns()
    cases_before = gateway.list_load_cases()
    previous_loads = gateway.get_joint_force_loads(joint)
    if pattern in {p.name for p in before} or case in cases_before:
        raise RuntimeError("Validation name collision; no overwrite")
    record = {
        "model": info.model_dump(),
        "file_before": fingerprint(expected),
        "locked_before": model.GetModelIsLocked(),
        "original_cases": cases_before,
        "original_patterns": [p.name for p in before],
        "joint": joint,
        "original_joint_loads": [x.model_dump() for x in previous_loads],
    }
    # Persist intention before mutating so any interruption requires inspection.
    evidence.write_text(json.dumps(record, indent=2), encoding="utf-8")
    try:
        from comtypes.gen import SAP2000v1

        created = gateway.create_load_pattern(
            pattern, pattern_type=SAP2000v1.eLoadPatternType_Other
        )
        assigned = gateway.assign_joint_force_load(
            joint, pattern, values=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0), expected_units=info.units
        )
        configured = gateway.create_static_linear_case(
            case, loads=(StaticLinearPatternLoad(pattern=pattern, scale_factor=1.0),)
        )
        record.update(
            status="REAL SMOKE PASS",
            pattern=created.model_dump(),
            assignment=assigned.model_dump(),
            case=configured.model_dump(),
        )
    except Exception as exc:
        record.update(status="REAL SMOKE BLOCKED", error=str(exc))
        raise
    finally:
        record.update(
            file_after=fingerprint(expected),
            locked_after=model.GetModelIsLocked(),
            patterns_after=[p.name for p in gateway.list_load_patterns()],
            cases_after=gateway.list_load_cases(),
        )
        evidence.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
