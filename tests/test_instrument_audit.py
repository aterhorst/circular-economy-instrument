"""Instrument audit for v2.1.9: the fifteen checks from the install brief.

No network access, no AzureOpenAI client. Reads the standard, the prompt,
and pattern_strategy_rules_v2_1.json directly off disk and cross-checks
them against each other and against a fixed set of structural invariants.

Assertion 9 is the regression test for the defect that cost the previous
full run: E8 is a Step-4-only default and must never appear inside the
E1-E7 exclusion bodies, where its presence would let the model reach for
it as a Step-2 exclusion instead of testing the patterns first. Do not
weaken this assertion.

Run with:  python3 -m pytest tests/test_instrument_audit.py -v -s
"""

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
INSTRUMENT_V2_DIR = REPO_ROOT / "instrument" / "v2"
STANDARD_PATH = INSTRUMENT_V2_DIR / "classification_standard_v2_1_9_draft.txt"
PROMPT_PATH = INSTRUMENT_V2_DIR / "classify_prompt_v2_1_9_draft.txt"
RULES_PATH = INSTRUMENT_V2_DIR / "pattern_strategy_rules_v2_1.json"

# Boundary rule definition lines: "B1. REPAIR versus RESTORE: ..."
_BOUNDARY_DEFINED_RE = re.compile(r"^(B\d+)\.", re.MULTILINE)

# Exclusion header lines: "  E1  CREDITS. The firm's business is..."
_EXCLUSION_DEFINED_RE = re.compile(r"^  (E\d+)  [A-Z][A-Z \-]*\.", re.MULTILINE)

# Any bare B<n>/E<n> token mentioned anywhere in prose.
_MENTION_RE = re.compile(r"\b([BE]\d+)\b")

# The eight pattern labels from the standard's OUTPUT primary_pattern line.
_PATTERN_ENUM_LINE_RE = re.compile(r'"primary_pattern":\s*"([^"]+)"')

# The top of the none_reason range, e.g. "E1..E8, only when ...".
_NONE_REASON_RANGE_RE = re.compile(r'"none_reason":\s*"E1\.\.E(\d+)')

# The standard's own version marker: "Version 2.1.8-draft".
_STANDARD_VERSION_RE = re.compile(r"^Version (\S+)", re.MULTILINE)

# The prompt's own version marker: "Instrument version 2.1.8-draft".
_PROMPT_VERSION_RE = re.compile(r"^Instrument version (\S+)", re.MULTILINE)


def _standard_text() -> str:
    return STANDARD_PATH.read_text()


def _prompt_text() -> str:
    return PROMPT_PATH.read_text()


def _rules_json() -> dict:
    return json.loads(RULES_PATH.read_text())


def _defined_boundary_codes(standard_text: str) -> set[str]:
    return set(_BOUNDARY_DEFINED_RE.findall(standard_text))


def _defined_exclusion_codes(standard_text: str) -> set[str]:
    return set(_EXCLUSION_DEFINED_RE.findall(standard_text))


def _defined_pattern_names(standard_text: str) -> set[str]:
    m = _PATTERN_ENUM_LINE_RE.search(standard_text)
    assert m, "could not find the primary_pattern enum line in the standard's OUTPUT section"
    return {name.strip() for name in m.group(1).split("|")} - {"NONE"}


def _exclusion_blocks(standard_text: str) -> dict[str, str]:
    """Body text of each defined E<n> block, from its header to the next
    E<n> header or the end of the NONE section (BOUNDARY RULES)."""
    matches = list(_EXCLUSION_DEFINED_RE.finditer(standard_text))
    assert matches, "no exclusion code headers found"
    section_end = standard_text.index("\nBOUNDARY RULES")
    blocks = {}
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else section_end
        blocks[m.group(1)] = standard_text[start:end]
    return blocks


def _step2_gloss_items(prompt_text: str) -> list[str]:
    step2_idx = prompt_text.index("STEP 2")
    step3_idx = prompt_text.index("STEP 3")
    step2_text = prompt_text[step2_idx:step3_idx]
    paren_match = re.search(r"\(([^)]*)\)", step2_text)
    assert paren_match, "no parenthetical gloss list found in Step 2"
    gloss = paren_match.group(1).replace("\n", " ")
    return [item.strip() for item in gloss.split(",") if item.strip()]


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text)


# 1. exactly eight patterns defined, and no "seven pattern" text anywhere
def test_1_exactly_eight_patterns_and_no_seven_pattern_text():
    standard_text = _standard_text()
    prompt_text = _prompt_text()

    defined_patterns = _defined_pattern_names(standard_text)
    print(f"\nDefined patterns: {sorted(defined_patterns)} (n={len(defined_patterns)})")
    assert len(defined_patterns) == 8, f"expected 8 patterns, found {len(defined_patterns)}: {sorted(defined_patterns)}"

    for label, text in (("standard", standard_text), ("prompt", prompt_text)):
        assert "seven pattern" not in text.lower(), f"{label} contains stray 'seven pattern' text"


