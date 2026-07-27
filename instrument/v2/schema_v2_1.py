"""Schema validation for classification instrument v2.1 output.

This module is the single source of truth for the v2.1 output contract.
step3_classify.py imports parse_classification() and calls it on every raw
model response. Nothing in this module calls the network or reads files,
so its behaviour is fully determined by its inputs and its own hash.

Version: 2.1.8-draft
Companion instrument files:
    classification_standard_v2_1_8_draft.txt
    classify_prompt_v2_1_8_draft.txt
"""

import json
import re

SCHEMA_VERSION = "2.1.8-draft"

PATTERNS = frozenset([
    "REPAIR",
    "RESALE",
    "RESTORE",
    "RECYCLE",
    "CASCADE",
    "ORGANIC",
    "ACCESS",
    "DEMAT",
])

NONE_LABEL = "NONE"

NONE_REASONS = frozenset([
    "E1",  # credits
    "E2",  # commodity trading
    "E3",  # recycled-input manufacture
    "E4",  # compostable or recyclable products
    "E5",  # energy recovery
    "E6",  # single-user finance or lease
    "E7",  # waste services without recovery
    "E8",  # not circular
])

CONFIDENCE_LEVELS = frozenset(["high", "medium", "low"])

REQUIRED_KEYS = frozenset([
    "primary_pattern",
    "none_reason",
    "secondary_patterns",
    "confidence",
    "evidence_quotes",
    "reasoning",
])

FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def parse_classification(raw_text, firm_id):
    """Parse and validate one raw model response.

    Returns a dict:
        {
          "firm_id": firm_id,
          "valid": bool,
          "errors": [str, ...],   # empty when valid
          "data": dict or None,   # normalised record when valid
          "extra_keys": [str],    # keys present beyond the contract
        }

    The function never raises on bad model output. Every failure mode is
    recorded in errors so the pilot loop can count and inspect them.
    """
    result = {
        "firm_id": firm_id,
        "valid": False,
        "errors": [],
        "data": None,
        "extra_keys": [],
    }

    if raw_text is None or not str(raw_text).strip():
        result["errors"].append("empty response")
        return result

    cleaned = FENCE_RE.sub("", str(raw_text)).strip()

    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        result["errors"].append("json parse failure: %s" % exc)
        return result

    if not isinstance(obj, dict):
        result["errors"].append("top-level JSON is not an object")
        return result

    missing = sorted(REQUIRED_KEYS - set(obj.keys()))
    if missing:
        result["errors"].append("missing keys: %s" % ", ".join(missing))

    result["extra_keys"] = sorted(set(obj.keys()) - REQUIRED_KEYS)

    primary = obj.get("primary_pattern")
    if primary not in PATTERNS and primary != NONE_LABEL:
        result["errors"].append(
            "primary_pattern %r not in the eight patterns or NONE" % primary
        )

    none_reason = obj.get("none_reason")
    if primary == NONE_LABEL:
        if none_reason not in NONE_REASONS:
            result["errors"].append(
                "primary_pattern is NONE but none_reason %r is not E1..E8"
                % none_reason
            )
    else:
        if none_reason is not None:
            result["errors"].append(
                "none_reason must be null when primary_pattern is %r" % primary
            )

    secondary = obj.get("secondary_patterns")
    if not isinstance(secondary, list):
        result["errors"].append("secondary_patterns is not a list")
    else:
        bad = [s for s in secondary if s not in PATTERNS]
        if bad:
            result["errors"].append(
                "secondary_patterns contains invalid labels: %s"
                % ", ".join(repr(b) for b in bad)
            )
        if primary in PATTERNS and primary in secondary:
            result["errors"].append(
                "primary_pattern %r repeated in secondary_patterns" % primary
            )
        if len(secondary) != len(set(secondary)):
            result["errors"].append("secondary_patterns contains duplicates")

    confidence = obj.get("confidence")
    if confidence not in CONFIDENCE_LEVELS:
        result["errors"].append(
            "confidence %r not in high, medium, low" % confidence
        )

    quotes = obj.get("evidence_quotes")
    if not isinstance(quotes, list) or not quotes:
        result["errors"].append("evidence_quotes must be a non-empty list")
    elif not all(isinstance(q, str) and q.strip() for q in quotes):
        result["errors"].append(
            "evidence_quotes must contain only non-empty strings"
        )

    reasoning = obj.get("reasoning")
    if not isinstance(reasoning, str) or not reasoning.strip():
        result["errors"].append("reasoning must be a non-empty string")

    if result["errors"]:
        return result

    result["valid"] = True
    result["data"] = {
        "firm_id": firm_id,
        "schema_version": SCHEMA_VERSION,
        "primary_pattern": primary,
        "none_reason": none_reason,
        "secondary_patterns": list(secondary),
        "confidence": confidence,
        "evidence_quotes": [q.strip() for q in quotes],
        "reasoning": reasoning.strip(),
    }
    return result
