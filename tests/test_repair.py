import hashlib
import json
import unittest

from nzeval import core, repair


class RepairLoop(unittest.TestCase):
    def test_repair_file_matches_the_data(self):
        self.assertEqual((repair.ROOT / "REPAIR.md").read_text(encoding="utf-8"), repair.render())

    def test_every_loop_is_complete(self):
        """Each loop stopped because it was finished or because it used three rounds, never for another reason."""
        data = repair.sequences()
        self.assertEqual(len(data), 120)
        for (_, feedback, _), steps in data.items():
            for step in steps[:-1]:
                self.assertFalse(repair.finished(feedback, step["issues"]))
            self.assertTrue(repair.finished(feedback, steps[-1]["issues"]) or len(steps) - 1 == repair.MAX_ROUNDS)

    def test_prompts_can_be_rebuilt(self):
        for (_, feedback, patient), steps in repair.sequences().items():
            for before, after in zip(steps, steps[1:]):
                text = repair.prompt(patient, before["output"], before["issues"], feedback)
                self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), after["prompt_sha256"], after["id"])

    def test_starting_messages_match_the_first_experiment(self):
        start = json.loads((repair.ROOT / "data/repair/round0-issues.json").read_text(encoding="utf-8"))
        saved = json.loads((repair.ROOT / "data/validator/run2.json").read_text(encoding="utf-8"))
        for key, issues in start.items():
            model, patient = key.split("|")
            old = [(i["severity"], i["text"]) for found in saved[f"run2|{model}|A|0|{patient}"].values() for i in found]
            self.assertEqual(sorted(old), sorted((i["severity"], i["text"]) for i in issues), key)

    def test_presence_check_is_lenient_about_place_but_sees_a_deletion(self):
        person = repair.PEOPLE["m13"]
        patient = {"resourceType": "Patient", "identifier": [{"value": person["nhi"]}], "extension": [
            {"url": "http://example.org/my-ethnicity", "valueString": e.split("|")[1]} for e in person["ethnicity"]] + [
            {"url": "http://example.org/sex", "valueCode": "male"}, {"url": "http://example.org/x", "valueString": "G00026-A"},
            {"url": "http://example.org/domicile", "valueString": "?"}], "address": [{"district": person["suburb"]}]}
        found = repair.present(person, {"entry": [{"resource": patient}]})
        self.assertTrue(all(found.values()), found)
        patient["extension"].pop(0)
        self.assertFalse(repair.present(person, {"entry": [{"resource": patient}]})["ethnicity_1"])

    def test_readme_quotes_the_repair_numbers(self):
        text = (repair.ROOT / "README.md").read_text(encoding="utf-8")
        for row in repair.summarise():
            line = next(l for l in text.splitlines() if l.startswith(f"| {row['model']} | {row['feedback']} |")).replace("**", "")
            self.assertEqual(line, f"| {row['model']} | {row['feedback']} | {row['clean'][0]} → {row['clean'][1]} | "
                                   f"{row['passes'][0]} → {row['passes'][1]} | {row['present'][0]} → {row['present'][1]} |")


if __name__ == "__main__":
    unittest.main()
