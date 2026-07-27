"""Step 3: Authoritative classification using description + scraped website text.

Classifies against the business-model-pattern instrument v2.1.9-draft, loaded
from instrument/v2/classification_standard_v2_1_9_draft.txt and
instrument/v2/classify_prompt_v2_1_9_draft.txt. Responses are validated by
instrument.v2.schema_v2_1.parse_classification(); invalid responses are never
dropped and never crash the run — they are written to a
step3_rejects_v2_<ts>.jsonl file instead. Supports --dry-run, which uses a
small built-in set of dummy firms and a stub model call: no AzureOpenAI
client is constructed and no network call is made.

Input : output/step2_scraped.json
Output: output/step3_classified_v2_<ts>.json
        output/step3_rejects_v2_<ts>.jsonl
"""

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from openai import AzureOpenAI, RateLimitError, APITimeoutError, APIConnectionError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

sys.path.insert(0, str(Path(__file__).parent))
from config import (
    AZURE_ENDPOINT, AZURE_KEY, AZURE_DEPLOYMENT, AZURE_API_VERSION, OUTPUT_DIR,
)
from run_manifest import load_config

# ── constants and config ─────────────────────────────────────────────────────

_cfg = load_config()
DESC_CHARS   = _cfg["pipeline"]["classify_desc_chars"]
SCRAPE_CHARS = _cfg["pipeline"]["classify_scrape_chars"]
TEMPERATURE  = _cfg["model"]["temperature"]

# Tokens too generic to identify a firm within scraped text.
_GENERIC_NAME_TOKENS = {
    "pty", "ltd", "limited", "the", "group", "australia", "australian", "australasia",
    "co", "company", "holdings", "holding", "services", "service", "and", "of", "for",
    "as", "its", "trust", "trustee", "nominees", "investments", "enterprises",
    "international", "asx", "inc", "corp", "corporation", "solutions", "systems",
    "industries", "technologies", "technology",
}

# ── helpers ──────────────────────────────────────────────────────────────────

def _fmt_safe(s: str) -> str:
    """Escape braces in user-supplied strings before .format() substitution."""
    return s.replace("{", "{{").replace("}", "}}")


def _company_key(company: dict) -> str:
    """Stable deduplication key: entity_id when non-blank, else website/name."""
    eid = (company.get("entity_id") or "").strip()
    return eid if eid else company.get("website", company.get("name", ""))


def _evidence_mismatch(company: dict) -> bool:
    """True when no distinctive token of the firm name appears in the scraped
    text — the scrape is then not evidence about the firm (wrong site, parked
    domain, redirect) and classification falls back to the description."""
    text = (company.get("scrape", {}).get("text") or "").lower()
    if not text.strip():
        return False
    tokens = re.findall(r"[a-z0-9]+", company.get("name", "").lower())
    distinctive = [
        t for t in tokens
        if t not in _GENERIC_NAME_TOKENS
        and (len(t) >= 3 or any(ch.isdigit() for ch in t))
    ]
    if not distinctive:
        return False
    return not any(t in text for t in distinctive)


# ── instrument v2.1-draft ────────────────────────────────────────────────────
#
# Import path: instrument/v2/ has no __init__.py (the repo has no package
# structure anywhere — pipeline/config.py is imported the same flat way via
# sys.path insertion), so this uses a sys.path insertion of instrument/v2/
# itself and a flat `from schema_v2_1 import ...`, rather than copying
# schema_v2_1.py into pipeline/ or introducing a package layout the rest of
# the repo doesn't have. This avoids a second copy of the file drifting out
# of sync with its checked hash.

_v2_instrument_cache: dict | None = None


def _load_instrument_v2() -> dict:
    """Load and cache the v2.1 standard, prompt template, and schema
    validator. Only ever called from the v2 code path."""
    global _v2_instrument_cache
    if _v2_instrument_cache is None:
        v2_dir = Path(__file__).parent.parent / "instrument" / "v2"
        standard_path = v2_dir / "classification_standard_v2_1_9_draft.txt"
        prompt_path = v2_dir / "classify_prompt_v2_1_9_draft.txt"
        if str(v2_dir) not in sys.path:
            sys.path.insert(0, str(v2_dir))
        from schema_v2_1 import parse_classification, SCHEMA_VERSION  # noqa: E402

        standard_text = standard_path.read_text()
        prompt_text = prompt_path.read_text()
        _v2_instrument_cache = {
            "standard": standard_text,
            "prompt": prompt_text,
            "standard_sha256": hashlib.sha256(standard_text.encode()).hexdigest(),
            "prompt_sha256": hashlib.sha256(prompt_text.encode()).hexdigest(),
            "parse_classification": parse_classification,
            "schema_version": SCHEMA_VERSION,
        }
    return _v2_instrument_cache


