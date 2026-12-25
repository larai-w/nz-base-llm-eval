"""Second experiment: show a model what the validator said, and let it correct its answer.

    python3 -m nzeval.repair      # rewrites REPAIR.md from data/, offline

Starting point: the 60 run 2 answers written without the extract. Two kinds of
feedback: only errors, or errors and warnings. At most three rounds.
"""
from __future__ import annotations

import collections
import json

from . import core
from .report import CONDITIONS, MODELS, ROOT, load_run, urls

FEEDBACK = ("errors", "errors+warnings")
MAX_ROUNDS = 3
KNOWN = set(json.loads((ROOT / "data" / "nzbase-3.1.0-canonicals.json").read_text(encoding="utf-8")))
PEOPLE = {p["id"]: p for p in core.make_patients()}
PROMPTS = json.loads((ROOT / "data" / "prompts-run2.json").read_text(encoding="utf-8"))


def errors(issues: list[dict]) -> list[dict]:
    return [i for i in issues if i["severity"] in ("error", "fatal")]


def finished(feedback: str, issues: list[dict]) -> bool:
    """Stop at zero errors. With warnings shown, unknown code systems or extensions must be gone too."""
    unknown = any(i["severity"] == "warning" and ("CodeSystem" in i["text"] or "xtension" in i["text"])
                  and "without terminology services" not in i["text"] for i in issues)
    return not errors(issues) and (feedback == "errors" or not unknown)


def prompt(patient: str, previous: str, issues: list[dict], feedback: str) -> str:
    shown = errors(issues) if feedback == "errors" else issues
    lines = "\n".join(f"- {i['severity']} | {i['resource']} | {i['where'] or '-'} | {i['text']}" for i in shown)
    return (PROMPTS[f"A|{patient}"] + "\n\nYou already answered this once. Your previous answer:\n" + previous
            + "\n\nThe HL7 FHIR validator (NZ Base 3.1.0 package loaded, no terminology server) "
              "returned these messages for it:\n" + lines
            + "\n\nCorrect the Bundle. Every fact in the record must still be represented, and nothing that is not "
              "in the record may be added. Return only the complete corrected JSON object.")


def _walk(node):
    yield node
    for child in node.values() if isinstance(node, dict) else node if isinstance(node, list) else ():
        yield from _walk(child)


def present(person: dict, bundle: dict | None) -> dict[str, bool]:
    """Lenient: is the New Zealand fact still *anywhere* in the answer, in any place or code system?"""
    nodes = list(_walk(bundle or {}))
    text = " ¦ ".join(str(n) for n in nodes if not isinstance(n, (dict, list))).lower()
    keys = [n["url"].lower() for n in nodes if isinstance(n, dict) and isinstance(n.get("url"), str)]
    result = {"nhi": person["nhi"].lower() in text}
    if person["sex_at_birth"]:
        result["sex_at_birth"] = any("sex" in k or ("birth" in k and "gender" in k) for k in keys)
    for n, item in enumerate(person["ethnicity"], 1):
        code, label = item.split("|")
        result[f"ethnicity_{n}"] = code in text or label.lower() in text
    for key, word in (("citizen", "citizen"), ("resident", "residen")):
        if person[key]:
            result[key] = any(word in k for k in keys)
    if person["dhb"]:
        result["dhb"] = person["dhb"].split("|")[0].lower() in text or "northland" in text
    if person["domicile"]:
        result["domicile"] = "0125" in [n for n in nodes if isinstance(n, str)] or "domicile" in text
    if person["suburb"]:
        result["suburb"] = person["suburb"].lower() in text
    return result


def sequences() -> dict[tuple, list[dict]]:
    """(model, feedback, patient) -> the starting answer followed by each corrected answer."""
    start_issues = json.loads((ROOT / "data" / "repair" / "round0-issues.json").read_text(encoding="utf-8"))
    out: dict[tuple, list[dict]] = collections.defaultdict(list)
    for r in load_run("run2"):
        if r["condition"] == "A":
            for feedback in FEEDBACK:
                out[(r["model"], feedback, r["patient"])].append(
                    {"output": r["output"], "issues": start_issues[f"{r['model']}|{r['patient']}"], "list_price_usd": 0})
    path = ROOT / "data" / "repair" / "rounds.jsonl"
    for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
        steps = out[(r["model"], r["feedback"], r["patient"])]
        assert r["round"] == len(steps), r["id"]
        steps.append(r)
    for (_, _, patient), steps in out.items():
        for s in steps:
            bundle = core.parse_bundle(s["output"])
            person = PEOPLE[patient]
            s["facts"] = core.score(person, core.first(bundle or {}, "Patient"), core.first(bundle or {}, "Observation"))
            s["present"] = present(person, bundle)
            s["passes"], s["clean"] = all(s["facts"].values()), not errors(s["issues"])
            s["invented"] = bool(urls(bundle) - KNOWN) if bundle else False
    return out


def summarise() -> list[dict]:
    data, table = sequences(), []
    for model in MODELS:
        for feedback in FEEDBACK:
            runs = [steps for (m, f, _), steps in data.items() if (m, f) == (model, feedback)]
            first, last = [s[0] for s in runs], [s[-1] for s in runs]
            lost = [[k for k, v in a["present"].items() if v and not b["present"][k]] for a, b in zip(first, last)]
            table.append({
                "model": model, "feedback": feedback, "n": len(runs), "rounds": max(map(len, runs)) - 1,
                "passes": (sum(s["passes"] for s in first), sum(s["passes"] for s in last)),
                "clean": (sum(s["clean"] for s in first), sum(s["clean"] for s in last)),
                "clean_but_wrong": sum(s["clean"] and not s["passes"] for s in last),
                "invented": (sum(s["invented"] for s in first), sum(s["invented"] for s in last)),
                "facts": sum(len(s["present"]) for s in first),
                "present": (sum(sum(s["present"].values()) for s in first), sum(sum(s["present"].values()) for s in last)),
                "clean_after_losing_facts": sum(bool(gone) and s["clean"] for gone, s in zip(lost, last)),
                "cost": sum(s["list_price_usd"] for steps in runs for s in steps) / len(runs),
            })
    return table


def render() -> str:
    out = ["# Repair loop", "", "Generated by `python3 -m nzeval.repair`. Do not edit by hand.", "",
           f"Starting point: the run 2 answers written with the {dict(CONDITIONS)['A']}, 20 patients per row. "
           "Each arrow is first answer → last answer.", "",
           "| Model | Shown to the model | Passes every fact check | No validator errors | "
           "No errors, but a fact check fails | NZ facts still anywhere in the answer | "
           "Clean answers that lost a fact on the way | Records with an invented NZ URL | Rounds used | List price per record |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for t in summarise():
        out.append(f"| {t['model']} | {t['feedback']} | {t['passes'][0]} → {t['passes'][1]} | {t['clean'][0]} → {t['clean'][1]} | "
                   f"{t['clean_but_wrong']} | {t['present'][0]} → {t['present'][1]} of {t['facts']} | "
                   f"{t['clean_after_losing_facts']} of {t['clean'][1]} | {t['invented'][0]} → {t['invented'][1]} | "
                   f"{t['rounds']} | ${t['cost']:.4f} |")
    return "\n".join(out + [""])


if __name__ == "__main__":
    (ROOT / "REPAIR.md").write_text(render(), encoding="utf-8")
    print("REPAIR.md written")
