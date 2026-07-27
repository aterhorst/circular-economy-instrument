"""Run manifest utilities: config loading, hashing, manifest writing.

Every pipeline run writes a manifest to output/run_manifest_<ts>.json that
records: timestamp, config version, config hash, file hashes of all pipeline
scripts, package versions, and firm counts at each pipeline gate.
"""

import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PIPELINE_DIR = Path(__file__).parent
CONFIG_PATH = PIPELINE_DIR / "configs" / "pipeline_config.json"

PIPELINE_SCRIPTS = [
    "step1_select.py",
    "step2_scrape.py",
    "step3_classify.py",
]

# Classification instrument files: hashed into the manifest and the run hash,
# so any edit to the standard or the prompt changes the run identity.
# script_hash() resolves paths relative to PIPELINE_DIR, so the ".."
# traversal reaches instrument/v2/ at the repo root without needing a
# second hashing scheme.
INSTRUMENT_FILES = [
    "../instrument/v2/classification_standard_v2_1_9_draft.txt",
    "../instrument/v2/classify_prompt_v2_1_9_draft.txt",
]

PACKAGES_TO_VERSION = [
    "openai", "trafilatura",
    "requests", "beautifulsoup4", "tenacity", "openpyxl",
]


# ── config loading ──────────────────────────────────────────────────────────────

_config_cache: dict | None = None

def load_config() -> dict:
    global _config_cache
    if _config_cache is None:
        if not CONFIG_PATH.exists():
            print(f"ERROR: Config file not found: {CONFIG_PATH}")
            print(f"       Expected at: {CONFIG_PATH.resolve()}")
            sys.exit(1)
        try:
            with open(CONFIG_PATH) as f:
                _config_cache = json.load(f)
        except json.JSONDecodeError as e:
            print(f"ERROR: Invalid JSON in {CONFIG_PATH}: {e}")
            sys.exit(1)
    return _config_cache


def config_hash() -> str:
    """SHA-256 of the config JSON file (canonical: sorted keys, no whitespace)."""
    cfg = load_config()
    canonical = json.dumps(cfg, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def script_hash(script_name: str) -> str:
    path = PIPELINE_DIR / script_name
    if not path.exists():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_hash() -> str:
    """Combined hash covering the config, all pipeline scripts, and the
    classification instrument files (standard + prompt)."""
    parts = (
        [config_hash()]
        + [script_hash(s) for s in PIPELINE_SCRIPTS]
        + [script_hash(s) for s in INSTRUMENT_FILES]
    )
    combined = "|".join(parts)
    return hashlib.sha256(combined.encode()).hexdigest()[:16]


# ── package versions ────────────────────────────────────────────────────────────

def package_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for pkg in PACKAGES_TO_VERSION:
        try:
            result = subprocess.run(
                [sys.executable, "-m", "pip", "show", pkg],
                capture_output=True, text=True, timeout=10,
            )
            for line in result.stdout.splitlines():
                if line.startswith("Version:"):
                    versions[pkg] = line.split(":", 1)[1].strip()
                    break
            else:
                versions[pkg] = "not installed"
        except Exception:
            versions[pkg] = "unknown"
    return versions


# ── manifest ────────────────────────────────────────────────────────────────────

def write_manifest(output_dir: str, gate_counts: dict) -> str:
    """Write a run manifest JSON and return its path."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cfg = load_config()

    manifest = {
        "run_id": run_hash(),
        "timestamp_utc": ts,
        "config_version": cfg.get("_version", "unknown"),
        "config_hash": config_hash(),
        "script_hashes": {s: script_hash(s) for s in PIPELINE_SCRIPTS},
        "instrument_hashes": {s: script_hash(s) for s in INSTRUMENT_FILES},
        "model_primary": cfg["model"]["primary"],
        "model_secondary": cfg["model"].get("secondary"),
        "api_version": cfg["model"]["api_version"],
        "temperature": cfg["model"]["temperature"],
        "python_version": sys.version,
        "package_versions": package_versions(),
        "gate_counts": gate_counts,
    }

    os.makedirs(output_dir, exist_ok=True)
    path = os.path.join(output_dir, f"run_manifest_{ts}.json")
    with open(path, "w") as f:
        json.dump(manifest, f, indent=2)
    return path

