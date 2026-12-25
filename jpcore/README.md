# The same test with JP Core

Does the pattern hold in another country? This is the first experiment again, with [JP Core](https://jpfhir.jp/fhir/core/) 1.2.0 instead of NZ Base: 20 fictional patients, the same three models, and the same two prompts (profile names only, or with a five-bullet extract from the guide). 120 answers.

The records are in Japanese. Each one asks for a `JP_Patient`, a `JP_Coverage` and a `JP_Observation_BodyMeasurement`, and has the things that make Japanese records easy to get wrong:

- dates in the era calendar: 昭和28年4月1日 is 1953-04-01
- a name in kanji and again in kana, told apart by an extension
- a patient number whose system is built from the hospital's 10-digit code, with a 1 in front
- an insurance card with a symbol, a number and a branch number

## What came out

| Model | Records that pass every fact check, profile names only | …with a short extract from the guide |
|---|---|---|
| gpt-5.5 | 1 / 20 | **20 / 20** |
| gpt-6.2-astra | 7 / 20 | **20 / 20** |
| gpt-5.4-mini | 0 / 20 | 10 / 20 |

- **Same pattern as New Zealand.** A short extract took the two larger models to 20 out of 20 and lowered the list price per record.
- **The mistakes a validator cannot see were in the worst places.** With the extract, the small model converted three birth dates wrongly: 1953 became 1958, 1950 became 1975, and 1957 became 1932. A wrong date is still a valid date. 17 of its 20 answers had no validator errors, and 8 of those failed a fact check.
- **The two larger models made no birth date errors** in 80 answers.
- **Without the extract, about half of the patient identifiers from the larger models had the wrong system**, most often because the leading 1 was missing. It is still a well-formed OID.

All numbers are in [RESULTS.md](RESULTS.md). Rebuild them with `python3 -m jpcore.report`.

## How it was checked

HL7 FHIR validator 7.0.10 with the official `jp-core.r4` 1.2.0 snapshot package and `jpfhir-terminology` 1.3.0, no terminology server. Before the run, JP Core's own examples for the three profiles passed with no errors, and a deliberately broken one failed. As in the first experiment, each resource was checked on its own with its profile set.

A trial with two patients, not included here, found two of my mistakes before the real run. The scorer accepted only the URL form of the insurer number, although JP Core's `NamingSystem` lists an OID for the same thing. And the record did not say whether the insurance was active, although `Coverage.status` is required.

Two choices to know about. A symbol or number written as an `identifier` instead of in the extension that `JP_Coverage` defines counts as wrong; accepting it would not change any number in the table above. The weight code was given in the record, so only its code system is tested.

The limits in the [main README](../README.md#limits) apply here too. The answer key is ours and has not been reviewed by the JP Core authors. This is an independent project, not affiliated with them.
