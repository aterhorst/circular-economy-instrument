# Circular Economy Classification Instrument

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21613597.svg)](https://doi.org/10.5281/zenodo.21613597)

This repository is the citable reproducibility artifact for a business-model-pattern
classification instrument used to identify genuinely circular Australian companies from
business descriptions and website text, via an LLM-assisted classification pipeline. It
contains the classification standard, the model prompt, the output validation rules, the
pattern-to-strategy mapping, and aggregate (firm-anonymous) diagnostics from the associated
study.

## What's in this repository

- **`instrument/v2/`** — the classification standard (`classification_standard_v2_1_9_draft.txt`),
  the model prompt template (`classify_prompt_v2_1_9_draft.txt`), the output validation schema
  (`schema_v2_1.py`), and the deterministic pattern-to-strategy mapping
  (`pattern_strategy_rules_v2_1.json`). `FREEZE_v2.1.3.json` and `FREEZE_v2.1.4.json` are frozen
  checksums/metadata for the two instrument versions used to produce the headline results.
- **`pipeline/`** — the classification stage of the pipeline (`step3_classify.py`), its
  configuration loader (`run_manifest.py`, `config.py`), and the versioned pipeline settings
  (`configs/pipeline_config.json`). This is the code that assembles the prompt, calls the model,
  and validates/parses the response against the schema.
- **`tests/`** — the offline test suite covering schema validation, prompt assembly, and
  cross-consistency between the standard, the prompt, and the schema (no network access, no
  model calls).
- **`diagnostics/aggregate-diagnostics.md`** — aggregate pipeline stage counts, category
  distribution, the two-instrument-version comparison, stress-test sample composition, and
  checksum verification, all at the aggregate level.

## What is deliberately not in this repository

**No firm-level data.** The firm-level dataset underlying this study — company names,
descriptions, GICS classifications, and scraped website text — was obtained from **S&P Capital
IQ Pro under licence and cannot be redistributed.** Accordingly:

- `pipeline/step1_select.py` (candidate pre-filter) and `pipeline/step2_scrape.py` (website
  scraping) are omitted, since they operate directly on the licensed dataset and are not needed
  to inspect the instrument, the validation logic, or the pattern-to-strategy mapping.
- All diagnostics in `diagnostics/aggregate-diagnostics.md` are aggregate counts and
  distributions only — no company name, entity identifier, or business description appears
  anywhere in this repository.
- `pipeline/config.py` in this archive is a redacted copy: the real data path and Azure OpenAI
  endpoint have been replaced with placeholders. This archive is not intended to be run
  end-to-end against real data — it documents and lets others verify the instrument itself.

## Running the tests

```bash
export AZURE_OPENAI_KEY=dummy   # required to import config.py; never called
python3 -m pytest tests/ -v
```

The test suite runs entirely offline: it exercises schema validation, prompt-template
placeholder substitution, and a dry-run classification path against a small set of built-in
dummy firms — no network access and no real model call.

## Versioning

This archive corresponds to the instrument state used in the associated paper. See
`diagnostics/aggregate-diagnostics.md` for exactly which instrument version(s) produced which
reported figure, and `instrument/v2/FREEZE_v2.1.3.json` / `FREEZE_v2.1.4.json` for frozen
checksums of the standard, prompt, and schema at the time each frozen run was produced.

## Licence

Code in this repository is released under the MIT licence (see `LICENSE`).
