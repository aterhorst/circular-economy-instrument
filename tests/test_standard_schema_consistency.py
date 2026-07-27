"""Standard-versus-schema consistency checks for instrument v2.1.9.

No network access, no AzureOpenAI client. Parses
instrument/v2/classification_standard_v2_1_9_draft.txt directly and checks
it against instrument/v2/schema_v2_1.py's contract, so a change to either
side that the other doesn't follow fails loudly instead of silently
rejecting every real classification.

Run with:  python3 -m pytest tests/test_standard_schema_consistency.py -v
"""

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
INSTRUMENT_V2_DIR = REPO_ROOT / "instrument" / "v2"
STANDARD_PATH = INSTRUMENT_V2_DIR / "classification_standard_v2_1_9_draft.txt"

sys.path.insert(0, str(INSTRUMENT_V2_DIR))

from schema_v2_1 import NONE_REASONS, REQUIRED_KEYS  # noqa: E402

# Exclusion header lines look like: "  E1  CREDITS. The firm's business is..."
# -- two-space indent, "E" + digits, two spaces, an uppercase name.
_EXCLUSION_HEADER_RE = re.compile(r"^  (E\d+)  [A-Z][A-Z \-]*\.", re.MULTILINE)


def _standard_text() -> str:
    return STANDARD_PATH.read_text()


def _defined_exclusion_codes(standard_text: str) -> set[str]:
    return set(_EXCLUSION_HEADER_RE.findall(standard_text))


def test_standard_exclusion_codes_match_schema_none_reasons():
    """Task 3B: the exclusion code set defined in the standard's NONE section
    must equal schema_v2_1.NONE_REASONS exactly -- not a subset. This is the
    test whose absence let E1..E9 drift against a revised E1..E8 standard."""
    defined = _defined_exclusion_codes(_standard_text())
    assert defined, "no exclusion codes found in the standard -- header pattern changed?"
    assert defined == set(NONE_REASONS), (
        f"standard defines {sorted(defined)} but schema_v2_1.NONE_REASONS is "
        f"{sorted(NONE_REASONS)}"
    )


def test_standard_output_fields_match_schema_required_keys():
    """Task 3C (regression test for the 2026-07-21 field-name defect: the
    standard's OUTPUT JSON spec named its rationale field "justification"
    while schema_v2_1.REQUIRED_KEYS required "reasoning" -- a silent
    mismatch that would have caused 100% rejects on any real run). Extracts
    the field names straight out of the standard's OUTPUT section, rather
    than hard-coding an expected set here, so this class of drift is caught
    regardless of which side (standard or schema) changes next."""
    standard_text = _standard_text()

    idx = standard_text.index("\nOUTPUT\n")
    output_section = standard_text[idx:]
    brace_start = output_section.index("{")
    brace_end = output_section.index("\n}", brace_start) + len("\n}")
    json_block = output_section[brace_start:brace_end]

    field_names = re.findall(r'^\s*"(\w+)":', json_block, re.MULTILINE)
    assert field_names, "no JSON field names found in the standard's OUTPUT section"
    assert set(field_names) == set(REQUIRED_KEYS), (
        f"standard OUTPUT fields {sorted(field_names)} != "
        f"schema_v2_1.REQUIRED_KEYS {sorted(REQUIRED_KEYS)}"
    )


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v"]))
