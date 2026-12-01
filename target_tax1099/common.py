"""Shared constants and helpers."""

from __future__ import annotations

from urllib.parse import urlsplit

JSON_CONTENT_TYPE = "application/*+json"

DEFAULT_BASE_URL = "https://tax1099api.1099cloud.com/api/v1"
DEFAULT_PAYER_URL = "https://apipayer.1099cloud.com"
DEFAULT_NEC_URL = "https://apiformnec.1099cloud.com"
DEFAULT_MISC_URL = "https://apiformmisc.1099cloud.com"

SANDBOX_DOMAIN = "1099cloud.com"

# This target only imports drafts. Anything that files, pays or transmits is refused.
FORBIDDEN_PATH_PARTS = ("submit", "payment", "transmit", "efile", "irs")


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
    for key in ("password", "app_key", "session_id"):
        secret = config.get(key)
        if secret:
            message = str(message).replace(str(secret), "[REDACTED]")
    return str(message)
