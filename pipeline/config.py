"""Central configuration: repository-relative paths and secrets.

This is a redacted copy for the public archive: the real Azure OpenAI
endpoint and deployment naming used in the original study have been
replaced with environment-variable placeholders. Nothing in this archive
can be run against real data without supplying your own Azure OpenAI
endpoint and key, and without the source firm dataset (see README.md —
the firm-level dataset is licensed from S&P Capital IQ Pro and is not
included here).

All tunable parameters (model names, thresholds, scraping settings) live
in configs/pipeline_config.json and are loaded via
run_manifest.load_config().  This file handles only the things that
differ per machine and must not be committed to the config.
"""

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# ── Paths (repository-relative) ─────────────────────────────────────────────────
# In the original study this pointed at the licensed S&P Capital IQ Pro firm
# list. Not included in this archive — see README.md.

DATA_PATH  = str(REPO_ROOT / "data" / "source" / "firm_list.xlsx")
DATA_SHEET = "Companies"
DATA_HEADER_ROW = 4   # 0-based row index of the header row in the sheet
OUTPUT_DIR = str(REPO_ROOT / "output")

# ── Secrets (environment variables only — never hard-coded) ────────────────────

AZURE_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
AZURE_KEY      = os.getenv("AZURE_OPENAI_KEY")
if not AZURE_KEY:
    print("ERROR: AZURE_OPENAI_KEY environment variable is not set.")
    print("       Classification (step3) will fail with an authentication error.")
    print("       Fix: export AZURE_OPENAI_KEY='your-azure-openai-key'")
    sys.exit(1)

# ── Column indices (0-based tuple positions from openpyxl iter_rows) ───────────

COL_NAME            = 1
COL_ENTITY_ID       = 2
COL_DESCRIPTION     = 3
COL_YEAR            = 4
COL_REGION          = 5
COL_COUNTRY         = 6
COL_WEBSITE         = 9
COL_GICS_SECTOR     = 10
COL_GICS_INDUSTRY   = 12
COL_GICS_SUBINDUSTRY = 13
COL_TOPIC_TAGS      = 19
COL_COMPANY_TYPE    = 21
COL_COMPANY_STATUS  = 22

# ── Convenience: load versioned config and expose the most-used fields ──────────

from run_manifest import load_config as _load_config

_cfg = _load_config()

AZURE_DEPLOYMENT           = _cfg["model"]["primary"]
AZURE_SECONDARY_DEPLOYMENT = _cfg["model"].get("secondary")
AZURE_API_VERSION          = _cfg["model"]["api_version"]

MAX_TEXT_CHARS   = _cfg["pipeline"]["max_text_chars"]
SCRAPE_DELAY     = _cfg["pipeline"]["scrape_delay_s"]
REQUEST_TIMEOUT  = _cfg["pipeline"]["request_timeout_s"]