# 2. every E<n> referenced in the standard is defined in the standard
def test_2_standard_e_code_references_are_defined_in_standard():
    standard_text = _standard_text()
    defined_e = _defined_exclusion_codes(standard_text)
    referenced_e = {m for m in _MENTION_RE.findall(standard_text) if m.startswith("E")}
    print(f"\nDefined E codes (standard)   : {sorted(defined_e, key=lambda s: int(s[1:]))}")
    print(f"Referenced E codes (standard): {sorted(referenced_e, key=lambda s: int(s[1:]))}")
    dangling = referenced_e - defined_e
    assert not dangling, f"standard references E codes it never defines: {sorted(dangling)}"


# 3. every B<n> referenced in the standard is defined in the standard
def test_3_standard_b_code_references_are_defined_in_standard():
    standard_text = _standard_text()
    defined_b = _defined_boundary_codes(standard_text)
    referenced_b = {m for m in _MENTION_RE.findall(standard_text) if m.startswith("B")}
    print(f"\nDefined B codes (standard)   : {sorted(defined_b, key=lambda s: int(s[1:]))}")
    print(f"Referenced B codes (standard): {sorted(referenced_b, key=lambda s: int(s[1:]))}")
    dangling = referenced_b - defined_b
    assert not dangling, f"standard references B codes it never defines: {sorted(dangling)}"


# 4. every E<n> referenced in the prompt is defined in the standard
def test_4_prompt_e_code_references_are_defined_in_standard():
    standard_text = _standard_text()
    prompt_text = _prompt_text()
    defined_e = _defined_exclusion_codes(standard_text)
    referenced_e = {m for m in _MENTION_RE.findall(prompt_text) if m.startswith("E")}
    print(f"\nDefined E codes (standard) : {sorted(defined_e, key=lambda s: int(s[1:]))}")
    print(f"Referenced E codes (prompt): {sorted(referenced_e, key=lambda s: int(s[1:]))}")
    dangling = referenced_e - defined_e
    assert not dangling, f"prompt references E codes the standard does not define: {sorted(dangling)}"


# 5. every B<n> referenced in the prompt is defined in the standard
def test_5_prompt_b_code_references_are_defined_in_standard():
    standard_text = _standard_text()
    prompt_text = _prompt_text()
    defined_b = _defined_boundary_codes(standard_text)
    referenced_b = {m for m in _MENTION_RE.findall(prompt_text) if m.startswith("B")}
    print(f"\nDefined B codes (standard) : {sorted(defined_b, key=lambda s: int(s[1:]))}")
    print(f"Referenced B codes (prompt): {sorted(referenced_b, key=lambda s: int(s[1:]))}")
    dangling = referenced_b - defined_b
    assert not dangling, f"prompt references B codes the standard does not define: {sorted(dangling)}"


# 6. the OUTPUT primary_pattern enum equals the defined patterns plus NONE
def test_6_output_primary_pattern_enum_equals_defined_patterns_plus_none():
    standard_text = _standard_text()
    m = _PATTERN_ENUM_LINE_RE.search(standard_text)
    assert m, "could not find the primary_pattern enum line"
    enum_values = {v.strip() for v in m.group(1).split("|")}
    defined_patterns = _defined_pattern_names(standard_text)
    expected = defined_patterns | {"NONE"}
    print(f"\nOUTPUT primary_pattern enum: {sorted(enum_values)}")
    print(f"Expected (patterns + NONE) : {sorted(expected)}")
    assert enum_values == expected, f"OUTPUT enum {sorted(enum_values)} != defined patterns + NONE {sorted(expected)}"


# 7. the OUTPUT none_reason range top equals the highest defined E code
def test_7_output_none_reason_range_top_equals_highest_defined_e_code():
    standard_text = _standard_text()
    m = _NONE_REASON_RANGE_RE.search(standard_text)
    assert m, "could not find the none_reason range in the OUTPUT section (expected 'E1..E<n>')"
    range_top = int(m.group(1))
    defined_e = _defined_exclusion_codes(standard_text)
    highest_defined = max(int(e[1:]) for e in defined_e)
    print(f"\nOUTPUT none_reason range top: E{range_top}")
    print(f"Highest defined E code      : E{highest_defined}")
    assert range_top == highest_defined, f"none_reason range top E{range_top} != highest defined E{highest_defined}"


