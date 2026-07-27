"""Offline smoke tests for the instrument v2.1 draft: schema validation,
prompt assembly, and the v2 code path in step3_classify.py.

No network access, no AzureOpenAI client, no real classification run. Every
test either calls parse_classification() directly, formats a prompt string
locally, or drives step3_classify.run_v2() with a stub model_call.

Run with:  python3 -m pytest tests/test_schema_v2_1.py -v
"""

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
PIPELINE_DIR = REPO_ROOT / "pipeline"
INSTRUMENT_V2_DIR = REPO_ROOT / "instrument" / "v2"

sys.path.insert(0, str(PIPELINE_DIR))
sys.path.insert(0, str(INSTRUMENT_V2_DIR))

from schema_v2_1 import parse_classification  # noqa: E402
import step3_classify as s3  # noqa: E402  (imports config.py; requires AZURE_OPENAI_KEY to be *set*, not called)


# ── helpers ──────────────────────────────────────────────────────────────────

def _valid_payload(**overrides) -> dict:
    payload = {
        "primary_pattern": "RECYCLE",
        "none_reason": None,
        "secondary_patterns": [],
        "confidence": "high",
        "evidence_quotes": ["processes scrap metal into secondary raw material"],
        "reasoning": "Core business is reprocessing scrap metal into secondary material.",
    }
    payload.update(overrides)
    return payload


# ── Task 3.1: parse_classification() cases ──────────────────────────────────

def test_valid_response_passes():
    result = parse_classification(json.dumps(_valid_payload()), "firm-1")
    assert result["valid"] is True, result["errors"]
    assert result["errors"] == []
    assert result["data"]["primary_pattern"] == "RECYCLE"
    assert result["data"]["firm_id"] == "firm-1"


def test_markdown_fenced_valid_response_passes():
    fenced = "```json\n" + json.dumps(_valid_payload()) + "\n```"
    result = parse_classification(fenced, "firm-2")
    assert result["valid"] is True, result["errors"]
    assert result["data"]["primary_pattern"] == "RECYCLE"


def test_none_without_none_reason_fails():
    payload = _valid_payload(primary_pattern="NONE", none_reason=None)
    result = parse_classification(json.dumps(payload), "firm-3")
    assert result["valid"] is False
    assert any("none_reason" in e for e in result["errors"])


def test_old_r_label_as_primary_pattern_fails():
    payload = _valid_payload(primary_pattern="R8")
    result = parse_classification(json.dumps(payload), "firm-4")
    assert result["valid"] is False
    assert any("primary_pattern" in e for e in result["errors"])


def test_empty_evidence_quotes_fails():
    payload = _valid_payload(evidence_quotes=[])
    result = parse_classification(json.dumps(payload), "firm-5")
    assert result["valid"] is False
    assert any("evidence_quotes" in e for e in result["errors"])


def test_never_raises_on_garbage_input():
    for bad in (None, "", "not json at all", "[]", "42", '{"only_one_key": true}'):
        result = parse_classification(bad, "firm-garbage")
        assert result["valid"] is False
        assert result["errors"]


# ── Task 3.2: prompt assembly, all five placeholders, right instrument ─────

def test_prompt_template_fills_all_placeholders_and_loads_v2_1():
    instrument = s3._load_instrument_v2()
    standard_text = instrument["standard"]
    prompt_template = instrument["prompt"]

    dummy_firm_name = "MARKER_FIRM_NAME_Dummy Test Firm Pty Ltd"
    dummy_description = "MARKER_BUSINESS_DESCRIPTION_dummy description text"
    dummy_evidence_status = "MARKER_EVIDENCE_STATUS_verified"
    dummy_website_text = "MARKER_WEBSITE_TEXT_dummy scraped content"

    formatted = prompt_template.format(
        classification_standard=standard_text,
        firm_name=dummy_firm_name,
        business_description=dummy_description,
        evidence_status=dummy_evidence_status,
        website_text=dummy_website_text,
    )

    # All five placeholders were actually substituted (not just non-crashing).
    for marker in (dummy_firm_name, dummy_description, dummy_evidence_status, dummy_website_text):
        assert marker in formatted, f"placeholder not filled: {marker!r} missing from formatted prompt"

    # Catches loading the wrong instrument version (e.g. the frozen v1
    # standard, which has no DEMAT/CASCADE/ACCESS patterns and no B7 rule).
    for token in ("DEMAT", "E8", "B7"):
        assert token in formatted, f"expected token {token!r} not found — wrong instrument version loaded?"


def test_build_prompt_v2_end_to_end_for_a_real_shaped_company():
    company = {
        "name": "Test Firm Pty Ltd",
        "description": "A firm that repairs consumer electronics.",
        "scrape": {"text": "Test Firm Pty Ltd repairs consumer electronics for customers Australia-wide."},
    }
    prompt, evidence_status = s3._build_prompt_v2(company)
    assert evidence_status == "verified"
    assert "Test Firm Pty Ltd" in prompt
    assert "repairs consumer electronics" in prompt


# ── Task 3.3: dry-run v2 code path, dummy records, stubbed API response ────

def test_run_v2_dry_run_path_valid_and_rejected():
    """Drives step3_classify.run_v2() — the v2 code path — against three
    dummy evidence records with a stubbed API response (no network, no
    AzureOpenAI client). Confirms valid responses land in the results list
    and a deliberately malformed response (an old v1 R-label) lands in the
    rejects list, per Task 3.3."""
    companies = s3._DRY_RUN_COMPANIES
    assert len(companies) >= 2

    results, rejects = s3.run_v2(companies, s3._dry_run_stub_model_call)

    assert len(results) == 2, f"expected 2 valid records, got {len(results)}: {results}"
    assert len(rejects) == 1, f"expected 1 reject, got {len(rejects)}: {rejects}"

    valid_ids = {r["firm_id"] for r in results}
    assert valid_ids == {"DRYRUN-1", "DRYRUN-2"}
    for r in results:
        assert set(("firm_id", "firm_name", "evidence_status", "primary_pattern",
                     "confidence", "evidence_quotes", "reasoning")).issubset(r.keys())

    reject = rejects[0]
    assert reject["firm_id"] == "DRYRUN-3"
    assert reject["valid"] is False
    assert reject["data"] is None
    assert any("primary_pattern" in e for e in reject["errors"])


def test_run_v2_never_crashes_on_a_model_call_exception():
    """A model_call that raises must not crash the batch: the offending firm
    is recorded as a reject and the loop continues."""
    companies = [
        {"entity_id": "OK-1", "name": "Fine Firm", "description": "", "scrape": {"text": ""}},
        {"entity_id": "BOOM", "name": "Broken Firm", "description": "", "scrape": {"text": ""}},
        {"entity_id": "OK-2", "name": "Another Fine Firm", "description": "", "scrape": {"text": ""}},
    ]

    def flaky_model_call(company, prompt):
        if company["entity_id"] == "BOOM":
            raise RuntimeError("simulated API failure")
        return json.dumps(_valid_payload())

    results, rejects = s3.run_v2(companies, flaky_model_call)

    assert len(results) == 2
    assert len(rejects) == 1
    assert rejects[0]["firm_id"] == "BOOM"
    assert "unhandled exception" in rejects[0]["errors"][0]


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v"]))
