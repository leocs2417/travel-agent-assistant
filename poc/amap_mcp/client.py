"""Connect to the official Amap Streamable HTTP endpoint."""
import logging
import os
from pathlib import Path
from urllib.parse import urlencode

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


def endpoint():
    load_dotenv(ROOT / ".env")
    key = os.environ.get("AMAP_WEB_SERVICE_KEY", "").strip()
    if not key:
        raise ValueError("AMAP_WEB_SERVICE_KEY is missing")
    return "https://mcp.amap.com/mcp?" + urlencode({"key": key})


# Transport diagnostics can embed the authenticated request URL.
logging.disable(logging.CRITICAL)
