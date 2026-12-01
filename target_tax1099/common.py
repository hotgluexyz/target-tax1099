"""Shared constants and helpers."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

JSON_CONTENT_TYPE = "application/*+json"

DEFAULT_BASE_URL = "https://tax1099api.1099cloud.com/api/v1"
DEFAULT_PAYER_URL = "https://apipayer.1099cloud.com"
DEFAULT_NEC_URL = "https://apiformnec.1099cloud.com"
DEFAULT_MISC_URL = "https://apiformmisc.1099cloud.com"

SANDBOX_DOMAIN = "1099cloud.com"

# This target only imports drafts. Submit / transmit / e-file / email are refused.
FORBIDDEN_PATH_PARTS = ("submit", "payment", "transmit", "efile", "email", "irs")


def assert_sandbox_url(url: str) -> str:
    """Only https ``*.1099cloud.com`` hosts are allowed (the Tax1099 sandbox)."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not (host == SANDBOX_DOMAIN or host.endswith("." + SANDBOX_DOMAIN)):
        raise ValueError(f"Refusing non-sandbox Tax1099 host: {host or url}")
    return url


def assert_import_only(url: str) -> None:
    path = urlsplit(url).path.lower()
    if any(part in path for part in FORBIDDEN_PATH_PARTS):
        raise ValueError(f"Refusing to call a submit/payment/transmit endpoint: {path}")


def redact(message: str, config: dict) -> str:
    message = str(message)
    for key in ("password", "app_key", "session_id", "appKey"):
        secret = config.get(key)
        if secret:
            message = message.replace(str(secret), "[REDACTED]")
    # Strip JWTs that may appear in error bodies (never print tokens).
    message = re.sub(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[REDACTED_JWT]", message)
    message = re.sub(r"(Bearer)\s+\S+", r"\1 [REDACTED]", message, flags=re.I)
    return message
