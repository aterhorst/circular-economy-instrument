"""Cross-reference integrity check for instrument v2.1.9's standard text.

No network access. Every boundary rule (B<n>) and exclusion code (E<n>)
mentioned in prose anywhere in the document -- "rule B7", "boundary rule
B7", "exclusion E3", "reason E8", or a bare "E3"/"B7" -- must resolve to a
rule or code actually defined elsewhere in the same document. This catches
the "see rule B7" dangling-reference class of problem before it ships.

Run with:  python3 -m pytest tests/test_standard_crossrefs.py -v
"""

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
INSTRUMENT_V2_DIR = REPO_ROOT / "instrument" / "v2"
STANDARD_PATH = INSTRUMENT_V2_DIR / "classification_standard_v2_1_9_draft.txt"

# Boundary rule definition lines look like: "B1. REPAIR versus RESTORE: ..."
# -- no leading whitespace, "B" + digits, a period.
_BOUNDARY_DEFINED_RE = re.compile(r"^(B\d+)\.", re.MULTILINE)

# Exclusion header lines look like: "  E1  CREDITS. The firm's business is..."
_EXCLUSION_DEFINED_RE = re.compile(r"^  (E\d+)  [A-Z][A-Z \-]*\.", re.MULTILINE)

# Every bare mention of a boundary rule or exclusion code anywhere in the
# document, including inside phrases like "rule B7", "boundary rule B7",
# "exclusion E3", "reason E8" -- the bare token pattern subsumes all of them.
_MENTION_RE = re.compile(r"\b([BE]\d+)\b")


def _standard_text() -> str:
    return STANDARD_PATH.read_text()


def _defined_sets(standard_text: str) -> tuple[set[str], set[str]]:
    defined_b = set(_BOUNDARY_DEFINED_RE.findall(standard_text))
    defined_e = set(_EXCLUSION_DEFINED_RE.findall(standard_text))
    return defined_b, defined_e


def _referenced_sets(standard_text: str) -> tuple[set[str], set[str]]:
    mentions = set(_MENTION_RE.findall(standard_text))
    referenced_b = {m for m in mentions if m.startswith("B")}
    referenced_e = {m for m in mentions if m.startswith("E")}
    return referenced_b, referenced_e


def test_every_referenced_boundary_rule_and_exclusion_code_is_defined():
    standard_text = _standard_text()

    defined_b, defined_e = _defined_sets(standard_text)
    referenced_b, referenced_e = _referenced_sets(standard_text)

    assert defined_b, "no boundary rules found -- BOUNDARY RULES header format changed?"
    assert defined_e, "no exclusion codes found -- NONE section header format changed?"

    print(f"\nDefined boundary rules   : {sorted(defined_b, key=lambda s: int(s[1:]))}")
    print(f"Referenced boundary rules: {sorted(referenced_b, key=lambda s: int(s[1:]))}")
    print(f"Defined exclusion codes   : {sorted(defined_e, key=lambda s: int(s[1:]))}")
    print(f"Referenced exclusion codes: {sorted(referenced_e, key=lambda s: int(s[1:]))}")

    dangling_b = referenced_b - defined_b
    dangling_e = referenced_e - defined_e

    assert not dangling_b, f"boundary rules referenced but never defined: {sorted(dangling_b)}"
    assert not dangling_e, f"exclusion codes referenced but never defined: {sorted(dangling_e)}"


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v", "-s"]))