def _build_prompt_v2(company: dict) -> tuple[str, str]:
    """Build the v2.1 prompt for one company. Returns (prompt, evidence_status).

    evidence_status is three-valued, using the _evidence_mismatch() helper
    below, per the v2.1 standard's evidence rule V2 ("absent or marked
    unverified"): absent (no scrape at all), unverified (scrape present but
    doesn't mention the firm — wrong site / parked domain / redirect), or
    verified (scrape present and mentions the firm).
    """
    instrument = _load_instrument_v2()
    scrape_text = company.get("scrape", {}).get("text", "") or ""
    if not scrape_text.strip():
        evidence_status = "absent"
        website_text = "(no website content scraped)"
    elif _evidence_mismatch(company):
        evidence_status = "unverified"
        website_text = "Website text unavailable, classify from the description only."
    else:
        evidence_status = "verified"
        website_text = scrape_text[:SCRAPE_CHARS]

    prompt = instrument["prompt"].format(
        classification_standard=instrument["standard"],
        firm_name=_fmt_safe(company.get("name", "Unknown")),
        business_description=_fmt_safe(company.get("description", "")[:DESC_CHARS]),
        evidence_status=evidence_status,
        website_text=_fmt_safe(website_text),
    )
    return prompt, evidence_status


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=30),
    retry=retry_if_exception_type((RateLimitError, APITimeoutError, APIConnectionError)),
)
def _call_model_v2_raw(client: AzureOpenAI, prompt: str, deployment: str) -> str:
    """Real network call for instrument v2. Takes an already-built prompt
    (built once, by classify_company_v2) rather than a company dict, so the
    prompt is never assembled twice per firm. Returns the raw response text,
    UNPARSED — parse_classification() does all parsing and validation.
    Forces JSON mode via response_format; the schema validator's markdown-
    fence stripping stays in place as defence in depth (and is what the
    --dry-run stub's fenced example response exercises) for the cases where
    the model wraps the JSON in a fence despite the constraint."""
    resp = client.chat.completions.create(
        model=deployment,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=TEMPERATURE,
    )
    return resp.choices[0].message.content


def classify_company_v2(company: dict, model_call) -> tuple[dict | None, dict | None]:
    """Classify one firm under instrument v2.

    model_call: Callable[[dict, str], str] — given the company dict and the
    already-built prompt, returns the raw model response text. Real runs
    pass a closure over an AzureOpenAI client that uses the prompt and
    ignores the company; --dry-run and tests pass a stub that looks the
    company up by entity_id and ignores the prompt. Either way the prompt is
    built exactly once per firm, here.

    Returns (record, reject): exactly one of the two is not None. A record
    carries firm_id, firm_name, evidence_status, and the validated v2.1
    schema fields (result["data"]).  A reject is the entire
    parse_classification() result dict, unmodified, so nothing about why it
    failed is lost.
    """
    instrument = _load_instrument_v2()
    firm_id = _company_key(company)
    prompt, evidence_status = _build_prompt_v2(company)
    raw_text = model_call(company, prompt)
    result = instrument["parse_classification"](raw_text, firm_id)
    if result["valid"]:
        record = {
            "firm_id": firm_id,
            "firm_name": company.get("name", ""),
            "evidence_status": evidence_status,
            **result["data"],
        }
        return record, None
    return None, result


def run_v2(companies: list[dict], model_call) -> tuple[list[dict], list[dict]]:
    """Drive the v2 classification loop over `companies`.

    No client construction and no network code lives in this function —
    model_call owns that — so this is the function offline tests exercise
    directly with a stub. Never raises on a bad model response or an
    unexpected exception while classifying one firm: both are recorded in
    `rejects` and the loop continues, per the "never crash, never silently
    drop" requirement.
    """
    results: list[dict] = []
    rejects: list[dict] = []
    for company in companies:
        try:
            record, reject = classify_company_v2(company, model_call)
        except Exception as exc:
            rejects.append({
                "firm_id": _company_key(company),
                "valid": False,
                "errors": [f"unhandled exception: {exc!r}"],
                "data": None,
                "extra_keys": [],
            })
            continue
        if record is not None:
            results.append(record)
        if reject is not None:
            rejects.append(reject)
    return results, rejects


