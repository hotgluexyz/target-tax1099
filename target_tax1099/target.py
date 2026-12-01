"""Tax1099 target class."""

from __future__ import annotations

from hotglue_singer_sdk import typing as th
from hotglue_singer_sdk.target_sdk.target import TargetHotglue

from target_tax1099.auth import Tax1099Authenticator
from target_tax1099.common import DEFAULT_BASE_URL, assert_sandbox_url
from target_tax1099.sinks import Form1099MISCSink, Form1099NECSink, PayerSink


class TargetTax1099(TargetHotglue):
    """Imports payers and draft 1099-NEC / 1099-MISC forms into the Tax1099 sandbox."""

    name = "target-tax1099"
    SINK_TYPES = [PayerSink, Form1099NECSink, Form1099MISCSink]
    # Tax1099 rate limits aggressively (429); keep requests sequential.
    MAX_PARALLELISM = 1

    config_jsonschema = th.PropertiesList(
        th.Property("username", th.StringType, description="Tax1099 login (e-mail)"),
        th.Property("login", th.StringType, description="Alias for username"),
        th.Property("password", th.StringType, description="Tax1099 password"),
        th.Property("app_key", th.StringType, description="Tax1099 API appKey"),
        th.Property(
            "base_url",
            th.StringType,
            default=DEFAULT_BASE_URL,
            description="Login API base URL (sandbox by default)",
        ),
        th.Property(
            "environment",
            th.StringType,
            default="sandbox",
            description="Only 'sandbox' is supported",
        ),
        th.Property("payer_base_url", th.StringType, description="Override Payer API host"),
        th.Property("nec_base_url", th.StringType, description="Override Form1099NEC API host"),
        th.Property("misc_base_url", th.StringType, description="Override Form1099MISC API host"),
    ).to_dict()
    config_jsonschema["anyOf"] = [
        {"required": ["username", "password", "app_key"]},
        {"required": ["login", "password", "app_key"]},
    ]

    _authenticator: Tax1099Authenticator | None = None

    def get_authenticator(self) -> Tax1099Authenticator:
        """One authenticator (and one login) shared by every sink."""
        if self._authenticator is None:
            if self._config.get("environment", "sandbox") != "sandbox":
                raise ValueError("Only environment=sandbox is supported")
            base = (self._config.get("base_url") or DEFAULT_BASE_URL).rstrip("/")
            self._authenticator = Tax1099Authenticator(self, assert_sandbox_url(f"{base}/login"))
        return self._authenticator

    def listen(self, file_input=None):
        """Run the target, then print how many Tax1099 logins this process performed."""
        try:
            return super().listen(file_input)
        finally:
            attempts = self._authenticator.login_attempts if self._authenticator else 0
            # Required operator check: must be exactly 1 on a successful authenticated run.
            # Print to stderr so Singer state on stdout stays pure JSON.
            print(f"tax1099 logins this run: {attempts}", flush=True, file=__import__("sys").stderr)


if __name__ == "__main__":
    TargetTax1099.cli()
