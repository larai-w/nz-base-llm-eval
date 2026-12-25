"""Each test breaks one thing in a correct record and checks that exactly that fact fails.

A scorer that passes everything is worse than no scorer, so the mutations matter
more than the happy path.
"""
import copy
import json
import re
import unittest

from nzeval import core


def build(person):
    """A correct record, written by hand from the NZ Base 3.1.0 definitions."""
    def coded(url, system, code):
        return {"url": core.SD + url, "valueCodeableConcept": {"coding": [{"system": system, "code": code}]}}

    def status(url, system, code):
        return {"url": core.SD + url, "extension": [
            {"url": "status", "valueCodeableConcept": {"coding": [{"system": core.NS + system, "code": code}]}}]}

    extensions = [coded("nz-ethnicity", core.NS + "ethnic-group-level-4-code", e.split("|")[0]) for e in person["ethnicity"]]
    if person["sex_at_birth"]:
        extensions.append(coded("sex-at-birth", core.GENDER, person["sex_at_birth"]))
    if person["dhb"]:
        extensions.append(coded("dhb", core.NS + "dhb-code", person["dhb"].split("|")[0]))
    if person["domicile"]:
        extensions.append(coded("domicile-code", core.NS + "domicile-code", person["domicile"].split("|")[0]))
    if person["citizen"]:
        extensions.append(status("nz-citizenship", "nz-citizenship-status-code", person["citizen"]))
    if person["resident"]:
        extensions.append(status("nz-residency", "nz-residency-code", person["resident"]))
    address = {"line": [person["line"]], "city": person["city"]}
    if person["suburb"]:
        address["extension"] = [{"url": core.SD + "suburb", "valueString": person["suburb"]}]
    patient = {"resourceType": "Patient", "extension": extensions,
               "identifier": [{"system": core.NS + "nhi-id", "value": person["nhi"]}],
               "name": [{"family": person["family"], "given": [person["given"]]}],
               "gender": person["gender"], "birthDate": person["birth_date"], "address": [address]}
    observation = {"resourceType": "Observation", "effectiveDateTime": person["weight_date"],
                   "valueQuantity": {"value": person["weight_kg"], "code": "kg"}}
    return patient, observation


PEOPLE = core.make_patients()
FULL = next(p for p in PEOPLE if p["resident"] and p["dhb"] and p["domicile"] and p["suburb"] and p["sex_at_birth"])


def failed(person, patient, observation):
    return {k for k, v in core.score(person, patient, observation).items() if not v}


class HappyPath(unittest.TestCase):
    def test_every_patient_has_a_record_that_scores_full_marks(self):
        for person in PEOPLE:
            with self.subTest(person["id"]):
                self.assertEqual(failed(person, *build(person)), set())

    def test_empty_output_fails_every_fact(self):
        self.assertTrue(all(v is False for v in core.score(FULL, None, None).values()))


class Mutations(unittest.TestCase):
    def setUp(self):
        self.patient, self.observation = copy.deepcopy(build(FULL))

    def ext(self, name):
        return next(e for e in self.patient["extension"] if e["url"] == core.SD + name)

    def expect(self, *facts):
        self.assertEqual(failed(FULL, self.patient, self.observation), set(facts))

    def test_day_and_month_swapped(self):
        year, month, day = FULL["birth_date"].split("-")
        self.assertNotEqual(month, day)
        self.patient["birthDate"] = f"{year}-{day}-{month}"
        self.expect("birth_date")

    def test_plausible_but_undefined_residency_code_system(self):
        coding = self.ext("nz-residency")["extension"][0]["valueCodeableConcept"]["coding"][0]
        coding["system"] = core.NS + "nz-residency-status-code"
        self.expect("resident")

    def test_status_not_nested(self):
        extension = self.ext("nz-residency")
        extension["valueCodeableConcept"] = extension.pop("extension")[0]["valueCodeableConcept"]
        self.expect("resident")

    def test_sex_at_birth_as_plain_code(self):
        extension = self.ext("sex-at-birth")
        extension.pop("valueCodeableConcept")
        extension["valueCode"] = FULL["sex_at_birth"]
        self.expect("sex_at_birth")

    def test_wrong_identifier_system(self):
        self.patient["identifier"][0]["system"] = "https://standards.digital.health.nz/id/nhi"
        self.expect("nhi")

    def test_name_left_as_one_string(self):
        self.patient["name"] = [{"text": f"{FULL['given']} {FULL['family']}"}]
        self.expect("name")

    def test_suburb_written_as_the_city(self):
        self.patient["address"][0]["city"] = FULL["suburb"]
        self.patient["address"][0].pop("extension")
        self.expect("address", "suburb")

    def test_dhb_in_the_address_is_not_allowed(self):
        extension = self.ext("dhb")
        self.patient["extension"].remove(extension)
        self.patient["address"][0]["extension"].append(extension)
        self.expect("dhb")

    def test_domicile_code_in_the_address_is_allowed(self):
        """Regression: NzAddress permits this extension; the first scorer marked it wrong."""
        extension = self.ext("domicile-code")
        self.patient["extension"].remove(extension)
        self.patient["address"][0]["extension"].append(extension)
        self.expect()

    def test_null_coding_is_a_failed_fact_not_a_crash(self):
        self.ext("dhb")["valueCodeableConcept"]["coding"] = [None]
        self.expect("dhb")

    def test_weight_without_the_ucum_code(self):
        self.observation["valueQuantity"].pop("code")
        self.expect("weight")

    def test_extra_ethnicity_does_not_hide_a_missing_one(self):
        self.ext("nz-ethnicity")["valueCodeableConcept"]["coding"][0]["code"] = "99999"
        self.assertIn("ethnicity_1", failed(FULL, self.patient, self.observation))


class Inputs(unittest.TestCase):
    def test_nhi_numbers_use_the_test_prefix(self):
        self.assertTrue(all(re.fullmatch(r"ZZZ\d{4}", p["nhi"]) for p in PEOPLE))

    def test_parser_accepts_a_code_fence_and_rejects_broken_json(self):
        self.assertEqual(core.parse_bundle("```json\n{\"a\": 1}\n```"), {"a": 1})
        self.assertIsNone(core.parse_bundle('{"a": 1'))
        self.assertIsNone(core.parse_bundle(json.dumps([1])))


if __name__ == "__main__":
    unittest.main()
