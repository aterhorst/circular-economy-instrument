"""Prompt-versus-standard consistency checks for instrument v2.1.9.

No network access, no AzureOpenAI client. Reads the prompt template and the
standard directly off disk and cross-checks them against each other -- the
gap the existing tests left open: test_standard_schema_consistency.py and
test_standard_crossrefs.py both check the standard against schema_v2_1.py
or against itself, but nothing checked the prompt against the standard. That
gap is why the prompt shipped four versions describing a deleted "enabling
services" category, omitting E8 from its Step 2 gloss, and instructing the
model to answer NONE with reason E9 -- a code the validator has rejected
since v2.1.1 -- and no test caught any of it.

Run with:  python3 -m pytest tests/test_prompt_standard_consistency.py -v -s
"""

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
INSTRUMENT_V2_DIR = REPO_ROOT / "instrument" / "v2"
STANDARD_PATH = INSTRUMENT_V2_DIR / "classification_standard_v2_1_9_draft.txt"
PROMPT_PATH = INSTRUMENT_V2_DIR / "classify_prompt_v2_1_9_draft.txt"

# Exclusion header lines look like: "  E1  CREDITS. The firm's business is..."
_EXCLUSION_DEFINED_RE = re.compile(r"^  (E\d+)  [A-Z][A-Z \-]*\.", re.MULTILINE)

# Any bare E-code mentioned anywhere, e.g. "E1 to E8", "reason E9", "see E3".
_E_CODE_MENTION_RE = re.compile(r"\b(E\d+)\b")

# The range Step 2 states it tests, e.g. "E1 to E7".
_STEP2_RANGE_RE = re.compile(r"E(\d+) to E(\d+)")

# The eight pattern labels plus NONE, taken from the standard's own OUTPUT
# JSON spec line: "REPAIR | RESALE | ... | DEMAT | NONE".
_PATTERN_ENUM_LINE_RE = re.compile(r'"primary_pattern":\s*"([^"]+)"')

# Bare pattern-name mentions in the prompt (all-caps tokens matching a
# pattern label). NONE is excluded -- it is not a pattern, and the prompt
# legitimately says NONE several times as an answer, not a pattern reference.
_PATTERN_MENTION_RE = re.compile(r"\b(REPAIR|RESALE|RESTORE|RECYCLE|CASCADE|ORGANIC|ACCESS|DEMAT)\b")


def _standard_text() -> str:
    return STANDARD_PATH.read_text()


def _prompt_text() -> str:
    return PROMPT_PATH.read_text()


def _defined_exclusion_codes(standard_text: str) -> set[str]:
    return set(_EXCLUSION_DEFINED_RE.findall(standard_text))


def _defined_pattern_names(standard_text: str) -> set[str]:
    m = _PATTERN_ENUM_LINE_RE.search(standard_text)
    assert m, "could not find the primary_pattern enum line in the standard's OUTPUT section"
    return {name.strip() for name in m.group(1).split("|")} - {"NONE"}


def _step2_gloss_items(prompt_text: str) -> list[str]:
    """The parenthetical gloss list in Step 2, e.g. "(credits, commodity
    trading, ..., not circular)". Extracted between STEP 2 and STEP 3 so a
    parenthetical anywhere else in the prompt can't be picked up instead."""
    step2_idx = prompt_text.index("STEP 2")
    step3_idx = prompt_text.index("STEP 3")
    step2_text = prompt_text[step2_idx:step3_idx]
    paren_match = re.search(r"\(([^)]*)\)", step2_text)
    assert paren_match, "no parenthetical gloss list found in Step 2"
    gloss = paren_match.group(1).replace("\n", " ")
    return [item.strip() for item in gloss.split(",") if item.strip()]


def _step2_tested_codes(prompt_text: str) -> set[str]:
    """The exclusion codes Step 2 itself declares it tests, from its own
    "E<n> to E<n>" range -- not necessarily every code the standard
    defines, since a code can be held back as a later-step default."""
    step2_idx = prompt_text.index("STEP 2")
    step3_idx = prompt_text.index("STEP 3")
    step2_text = prompt_text[step2_idx:step3_idx]
    m = _STEP2_RANGE_RE.search(step2_text)
    assert m, "Step 2 does not state an 'E<n> to E<n>' exclusion range"
    lo, hi = int(m.group(1)), int(m.group(2))
    return {f"E{n}" for n in range(lo, hi + 1)}


