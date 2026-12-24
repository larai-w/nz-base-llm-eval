"""Turn a raw HL7 validator report into the small file the report code reads.

    python3 -m nzeval.validator run1 path/to/validator-output.json

Files must be named NNN-Patient.json / NNN-Observation.json, where NNN is the
line number of the record in data/outputs/<run>.jsonl. See METHODS.md.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

from .report import ROOT, load_run

KEEP = ("error", "fatal", "warning")


def compact(run: str, raw_path: str) -> dict:
    raw = json.loads(pathlib.Path(raw_path).read_text(encoding="utf-8"))
    outcomes = [e["resource"] for e in raw["entry"]] if raw["resourceType"] == "Bundle" else [raw]
    records = load_run(run)
    result: dict[str, dict] = {r["id"]: {} for r in records}
    for outcome in outcomes:
        name = next((e.get("valueString") or e.get("valueUri") for e in outcome.get("extension", [])
                     if "file" in e["url"]), "")
        match = re.search(r"(\d+)-(Patient|Observation)\.json$", name or "")
        if not match:
            raise SystemExit(f"unexpected file name in the validator output: {name!r}")
        result[records[int(match[1])]["id"]][match[2]] = [
            {"severity": i["severity"], "text": (i.get("details") or {}).get("text", "")}
            for i in outcome.get("issue", []) if i["severity"] in KEEP]
    return result


if __name__ == "__main__":
    run_name, source = sys.argv[1:3]
    target = ROOT / "data" / "validator" / f"{run_name}.json"
    target.write_text(json.dumps(compact(run_name, source), ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"{target.relative_to(ROOT)} written")
