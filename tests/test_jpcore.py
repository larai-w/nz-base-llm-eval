import copy
import json
import unittest

from jpcore import report, score

PERSON = score.make_people()[0]


def correct(p: dict) -> dict:
    names = [{"extension": [{"url": score.REPRESENTATION, "valueCode": code}], "family": p["family"][n], "given": [p["given"][n]]}
             for n, code in ((0, "IDE"), (1, "SYL"))]
    return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in (
        {"resourceType": "Patient", "id": p["id"], "name": names, "gender": p["gender"], "birthDate": score.iso(p["birth"]),
         "identifier": [{"system": score.PATIENT_ID_SYSTEM + score.INSTITUTION, "value": p["patient_number"]}],
         "address": [{"postalCode": p["postal_code"], "state": "見本県", "city": "架空市", "line": [p["street"]]}]},
        {"resourceType": "Coverage", "status": "active", "beneficiary": {"reference": "Patient/" + p["id"]},
         "payor": [{"identifier": {"system": score.INSURER_SYSTEMS[0], "value": p["insurer"]}}],
         "extension": [{"url": score.EXT + u, "valueString": p[k]} for k, u in score.COVERAGE_EXTENSIONS.items() if p[k]]},
        {"resourceType": "Observation", "status": "final", "effectiveDateTime": score.iso(p["measured"]),
         "code": {"coding": [{"system": score.WEIGHT_SYSTEMS[0], "code": "31000296"}]},
         "valueQuantity": {"value": p["weight_kg"], "unit": "kg"}})]}


class Scorer(unittest.TestCase):
    def setUp(self):
        self.bundle = correct(PERSON)
        self.patient, self.coverage, self.observation = (score.first(self.bundle, t) for t in score.PROFILES)

    def expect(self, *failed):
        self.assertEqual([k for k, v in score.score(PERSON, self.bundle).items() if not v], list(failed))

    def test_correct_records_pass(self):
        for person in score.make_people():
            self.assertTrue(all(score.score(person, correct(person)).values()), person["id"])

    def test_missing_leading_one_in_the_institution_code(self):
        self.patient["identifier"][0]["system"] = score.PATIENT_ID_SYSTEM[:-1] + score.INSTITUTION
        self.expect("patient_id")

    def test_kana_name_without_its_representation(self):
        self.patient["name"][1].pop("extension")
        self.expect("name_kana")

    def test_era_year_converted_wrongly(self):
        self.patient["birthDate"] = "1937-01-04"
        self.expect("birth_date")

    def test_insurance_number_dropped(self):
        self.coverage["extension"].pop(1)
        self.expect("insured_number")

    def test_extension_url_without_the_extension_path(self):
        self.coverage["extension"][0]["url"] = score.BASE + "StructureDefinition/JP_Coverage_InsuredPersonSymbol"
        self.expect("insured_symbol")

    def test_equivalent_systems_from_the_guide_are_accepted(self):
        """Regression: the first version accepted only the URL form of the insurer number."""
        self.coverage["payor"][0]["identifier"]["system"] = score.INSURER_SYSTEMS[1]
        self.observation["code"]["coding"][0]["system"] = score.WEIGHT_SYSTEMS[2]
        self.expect()

    def test_full_width_digits_are_not_an_error(self):
        self.coverage["extension"][1]["valueString"] = "１００"
        self.expect()

    def test_wrong_measurement_year(self):
        self.observation["effectiveDateTime"] = "2027-09-01"
        self.expect("weight")


class SavedResults(unittest.TestCase):
    def test_results_file_matches_the_data(self):
        self.assertEqual((report.ROOT / "RESULTS.md").read_text(encoding="utf-8"), report.render())

    def test_prompts_only_differ_by_the_extract(self):
        prompts = json.loads((report.ROOT / "data" / "prompts.json").read_text(encoding="utf-8"))
        self.assertEqual(len(prompts), 40)
        for person in score.make_people():
            plain, guided = prompts[f"A|{person['id']}"], prompts[f"B|{person['id']}"]
            head, extract, tail = guided.partition("Reference extract from JP Core 1.2.0:")
            self.assertTrue(extract and plain.startswith(head) and plain.endswith(tail[tail.index("Record (synthetic):"):]))
            self.assertNotIn(score.iso(person["birth"]), guided)

    def test_readme_quotes_the_current_numbers(self):
        text = (report.ROOT / "README.md").read_text(encoding="utf-8")
        cells = {(c["model"], c["condition"]): c for c in report.summarise(report.evaluate())}
        for model in report.MODELS:
            plain, guided = (cells[(model, label)]["passes"] for _, label in report.CONDITIONS)
            self.assertIn(f"| {model} | {plain} / 20 | {guided} / 20 |", text.replace("**", ""))
        mini = cells[("gpt-5.4-mini", "with a short extract")]
        self.assertIn(f"{mini['clean']} of its 20 answers had no validator errors, and {mini['clean_but_wrong']} of those", text)
        self.assertEqual(mini["wrong_birth_date"], 3)
        large = [c for (m, _), c in cells.items() if m != "gpt-5.4-mini"]
        self.assertEqual(sum(c["wrong_birth_date"] for c in large), 0)


if __name__ == "__main__":
    unittest.main()
