"""Single mutating B1.6 smoke on an explicitly named authorized open model copy.

No unlock, save, deletion, retry, load assignment or analysis is performed.
Existing test names are collisions, never success or overwrite.
"""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from jym_structural.adapters.sap2000 import ComSap2000Gateway, Sap2000Error


def fingerprint(path):
    stat = path.stat()
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "sha256": digest,
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "mtime_utc": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-model-path", type=Path, required=True)
    parser.add_argument("--name", default="JYM_B16_TEST_01")
    parser.add_argument("--record", type=Path, required=True)
    args = parser.parse_args()
    if args.record.exists():
        raise RuntimeError("Record already exists; refusing to overwrite validation evidence")
    gateway = ComSap2000Gateway()
    info = gateway.connect_to_running_instance()
    expected = args.expected_model_path.resolve(strict=True)
    if Path(info.model_path).resolve(strict=True) != expected:
        raise RuntimeError(f"Unauthorized open model: {info.model_path}")
    if expected.name != "pm_corregido.sdb" or info.version != "26.2.0":
        raise RuntimeError("Smoke requires the authorized pm_corregido.sdb copy and SAP2000 26.2.0")
    # Connection above has already loaded the installed typelib. No direct Add/readback
    # calls here: all load-pattern queries and commands go through the formal adapter.
    from comtypes.gen import SAP2000v1

    before = gateway.list_load_patterns()
    if args.name in {pattern.name for pattern in before}:
        raise RuntimeError(f"Test name already exists: {args.name}; choose a new explicit name")
    model = gateway._model()  # Lock observation only; not a new public gateway capability.
    record = {
        "model": info.model_dump(),
        "test_name": args.name,
        "pattern_type": SAP2000v1.eLoadPatternType_Other,
        "self_weight_multiplier": 0.0,
        "add_analysis_case": False,
        "before": [p.model_dump() for p in before],
        "file_before": fingerprint(expected),
        "locked_before": model.GetModelIsLocked(),
    }
    try:
        if gateway._read_model_info(gateway._application) != info:
            raise Sap2000Error("Model metadata changed before creation; no Add was attempted")
        created = gateway.create_load_pattern(
            args.name,
            pattern_type=record["pattern_type"],
            self_weight_multiplier=0.0,
            add_analysis_case=False,
        )
        record["readback"] = created.model_dump()
        record["status"] = "REAL SMOKE PASS"
    except Sap2000Error as exc:
        record["status"] = "REAL SMOKE BLOCKED"
        record["error"] = str(exc)
    finally:
        record["locked_after"] = model.GetModelIsLocked()
        record["file_after"] = fingerprint(expected)
        after = gateway.list_load_patterns()
        record["after"] = [p.model_dump() for p in after]
        record["inventory_counts"] = {"before": len(before), "after": len(after)}
        record["original_names_preserved"] = {p.name for p in before} <= {p.name for p in after}
        if gateway._read_model_info(gateway._application) != info:
            raise RuntimeError("Model metadata changed during smoke")
        args.record.parent.mkdir(parents=True, exist_ok=True)
        args.record.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(json.dumps(record, indent=2))
    if record["status"] != "REAL SMOKE PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