# 8. pattern_strategy_rules_v2_1.json covers exactly the defined patterns
def test_8_strategy_rules_cover_exactly_the_defined_patterns():
    standard_text = _standard_text()
    defined_patterns = _defined_pattern_names(standard_text)
    rules = _rules_json()
    rule_patterns = set(rules["strategy_by_pattern"].keys())
    print(f"\nDefined patterns (standard)      : {sorted(defined_patterns)}")
    print(f"Patterns covered (strategy rules): {sorted(rule_patterns)}")
    assert rule_patterns == defined_patterns, (
        f"pattern_strategy_rules_v2_1.json covers {sorted(rule_patterns)} "
        f"but the standard defines {sorted(defined_patterns)}"
    )


# 9. no E1-E7 body text contains "E8" (regression test -- do not weaken)
def test_9_no_e8_leakage_into_e1_through_e7_bodies():
    """E8 is the Step 4 default only. An exclusion evaluated at Step 2
    (E1-E7) must never assign or reference E8 -- that is the exact defect
    class that cost the previous full run."""
    standard_text = _standard_text()
    blocks = _exclusion_blocks(standard_text)

    for code in ("E1", "E2", "E3", "E4", "E5", "E6", "E7"):
        assert code in blocks, f"{code} has no defined block in the standard"
        mentions = _MENTION_RE.findall(blocks[code])
        print(f"\n{code} block mentions: {mentions}")
        assert "E8" not in mentions, f"{code}'s body text mentions E8, but E8 is a Step-4-only default"


# 10. the standard contains a rule governing secondary_patterns
def test_10_standard_has_a_secondary_patterns_rule():
    standard_text = _standard_text()
    assert '"secondary_patterns"' in standard_text, "OUTPUT section has no secondary_patterns field"
    rule_match = re.search(r"[Ss]econdary pattern", standard_text)
    assert rule_match, "no prose rule governing secondary patterns found in the standard"
    print(f"\nFound secondary-pattern rule text near: ...{standard_text[max(0, rule_match.start()-60):rule_match.start()+120]}...")


# 11. the prompt Step 2 parenthetical gloss has exactly 8 items (E1-E8):
# v2.1.9 restores E8 to Step 2, so the gloss count now equals the number of
# defined E codes (8), not 7 -- the expected consequence of the change under
# test, not a failure.
def test_11_step2_gloss_has_exactly_eight_items():
    prompt_text = _prompt_text()
    gloss_items = _step2_gloss_items(prompt_text)
    print(f"\nStep 2 gloss items: {gloss_items} (n={len(gloss_items)})")
    assert len(gloss_items) == 8, f"Step 2 gloss has {len(gloss_items)} items, expected exactly 8 (E1-E8): {gloss_items}"


# 12. all five prompt placeholders present
def test_12_all_five_prompt_placeholders_present():
    prompt_text = _prompt_text()
    required = ["{classification_standard}", "{firm_name}", "{business_description}", "{evidence_status}", "{website_text}"]
    present = {ph: (ph in prompt_text) for ph in required}
    print(f"\nPlaceholder presence: {present}")
    missing = [ph for ph, ok in present.items() if not ok]
    assert not missing, f"prompt is missing placeholders: {missing}"


# 13. {classification_standard} appears before {firm_name} (cache ordering)
def test_13_classification_standard_precedes_firm_name():
    prompt_text = _prompt_text()
    standard_idx = prompt_text.index("{classification_standard}")
    firm_idx = prompt_text.index("{firm_name}")
    print(f"\n{{classification_standard}} at {standard_idx}, {{firm_name}} at {firm_idx}")
    assert standard_idx < firm_idx, "{classification_standard} must precede {firm_name} for prefix caching"


# 14. shared terminology appears in both files (whitespace-normalised)
def test_14_shared_terminology_present_in_both_files():
    standard_norm = _normalize_whitespace(_standard_text())
    prompt_norm = _normalize_whitespace(_prompt_text())
    terms = ["materiality principle", "material recovery", "primary commercial activity"]

    for term in terms:
        in_standard = term in standard_norm
        in_prompt = term in prompt_norm
        print(f"\n'{term}': standard={in_standard}, prompt={in_prompt}")
        assert in_standard, f"'{term}' not found in the standard"
        assert in_prompt, f"'{term}' not found in the prompt"


# 15. the standard's "Version X" marker equals the prompt's "Instrument version X" marker
def test_15_version_markers_match_across_files():
    standard_text = _standard_text()
    prompt_text = _prompt_text()

    standard_m = _STANDARD_VERSION_RE.search(standard_text)
    prompt_m = _PROMPT_VERSION_RE.search(prompt_text)
    assert standard_m, "could not find 'Version X' marker in the standard"
    assert prompt_m, "could not find 'Instrument version X' marker in the prompt"

    standard_version = standard_m.group(1)
    prompt_version = prompt_m.group(1)
    print(f"\nStandard version: {standard_version}")
    print(f"Prompt version  : {prompt_version}")
    assert standard_version == prompt_version, (
        f"standard Version marker '{standard_version}' != prompt Instrument version marker '{prompt_version}'"
    )


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v", "-s"]))