# Built-in dummy firms + stub model responses for `--dry-run`. Three firms:
# one plain-JSON valid response, one markdown-fenced valid response
# (exercises schema_v2_1's fence-stripping), one deliberately malformed
# response carrying an invalid pattern label instead of a v2.1 pattern
# (exercises the rejects path).
_DRY_RUN_COMPANIES = [
    {
        "entity_id": "DRYRUN-1",
        "name": "Example Metal Recyclers Pty Ltd",
        "description": "Collects and processes scrap metal for resale as secondary raw material.",
        "scrape": {"text": "Example Metal Recyclers processes scrap metal into secondary raw material for manufacturers."},
    },
    {
        "entity_id": "DRYRUN-2",
        "name": "Example Tool Hire Pty Ltd",
        "description": "Hires out tools and equipment to tradespeople.",
        "scrape": {"text": ""},
    },
    {
        "entity_id": "DRYRUN-3",
        "name": "Example Consulting Pty Ltd",
        "description": "Provides sustainability consulting services.",
        "scrape": {"text": "Example Consulting Pty Ltd advises clients on ESG strategy."},
    },
]


def _dry_run_stub_model_call(company: dict, prompt: str) -> str:
    """No-network stand-in used only by --dry-run. Ignores the built prompt
    and looks the canned response up by entity_id. Never called from the
    real (non-dry-run) path."""
    responses = {
        "DRYRUN-1": json.dumps({
            "primary_pattern": "RECYCLE", "none_reason": None,
            "secondary_patterns": [], "confidence": "high",
            "evidence_quotes": ["processes scrap metal into secondary raw material"],
            "reasoning": "Core business is reprocessing scrap metal into secondary material.",
        }),
        "DRYRUN-2": "```json\n" + json.dumps({
            "primary_pattern": "ACCESS", "none_reason": None,
            "secondary_patterns": [], "confidence": "medium",
            "evidence_quotes": ["Hires out tools and equipment"],
            "reasoning": "Pools tools for successive hire to many users.",
        }) + "\n```",
        "DRYRUN-3": json.dumps({
            "primary_pattern": "R8",  # deliberately malformed: not a valid v2.1 pattern label
            "none_reason": None,
            "secondary_patterns": [], "confidence": "high",
            "evidence_quotes": ["advises clients on ESG strategy"],
            "reasoning": "Old-instrument label used by mistake.",
        }),
    }
    return responses[company["entity_id"]]


def main_v2(dry_run: bool = False, subset_keys: set[str] | None = None) -> None:
    """CLI entry point. Never reads AZURE_KEY, never constructs an
    AzureOpenAI client, and never calls the network when dry_run is True."""
    instrument = _load_instrument_v2()
    ts_run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    tag = "_dryrun" if dry_run else ""
    out_path = os.path.join(OUTPUT_DIR, f"step3_classified_v2{tag}_{ts_run}.json")
    rejects_path = os.path.join(OUTPUT_DIR, f"step3_rejects_v2{tag}_{ts_run}.jsonl")

    print(f"Instrument version      : v2.1-draft (schema {instrument['schema_version']})")
    print(f"v2 standard sha256      : {instrument['standard_sha256']}")
    print(f"v2 prompt sha256        : {instrument['prompt_sha256']}")

    if dry_run:
        companies = _DRY_RUN_COMPANIES
        model_call = _dry_run_stub_model_call
        print(f"Dry-run mode            : {len(companies)} built-in dummy firms, no network, no API client created")
    else:
        in_path = os.path.join(OUTPUT_DIR, "step2_scraped.json")
        if not os.path.exists(in_path):
            print(f"ERROR: {in_path} not found. Run step 2 first.")
            sys.exit(1)
        with open(in_path) as f:
            companies = json.load(f)
        companies = [c for c in companies if (c.get("scrape", {}).get("text") or "").strip()]
        if subset_keys is not None:
            companies = [c for c in companies if _company_key(c) in subset_keys]

        client = AzureOpenAI(
            azure_endpoint=AZURE_ENDPOINT, api_key=AZURE_KEY, api_version=AZURE_API_VERSION,
        )
        model_call = lambda company, prompt: _call_model_v2_raw(client, prompt, AZURE_DEPLOYMENT)  # noqa: E731

    results, rejects = run_v2(companies, model_call)

    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)
    with open(rejects_path, "w") as f:
        for r in rejects:
            f.write(json.dumps(r) + "\n")

    print(f"\nValid                   : {len(results)}")
    print(f"Rejected                : {len(rejects)}")
    print(f"Output                  : {out_path}")
    print(f"Rejects                 : {rejects_path}")


def main():
    # Optional: --subset <path> restricts the run to the firm keys listed in
    # that file (stability tests).
    subset_keys: set[str] | None = None
    if "--subset" in sys.argv:
        subset_path = sys.argv[sys.argv.index("--subset") + 1]
        with open(subset_path) as f:
            subset_keys = {firm["key"] for firm in json.load(f)["firms"]}
        print(f"Subset mode           : {subset_path} ({len(subset_keys)} keys)")

    dry_run = "--dry-run" in sys.argv
    main_v2(dry_run=dry_run, subset_keys=subset_keys)


if __name__ == "__main__":
    main()
