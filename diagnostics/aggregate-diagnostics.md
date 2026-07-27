# Aggregate diagnostics

Aggregate-only figures for the classification instrument and pipeline run, reproduced from the
project's internal audit. No firm-level identifiers, names, or descriptions appear anywhere in
this file — the underlying firm dataset is licensed from S&P Capital IQ Pro and cannot be
redistributed (see the repository README).

## 1. Pipeline stage counts (v2.1.4 frozen run)

| Stage | Count |
|---|---|
| Starting firm list | 101,272 |
| Flagged potentially circular (first screen) | 9,315 |
| Website text collected (non-empty scraped text) | 6,845 |
| Classified: valid | 6,838 |
| Classified: rejected (schema-invalid) | 7 |

## 2. The remainder (no circular pattern)

| Metric | Value |
|---|---|
| Denominator (classified, valid records) | 6,838 |
| Assigned `NONE` (no circular pattern) | 5,055 |
| Share | 73.93% |

## 3. Category distribution

Ranked by count, over the 6,838 classified records:

| Rank | Category | Count | Share of classified (6,838) |
|---|---|---|---|
| 1 | NONE (no pattern) | 5,055 | 73.93% |
| 2 | REPAIR | 565 | 8.26% |
| 3 | ACCESS | 530 | 7.75% |
| 4 | RECYCLE | 332 | 4.86% |
| 5 | RESALE | 242 | 3.54% |
| 6 | RESTORE | 47 | 0.69% |
| 7 | CASCADE | 37 | 0.54% |
| 8 | DEMAT | 18 | 0.26% |
| 9 | ORGANIC | 12 | 0.18% |

Sum check: 1,783 non-NONE + 5,055 NONE = 6,838.

## 4. Two-version comparison (v2.1.8 vs v2.1.9)

Instrument versions v2.1.8 and v2.1.9 differ by a single procedural change: restoring exclusion
code E8 to Step 2 of the classification prompt. Both were run against the same 333-firm
stress-test sample (composition in §5 below) on the same model and temperature.

**19 of 333 firms (5.7%) received a different label between the two versions.**

Grouped by unordered (v2.1.8, v2.1.9) label pair, with no firm identifiers:

| Boundary (unordered label pair) | Count |
|---|---|
| E3 ↔ E8 | 6 |
| E8 ↔ REPAIR | 3 |
| E1 ↔ E8 | 2 |
| E8 ↔ RESTORE | 1 |
| REJECTED ↔ E3 | 1 |
| E2 ↔ RECYCLE | 1 |
| REPAIR ↔ RESTORE | 1 |
| CASCADE ↔ E8 | 1 |
| E8 ↔ RECYCLE | 1 |
| E4 ↔ E8 | 1 |
| E8 ↔ DEMAT | 1 |

This is 11 distinct label-pair boundaries. The top 3 by frequency (E3↔E8: 6, E8↔REPAIR: 3,
E1↔E8: 2) account for 11 of the 19 disagreements; the remaining 8 are singletons on 8 different
boundaries. An alternative, more mechanistically direct cut — disagreements with `E8` on either
side, consistent with E8 being the single instrument change between the two versions — covers 16
of the 19.

## 5. Stress-test sample composition (333 firms)

The sample is stratified, not a simple random draw. Strata are defined entirely by each firm's
own business description and scraped website text (keyword/topic screens), never by any prior
classification.

| Stratum | Purpose | Actual |
|---|---|---|
| S1 | carbon/environmental credits | 70 |
| S2 | commodity trading/broking | 10 |
| S3 | packaging manufacturers | 25 |
| S4 | used-goods/vehicle dealers | 30 |
| S5 | repair/refurbishment/remanufacture | 30 |
| S6 | organics-processing borderline | 20 |
| S7 | related-entity canary | 3 |
| S8 | access/rental/lease/sharing | 25 |
| S9 | dematerialisation candidates | 20 |
| **Boundary-weighted subtotal (S1–S9)** | | **233** |
| S10 | random baseline — excluded set | 40 |
| S11 | random baseline — included set | 60 |
| **Random-baseline subtotal (S10–S11)** | | **100** |
| **Total** | | **333** |

## Checksum verification

Instrument checksums for the frozen run of record (v2.1.4), for independent verification against
`instrument/v2/FREEZE_v2.1.4.json` in this repository:

- `classification_standard_v2_1_4_draft.txt`: `4a43db4e2a3cd5fad8adb882ae8a804af08bdbb55c494e8bc8d2122ae08e5dc9`
- `classify_prompt_v2_1_4_draft.txt`: `29156519c14805bd754a7e3876d97691c1bd790ca1f293b2634def494726c3eb`
- `schema_v2_1.py` (at freeze time): `4958dc110c4a4fcdc525d442b6b6945393ffc79858121649683ca4e45999075e`
- `pattern_strategy_rules_v2_1.json`: `d565e32717b8f2eef47005c7baec20993ff8cd1d9de77e7fb70efddbfe015527`

Note: the live `schema_v2_1.py` shipped in this archive is the current v2.1.9-era file and its
hash will not match the v2.1.4 freeze value above — that file was correct at freeze time and was
later overwritten in place when a subsequent instrument version was installed under the same
filename in the internal project history. It does not affect the v2.1.4 counts in §§1–3 above,
which were generated and verified against the correct schema at the time.

## Provenance

| Item | Instrument version | Model | Notes |
|---|---|---|---|
| §1–§3 pipeline counts | v2.1.4 (frozen) | `gpt-4.1-batch` | Frozen run of record |
| §4 two-version comparison | v2.1.8 vs v2.1.9 | `gpt-4.1` | Temperature 0.1, 333-firm stress-test sample |
| §5 stress-test sample | n/a | n/a | Deterministic keyword screen + seeded random draw, no model involved |
