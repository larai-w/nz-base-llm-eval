"""Rebuild every number in RESULTS.md from the saved model outputs. Offline."""
from __future__ import annotations

import collections
import json
import pathlib
import re

from . import core

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNS = ("run1", "run2")
MODELS = ("gpt-5.4-mini", "gpt-5.5", "gpt-6.2-astra")
CONDITIONS = (("A", "profile name only"), ("B", "with a short extract"))
NZ_URL = re.compile(r"https?://(?:standards\.digital\.health\.nz|(?:www\.)?hl7\.org\.nz|(?:www\.)?fhir\.org\.nz)/\S+")


def load_run(run: str) -> list[dict]:
    path = ROOT / "data" / "outputs" / f"{run}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def urls(node) -> set[str]:
    """Code systems and extension URLs that claim to be New Zealand canonicals."""
    found = set()
    if isinstance(node, dict):
        for key in ("system", "url"):
            value = node.get(key)
            if isinstance(value, str) and NZ_URL.fullmatch(value):
                found.add(value.split("|")[0])
        for value in node.values():
            found |= urls(value)
    elif isinstance(node, list):
        for value in node:
            found |= urls(value)
    return found


def evaluate(run: str) -> list[dict]:
    people = {p["id"]: p for p in core.make_patients()}
    issues = json.loads((ROOT / "data" / "validator" / f"{run}.json").read_text(encoding="utf-8"))
    known = set(json.loads((ROOT / "data" / "nzbase-3.1.0-canonicals.json").read_text(encoding="utf-8")))
    rows = []
    for record in load_run(run):
        bundle = core.parse_bundle(record["output"])
        row = {**{k: record[k] for k in ("id", "model", "condition", "patient")}, "parsed": bundle is not None,
               "cost": record["list_price_usd"], "facts": {}, "errors": {}, "not_in_guide": set(), "unknown_system_warnings": 0}
        if bundle is not None:
            row["facts"] = core.score(people[record["patient"]], core.first(bundle, "Patient"),
                                      core.first(bundle, "Observation"))
            row["not_in_guide"] = urls(bundle) - known
            for resource, found in issues[record["id"]].items():
                row["errors"][resource] = [i["text"] for i in found if i["severity"] in ("error", "fatal")]
                row["unknown_system_warnings"] += sum(
                    i["severity"] == "warning" and "CodeSystem" in i["text"] for i in found)
        row["all_right"] = bool(row["facts"]) and all(row["facts"].values())
        row["error_free"] = len(row["errors"]) == 2 and not any(row["errors"].values())
        row["patient_error_free"] = "Patient" in row["errors"] and not row["errors"]["Patient"]
        rows.append(row)
    return rows


def summarise(rows: list[dict]) -> list[dict]:
    table = []
    for model in MODELS:
        for condition, label in CONDITIONS:
            group = [r for r in rows if r["model"] == model and r["condition"] == condition]
            nz = [v for r in group for k, v in r["facts"].items() if core.is_nz_fact(k)]
            other = [v for r in group for k, v in r["facts"].items() if not core.is_nz_fact(k)]
            table.append({
                "model": model, "condition": label, "n": len(group),
                "parsed": sum(r["parsed"] for r in group),
                "nz": (sum(nz), len(nz)), "other": (sum(other), len(other)),
                "all_right": sum(r["all_right"] for r in group),
                "error_free": sum(r["error_free"] for r in group),
                "patient_error_free": sum(r["patient_error_free"] for r in group),
                "error_free_but_wrong": sum(r["error_free"] and not r["all_right"] for r in group),
                "right_but_errors": sum(r["all_right"] and not r["error_free"] for r in group),
                "not_in_guide": sum(bool(r["not_in_guide"]) for r in group),
                "cost": sum(r["cost"] for r in group) / len(group),
            })
    return table


def missed(rows: list[dict]) -> collections.Counter:
    return collections.Counter((r["model"], r["condition"], re.sub(r"_\d$", "", k))
                               for r in rows for k, v in r["facts"].items() if not v)


def totals() -> dict[str, int]:
    """Counts over both runs, used in the README and checked by the tests."""
    rows = [r for run in RUNS for r in evaluate(run)]
    return {"records": len(rows),
            "error_free": sum(r["error_free"] for r in rows),
            "error_free_but_wrong": sum(r["error_free"] and not r["all_right"] for r in rows),
            "all_right": sum(r["all_right"] for r in rows),
            "right_but_errors": sum(r["all_right"] and not r["error_free"] for r in rows)}


def top(counter: collections.Counter, size: int) -> list[tuple]:
    """Most frequent first, ties in alphabetical order, so the output never depends on set order."""
    return sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:size]


def render() -> str:
    out = ["# Results", "", "Generated by `python3 -m nzeval.report`. Do not edit by hand.", ""]
    notes = {"run1": "Run 1: 20 patients × 2 repeats per cell. The prompt had two gaps, fixed before run 2 (see METHODS.md).",
             "run2": "Run 2: 20 patients × 1 repeat per cell, corrected prompt."}
    for run in RUNS:
        rows = evaluate(run)
        out += [f"## {notes[run]}", "",
                "| Model | Prompt | Valid JSON | NZ facts right | Other facts right | Records that pass every fact check | "
                "Validator: no errors | …of those, a fact is wrong | Passes every fact check, but validator errors | "
                "Records with an NZ URL that is not in NZ Base 3.1.0 | List price per record |",
                "|---|---|---|---|---|---|---|---|---|---|---|"]
        for t in summarise(rows):
            out.append(f"| {t['model']} | {t['condition']} | {t['parsed']}/{t['n']} | {t['nz'][0]}/{t['nz'][1]} | "
                       f"{t['other'][0]}/{t['other'][1]} | {t['all_right']}/{t['n']} | {t['error_free']}/{t['n']} | "
                       f"{t['error_free_but_wrong']} | {t['right_but_errors']} | {t['not_in_guide']}/{t['n']} | ${t['cost']:.4f} |")
        out += ["", "Facts missed most often:", "", "| Model | Prompt | Fact | Times |", "|---|---|---|---|"]
        labels = dict(CONDITIONS)
        out += [f"| {m} | {labels[c]} | {k} | {n} |" for (m, c, k), n in top(missed(rows), 10)]
        unknown = collections.Counter(u for r in rows for u in r["not_in_guide"])
        out += ["", "New Zealand URLs in the output that NZ Base 3.1.0 does not contain:", "", "| URL | Records |", "|---|---|"]
        out += [f"| `{u}` | {n} |" for u, n in top(unknown, 8)] + [""]
    return "\n".join(out)


if __name__ == "__main__":
    (ROOT / "RESULTS.md").write_text(render(), encoding="utf-8")
    print("RESULTS.md written")
