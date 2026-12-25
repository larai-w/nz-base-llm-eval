"""The same test for Japan: synthetic records, and a fact-level scorer for JP Core 1.2.0 output.

The records are in Japanese and give dates in the Japanese era calendar
(昭和28年4月1日 is 1953-04-01). No network access, no third-party packages.
"""
from __future__ import annotations

import re
import unicodedata

BASE = "http://jpfhir.jp/fhir/core/"
EXT = BASE + "Extension/StructureDefinition/"
REPRESENTATION = "http://hl7.org/fhir/StructureDefinition/iso21090-EN-representation"
PROFILES = {"Patient": BASE + "StructureDefinition/JP_Patient",
            "Coverage": BASE + "StructureDefinition/JP_Coverage",
            "Observation": BASE + "StructureDefinition/JP_Observation_BodyMeasurement"}
# JP Core: the OID root, then "1" and the 10-digit institution code. The code is the example in the guide.
PATIENT_ID_SYSTEM = "urn:oid:1.2.392.100495.20.3.51.1"
INSTITUTION = "1312345670"
# JP Core's own NamingSystem resources list these as the same thing, so both spellings count.
INSURER_SYSTEMS = (BASE + "mhlw/IdSystem/InsurerNumber", "urn:oid:1.2.392.100495.20.3.61")
WEIGHT_SYSTEMS = (BASE + "CodeSystem/JP_ObservationBodyMeasurementCode_CS",
                  "http://medis.or.jp/CodeSystem/master-nursingObservationKeyCode", "urn:oid:1.2.392.200119.4.804")
COVERAGE_EXTENSIONS = {"symbol": "JP_Coverage_InsuredPersonSymbol", "number": "JP_Coverage_InsuredPersonNumber",
                       "sub": "JP_Coverage_InsuredPersonSubNumber"}

# Surnames are words such as "sample", "example" and "fictional".
FAMILY = [("見本", "ミホン"), ("例文", "レイブン"), ("架空", "カクウ"), ("仮名", "カメイ"), ("試験", "シケン"),
          ("練習", "レンシュウ"), ("模擬", "モギ"), ("想定", "ソウテイ"), ("空想", "クウソウ"), ("下書", "シタガキ")]
GIVEN = [("花子", "ハナコ"), ("太郎", "タロウ"), ("幸子", "サチコ"), ("健一", "ケンイチ"), ("和子", "カズコ"),
         ("清", "キヨシ"), ("節子", "セツコ"), ("茂", "シゲル"), ("千代", "チヨ"), ("実", "ミノル")]


def make_people() -> list[dict]:
    out = []
    for i in range(20):
        given = GIVEN[(i * 3 + i // 10 * 2) % 10]
        out.append({
            "id": f"j{i + 1:02d}",
            "patient_number": f"{(i * 7919 + 13) % 10 ** 8:08d}",
            "family": FAMILY[i % 10],
            "given": given,
            "gender": "female" if GIVEN.index(given) % 2 == 0 else "male",
            "birth": (1932 + (i * 7) % 40, 1 + (i * 5) % 12, 1 + (i * 7 + 3) % 12),
            "postal_code": f"999-{(i * 37 + 1) % 10000:04d}",
            "street": f"例町{1 + i % 9}丁目{2 + i}番{1 + i % 5}号",
            "insurer": f"{(i * 613 + 12345) % 10 ** 8:08d}",
            "symbol": ["見本", "例あ", "１２", "仮"][i % 4],
            "number": str(100 + i * 17),
            "sub": f"{1 + i % 3:02d}" if i % 4 != 3 else None,
            "weight_kg": round(47.3 + i * 2.7, 1),
            "measured": (2026, 9 + i % 3, 1 + (i * 5) % 12),
        })
    return out


def iso(date: tuple[int, int, int]) -> str:
    return "{}-{:02d}-{:02d}".format(*date)


def plain(value) -> str:
    """Compare text without full-width/half-width differences or spaces."""
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", str(value if value is not None else "")))


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def first(bundle: dict, resource_type: str) -> dict:
    for entry in bundle.get("entry") or []:
        resource = entry.get("resource") if isinstance(entry, dict) else None
        if isinstance(resource, dict) and resource.get("resourceType") == resource_type:
            return resource
    return {}


def _extensions(node: dict, url: str) -> list[dict]:
    return [e for e in node.get("extension") or [] if isinstance(e, dict) and e.get("url") == url]


def score(person: dict, bundle: dict | None) -> dict[str, bool]:
    """One boolean per fact in the source record. Facts that were not given are not scored."""
    bundle = bundle or {}
    patient, coverage, observation = (first(bundle, t) for t in PROFILES)

    def name(part: int, representation: str) -> bool:
        return any(plain(n.get("family")) == person["family"][part]
                   and [plain(g) for g in n.get("given") or []] == [person["given"][part]]
                   and any(e.get("valueCode") == representation for e in _extensions(n, REPRESENTATION))
                   for n in patient.get("name") or [])

    addresses = [a for a in patient.get("address") or [] if isinstance(a, dict)]
    street = plain("見本県架空市" + person["street"])

    def joined(a: dict) -> str:
        return plain("".join([a.get("state") or "", a.get("city") or "", a.get("district") or "", *(a.get("line") or [])]))

    result = {
        "patient_id": any(i.get("system") == PATIENT_ID_SYSTEM + INSTITUTION and i.get("value") == person["patient_number"]
                          for i in patient.get("identifier") or []),
        "name_kanji": name(0, "IDE"),
        "name_kana": name(1, "SYL"),
        "gender": patient.get("gender") == person["gender"],
        "birth_date": patient.get("birthDate") == iso(person["birth"]),
        "postal_code": any(plain(a.get("postalCode")).replace("-", "") == person["postal_code"].replace("-", "")
                           for a in addresses),
        "address": any(street in joined(a) or street in plain(a.get("text")) for a in addresses),
        "insurer_number": any(d.get("system") in INSURER_SYSTEMS and plain(d.get("value")) == person["insurer"]
                              for d in walk(bundle)),
    }
    for key, extension in COVERAGE_EXTENSIONS.items():
        if person[key]:
            result[f"insured_{key}"] = any(plain(e.get("valueString")) == plain(person[key])
                                           for e in _extensions(coverage, EXT + extension))
    quantity = observation.get("valueQuantity") or {}
    result["weight"] = (quantity.get("value") == person["weight_kg"] and "kg" in (quantity.get("code"), quantity.get("unit"))
                        and str(observation.get("effectiveDateTime", "")).startswith(iso(person["measured"])))
    result["weight_code"] = any(isinstance(c, dict) and c.get("system") in WEIGHT_SYSTEMS and c.get("code") == "31000296"
                                for c in (observation.get("code") or {}).get("coding") or [])
    return result


JAPANESE_FACTS = ("patient_id", "name_kanji", "name_kana", "insurer_number", "insured_", "weight_code")


def invented_urls(bundle: dict | None, known: set[str]) -> set[str]:
    """jpfhir.jp systems and extension URLs that JP Core 1.2.0 does not contain."""
    values = {d.get(k) for d in walk(bundle or {}) for k in ("system", "url") if isinstance(d.get(k), str)}
    return {v.split("|")[0] for v in values if "jpfhir.jp" in v} - known