def test_prompt_e_codes_are_subset_of_standard_defined_codes():
    """Task 3A: every E-code the prompt names must be defined in the
    standard. A prompt naming a code the standard doesn't define fails."""
    standard_text = _standard_text()
    prompt_text = _prompt_text()

    defined = _defined_exclusion_codes(standard_text)
    referenced = set(_E_CODE_MENTION_RE.findall(prompt_text))

    print(f"\nDefined exclusion codes (standard) : {sorted(defined, key=lambda s: int(s[1:]))}")
    print(f"Referenced exclusion codes (prompt) : {sorted(referenced, key=lambda s: int(s[1:]))}")

    assert defined, "no exclusion codes found in the standard"
    assert referenced, "no exclusion codes found in the prompt"
    dangling = referenced - defined
    assert not dangling, f"prompt names exclusion codes the standard does not define: {sorted(dangling)}"


def test_prompt_names_no_code_outside_e1_e8():
    """Task 3B: the specific check that would have caught the E9 defect --
    the prompt must never name a code outside the fixed E1-E8 range, even
    if some future standard revision were to (re)define a ninth code."""
    prompt_text = _prompt_text()
    referenced = set(_E_CODE_MENTION_RE.findall(prompt_text))
    allowed = {f"E{n}" for n in range(1, 9)}

    print(f"\nReferenced exclusion codes (prompt): {sorted(referenced, key=lambda s: int(s[1:]))}")
    print(f"Allowed range                       : {sorted(allowed, key=lambda s: int(s[1:]))}")

    outside_range = referenced - allowed
    assert not outside_range, (
        f"prompt names exclusion codes outside E1-E8: {sorted(outside_range)} "
        f"-- this is the exact defect class that let 'E9' survive four versions"
    )


def test_step2_gloss_count_matches_step2_tested_exclusion_range():
    """Task 3C: the parenthetical gloss list in Step 2 must name exactly the
    exclusion codes Step 2 itself declares it tests (its own "E<n> to E<n>"
    range) -- derived dynamically rather than hardcoded, since which codes
    Step 2 tests (vs. holds back as a later-step default) can change between
    instrument revisions. Under v2.1.9, Step 2 tests E1-E8 (all defined
    codes), so the standard's 8 defined codes and Step 2's tested range now
    coincide; a gloss that drifts out of sync with Step 2's own declared
    range still fails."""
    standard_text = _standard_text()
    prompt_text = _prompt_text()

    defined = _defined_exclusion_codes(standard_text)
    tested = _step2_tested_codes(prompt_text)
    gloss_items = _step2_gloss_items(prompt_text)

    print(f"\nDefined exclusion codes (standard) : {sorted(defined, key=lambda s: int(s[1:]))} (n={len(defined)})")
    print(f"Step 2 tested range (prompt)        : {sorted(tested, key=lambda s: int(s[1:]))} (n={len(tested)})")
    print(f"Step 2 gloss items (prompt)         : {gloss_items} (n={len(gloss_items)})")

    assert tested <= defined, (
        f"Step 2 declares it tests codes the standard does not define: {sorted(tested - defined)}"
    )
    assert len(gloss_items) == len(tested), (
        f"Step 2 gloss lists {len(gloss_items)} items {gloss_items} but Step 2's own "
        f"declared range is {sorted(tested)} ({len(tested)} codes) -- "
        f"the gloss has drifted out of sync with Step 2's own range"
    )


def test_prompt_pattern_mentions_are_defined_in_standard():
    """Task 3D: every pattern name the prompt references (if any) must be
    defined in the standard. NONE is not a pattern and is excluded."""
    standard_text = _standard_text()
    prompt_text = _prompt_text()

    defined_patterns = _defined_pattern_names(standard_text)
    referenced_patterns = set(_PATTERN_MENTION_RE.findall(prompt_text))

    print(f"\nDefined pattern names (standard)    : {sorted(defined_patterns)}")
    print(f"Referenced pattern names (prompt)   : {sorted(referenced_patterns)}")

    dangling = referenced_patterns - defined_patterns
    assert not dangling, f"prompt references pattern names the standard does not define: {sorted(dangling)}"


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v", "-s"]))
