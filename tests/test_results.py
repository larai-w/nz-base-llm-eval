import json
import unittest

from nzeval import core, report


class SavedResults(unittest.TestCase):
    def test_results_file_matches_the_data(self):
        self.assertEqual((report.ROOT / "RESULTS.md").read_text(encoding="utf-8"), report.render())

    def test_cells_are_complete(self):
        for run, size in (("run1", 40), ("run2", 20)):
            for row in report.summarise(report.evaluate(run)):
                self.assertEqual(row["n"], size, row)

    def test_every_parsed_record_was_validated(self):
        for run in report.RUNS:
            for row in report.evaluate(run):
                self.assertEqual(len(row["errors"]), 2 if row["parsed"] else 0, row["id"])

    def test_readme_quotes_the_current_numbers(self):
        text = (report.ROOT / "README.md").read_text(encoding="utf-8")
        t = report.totals()
        self.assertEqual(t["records"], 360)
        self.assertIn(f"{t['error_free']} records had no validator errors. In {t['error_free_but_wrong']} of them", text)
        self.assertIn(f"{t['all_right']} records passed every fact check, and {t['right_but_errors']} of those", text)
        rows = [r for run in report.RUNS for r in report.evaluate(run)]
        wrong = [r for r in rows if r["error_free"] and not r["all_right"]]
        prompt_gap = [r for r in wrong if {k for k, v in r["facts"].items() if not v} == {"address"}]
        self.assertEqual((len(prompt_gap), len(wrong) - len(prompt_gap)), (5, 15))
        category_only = [r for r in rows if r["all_right"] and not r["error_free"]
                         and all("ategory" in t for found in r["errors"].values() for t in found)]
        self.assertIn(f"{len(category_only)} of them only for a missing", text)
        cells = {(c["model"], c["condition"]): c for c in report.summarise(report.evaluate("run2"))}
        for model in report.MODELS:
            plain, guided = (cells[(model, label)]["all_right"] for _, label in report.CONDITIONS)
            line = next(l for l in text.splitlines() if l.startswith(f"| {model} |"))
            self.assertEqual(line.replace("**", ""), f"| {model} | {plain} / 20 | {guided} / 20 |")

    def test_invented_residency_code_system(self):
        """The README says 33 records, 26 stopped by something else, 7 without any error."""
        url = "https://standards.digital.health.nz/ns/nz-residency-status-code"
        rows = [r for run in report.RUNS for r in report.evaluate(run) if url in r["not_in_guide"]]
        clean = sum(r["error_free"] for r in rows)
        self.assertEqual((len(rows), len(rows) - clean, clean), (33, 26, 7))
        for run in report.RUNS:
            issues = json.loads((report.ROOT / "data" / "validator" / f"{run}.json").read_text(encoding="utf-8"))
            for row in rows:
                if row["id"].startswith(run):
                    about = [i for found in issues[row["id"]].values() for i in found if url in i["text"]]
                    self.assertTrue(about)
                    self.assertEqual({i["severity"] for i in about}, {"warning"})

    def test_facts_the_scorer_does_not_check_hold_in_the_passing_records(self):
        passing = 0
        for run in report.RUNS:
            for row, record in zip(report.evaluate(run), report.load_run(run)):
                if not row["all_right"]:
                    continue
                passing += 1
                bundle = core.parse_bundle(record["output"])
                patients = [e for e in bundle["entry"] if e["resource"]["resourceType"] == "Patient"]
                self.assertEqual(len(patients), 1)
                observation = core.first(bundle, "Observation")
                self.assertIn("29463-7", [c.get("code") for c in observation["code"]["coding"]])
                self.assertEqual(observation["valueQuantity"]["system"], "http://unitsofmeasure.org")
                own = {f"Patient/{patients[0]['resource'].get('id')}", patients[0].get("fullUrl")}
                self.assertIn(observation["subject"]["reference"], own)
        self.assertEqual(passing, 155)

    def test_prompts_only_differ_by_the_extract(self):
        prompts = json.loads((report.ROOT / "data" / "prompts-run2.json").read_text(encoding="utf-8"))
        for person in core.make_patients():
            plain, guided = prompts[f"A|{person['id']}"], prompts[f"B|{person['id']}"]
            head, extract, tail = guided.partition("Reference extract from NZ Base 3.1.0:")
            self.assertTrue(extract)
            self.assertTrue(plain.startswith(head))
            self.assertTrue(plain.endswith(tail[tail.index("Record (synthetic):"):]))


if __name__ == "__main__":
    unittest.main()
