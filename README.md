# nz-base-llm-eval

**Can a language model write FHIR that follows the New Zealand Base guide? Check the facts, not only the schema.**

A small, fully synthetic evaluation. A model gets a short patient record in plain text and must return a FHIR R4 Bundle that follows `NzPatient` from the [HL7 New Zealand Base Implementation Guide](https://fhir.org.nz/ig/base/) 3.1.0. Two independent checks then look at the Patient and the Observation inside it:

1. **The HL7 FHIR validator**: is the structure allowed?
2. **A fact-level scorer** (this repository): did each fact in the source record arrive in the place we expect, with the code system the guide defines?

In the tables below, a record "passes every fact check" when all of its scored facts do. [METHODS.md](METHODS.md) lists what the scorer does not look at.

They disagree often enough that you want both.

## What came out

Second run, 20 synthetic patients per cell:

| Model | Records that pass every fact check, profile name only | …with a short extract from the guide |
|---|---|---|
| gpt-5.5 | 3 / 20 | **20 / 20** |
| gpt-6.2-astra | 8 / 20 | **20 / 20** |
| gpt-5.4-mini | 0 / 20 | 1 / 20 |

- **A short extract did most of the work.** Five bullet points of canonical URLs took both larger models to 20 out of 20. It also cut the list price per record, by 70% for gpt-5.5 and 43% for gpt-6.2-astra, because they generated fewer tokens. The small model got 120 of 121 New Zealand facts right with the extract, but wrote 19 of 20 names as one string. The names were correct; separate family and given names are our check, and neither the prompt nor `NzPatient` asks for them.
- **No validator errors does not mean the facts are right.** Over both runs (360 answers), 82 records had no validator errors. In 20 of them at least one source fact was missing, incomplete or miscoded. Five of the 20 trace back to a gap in our first prompt; the other 15 do not.
- **Validator errors do not mean the facts are wrong.** 155 records passed every fact check, and 93 of those still had validator errors, 87 of them only for a missing `vital-signs` category on the weight.
- **Models invent plausible code systems.** A common one was `https://standards.digital.health.nz/ns/nz-residency-status-code`. NZ Base 3.1.0 defines `nz-residency-code`. It appeared in 33 records. Every time, the validator reported that URL as a warning, not an error. In 26 of the 33 records something else caused an error. The other 7 had no errors at all, so a pipeline that only stops on errors would have accepted them.

All tables are in [RESULTS.md](RESULTS.md). How it was done, and what went wrong on the way, is in [METHODS.md](METHODS.md).

## What happens if the model sees the validator's messages?

A common next step is a repair loop: return the validator's messages to the model and ask for a corrected answer. I took the 60 run 2 answers written with the profile name only and gave each model up to three rounds, once with errors only and once with errors and warnings. The instruction still said that every fact must be represented.

20 patients per row, first answer → last answer:

| Model | Shown to the model | No validator errors | Pass every fact check | NZ facts still anywhere in the answer (of 121) |
|---|---|---|---|---|
| gpt-5.4-mini | errors | 0 → 15 | 0 → **0** | 118 → **60** |
| gpt-5.4-mini | errors+warnings | 0 → 14 | 0 → **0** | 118 → **63** |
| gpt-5.5 | errors | 0 → 20 | 3 → 12 | 121 → 121 |
| gpt-5.5 | errors+warnings | 0 → 20 | 3 → 15 | 121 → 121 |
| gpt-6.2-astra | errors | 11 → 20 | 8 → 14 | 121 → 121 |
| gpt-6.2-astra | errors+warnings | 11 → 20 | 8 → 19 | 121 → 121 |

- **The small model reached "no errors" by deleting what the validator complained about.** Ethnicity, citizenship, sex at birth and domicile disappeared. All 29 of its error-free answers had lost at least one fact on the way.
- **The two larger models deleted nothing.** They still ended with error-free records in which a fact check failed: 6 and 8 of 20 with errors only.
- **Showing the warnings helped.** The invented residency code system only ever causes a warning. With errors only it was still there in 5 records for each larger model; with warnings shown, in none.

If you build a loop like this, compare the facts before and after. "The error count went down" is what deletion looks like too. Each loop ran once, so small differences between rows may be chance. Details are in [REPAIR.md](REPAIR.md).

## Does it hold in another country?

I repeated the first experiment with JP Core, Japanese records and Japanese era dates. The pattern was the same, and the small model converted three birth dates wrongly without a single validator error. See [jpcore/README.md](jpcore/README.md).

## Rebuild the numbers

No API key, no network, no packages beyond Python 3.10+:

```bash
python3 -m unittest discover -s tests -t .
python3 -m nzeval.report      # rewrites RESULTS.md from data/
python3 -m nzeval.repair      # rewrites REPAIR.md from data/
python3 -m jpcore.report      # rewrites jpcore/RESULTS.md from jpcore/data/
```

The tests take a correct record, break one thing at a time (swap day and month, use an undefined code system, flatten a nested extension) and check that exactly that fact fails.

## Limits

- One vendor, three model snapshots, 20 fictional people, one region, four ethnicity codes. This is a check of a method, not a ranking of models.
- The extract contains the URLs that are scored. With it, the test measures whether a model follows a specification it was given, not whether it knows New Zealand's.
- The validator ran without a terminology server, so most codes were not checked against their value sets.
- The validator saw the Patient and the Observation one at a time, with the Patient's declared profile set to `NzPatient`. The original Bundles were not validated as they stood.
- The answer key is ours. The first version of the scorer was wrong about one extension (see METHODS.md).
- Nothing here is clinical, and none of it is about real patients. NHI numbers use the `ZZZ` test prefix.

## Data

`data/` holds the prompts, all 360 model answers, the 155 corrected answers from the repair loop, the validator's messages and the list of canonical URLs found in the NZ Base 3.1.0 package (CC0).

## License

MIT, see [LICENSE](LICENSE). The list of canonical URLs comes from the NZ Base package, which HL7 New Zealand publishes under CC0-1.0. The JP Core list comes from the JP Core 1.2.0 package. This is an independent project, not affiliated with HL7 New Zealand or Health New Zealand.

*Built with AI assistance (Claude). The questions and decisions are the author's.*
