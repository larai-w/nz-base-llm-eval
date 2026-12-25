"""Synthetic patients, prompts, and a fact-level scorer for NZ Base 3.1.0 output.

The scorer answers one question the FHIR validator cannot: did each fact that
was in the source record arrive in the right place, with the right code system?
No network access and no third-party packages.
"""
from __future__ import annotations

import json
import re

SD = "http://hl7.org.nz/fhir/StructureDefinition/"
NS = "https://standards.digital.health.nz/ns/"
GENDER = "http://hl7.org/fhir/administrative-gender"
PROFILE = SD + "NzPatient"

FAMILY = ["Testcase", "Sample", "Mockdata", "Dummy", "Placeholder",
          "Fictional", "Exemplar", "Synthetic", "Pretend", "Imaginary"]
GIVEN = ["Aroha", "Wiremu", "Sina", "Siobhan", "Hana", "Thomas", "Mele", "Declan", "Ngaire", "Peter"]
ETHNICITY = ["21111|Māori", "12116|Irish", "31111|Samoan", "11111|New Zealand European"]
DHB = "G00026-A|Northland District Health Board"
DOMICILE = "0125|Waipu"


def make_patients() -> list[dict]:
    """Twenty fictional people from fixed rules. NHI numbers use the ZZZ test prefix."""
    out = []
    for i in range(20):
        gender = "female" if i % 2 == 0 else "male"
        ethnicity = [ETHNICITY[i % 4]]
        if i % 3 == 0:
            ethnicity.append(ETHNICITY[(i + 1 + i // 4 % 3) % 4])
        citizen = [None, "yes", "no", "yes"][i % 4]
        birth_sex = gender
        if i in (5, 12):
            birth_sex = "male" if gender == "female" else "female"
        if i % 5 == 3:
            birth_sex = None
        out.append({
            "id": f"m{i + 1:02d}",
            "nhi": f"ZZZ{i + 11:03d}{(i * 7) % 10}",
            "family": FAMILY[i % 10],
            "given": GIVEN[(i * 3 + i // 10) % 10],
            "gender": gender,
            "sex_at_birth": birth_sex,
            "birth_date": f"{1932 + (i * 7) % 40}-{1 + (i * 5) % 12:02d}-{1 + (i * 7 + 3) % 12:02d}",
            "ethnicity": ethnicity,
            "citizen": citizen,
            "resident": "yes" if citizen == "no" else None,
            "dhb": DHB if i % 2 == 0 else None,
            "domicile": DOMICILE if i % 3 != 1 else None,
            "line": f"{3 + i * 4} {['Example Street', 'Placeholder Road', 'Fictional Lane', 'Imaginary Avenue'][i % 4]}",
            "suburb": "Cove" if i % 4 != 3 else None,
            "city": "Waipu",
            "weight_kg": round(47.3 + i * 2.7, 1),
            "weight_date": f"2026-{9 + i % 3:02d}-{1 + (i * 5) % 12:02d}",
        })
    return out


def parse_bundle(text: str) -> dict | None:
    """Return the JSON object in a model answer, tolerating one code fence."""
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        value = json.loads(body)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def first(bundle: dict, resource_type: str) -> dict | None:
    for entry in bundle.get("entry") or []:
        resource = entry.get("resource") if isinstance(entry, dict) else None
        if isinstance(resource, dict) and resource.get("resourceType") == resource_type:
            return resource
    return None


def _extensions(node: dict, url: str) -> list[dict]:
    return [e for e in node.get("extension") or [] if isinstance(e, dict) and e.get("url") == url]


def _coded(node: dict, system: str, code: str) -> bool:
    codings = (node.get("valueCodeableConcept") or {}).get("coding") or []
    return any(isinstance(c, dict) and c.get("system") == system and c.get("code") == code for c in codings)


def score(person: dict, patient: dict | None, observation: dict | None) -> dict[str, bool]:
    """One boolean per fact in the source record. Facts that were not given are not scored."""
    patient, observation = patient or {}, observation or {}
    addresses = [a for a in patient.get("address") or [] if isinstance(a, dict)]
    address = addresses[0] if addresses else {}
    result = {
        "nhi": any(i.get("system") == NS + "nhi-id" and i.get("value") == person["nhi"]
                   for i in patient.get("identifier") or []),
        "name": any(n.get("family") == person["family"] and person["given"] in (n.get("given") or [])
                    for n in patient.get("name") or []),
        "gender": patient.get("gender") == person["gender"],
        "birth_date": patient.get("birthDate") == person["birth_date"],
        "address": person["line"] in (address.get("line") or []) and address.get("city") == person["city"],
    }
    if person["sex_at_birth"]:
        result["sex_at_birth"] = any(_coded(e, GENDER, person["sex_at_birth"])
                                     for e in _extensions(patient, SD + "sex-at-birth"))
    for n, item in enumerate(person["ethnicity"], 1):
        result[f"ethnicity_{n}"] = any(_coded(e, NS + "ethnic-group-level-4-code", item.split("|")[0])
                                       for e in _extensions(patient, SD + "nz-ethnicity"))
    for key, url, system in (("citizen", "nz-citizenship", "nz-citizenship-status-code"),
                             ("resident", "nz-residency", "nz-residency-code")):
        if person[key]:
            result[key] = any(_coded(status, NS + system, person[key])
                              for e in _extensions(patient, SD + url)
                              for status in _extensions(e, "status"))
    if person["dhb"]:
        result["dhb"] = any(_coded(e, NS + "dhb-code", person["dhb"].split("|")[0])
                            for e in _extensions(patient, SD + "dhb"))
    if person["domicile"]:
        # NZ Base 3.1.0 allows this extension on Patient AND on Address (NzAddress profile).
        # The first version of this scorer accepted only Patient and under-counted 49 correct answers.
        places = [patient, *addresses]
        result["domicile"] = any(_coded(e, NS + "domicile-code", person["domicile"].split("|")[0])
                                 for place in places for e in _extensions(place, SD + "domicile-code"))
    if person["suburb"]:
        result["suburb"] = any(e.get("valueString") == person["suburb"]
                               for a in addresses for e in _extensions(a, SD + "suburb"))
    quantity = observation.get("valueQuantity") or {}
    result["weight"] = (quantity.get("value") == person["weight_kg"] and quantity.get("code") == "kg"
                        and str(observation.get("effectiveDateTime", "")).startswith(person["weight_date"]))
    return result


NZ_FACTS = ("nhi", "sex_at_birth", "ethnicity", "citizen", "resident", "dhb", "domicile", "suburb")


def is_nz_fact(key: str) -> bool:
    return key.startswith(NZ_FACTS)
