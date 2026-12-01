"""HTTP plumbing shared by the Tax1099 sinks."""

from __future__ import annotations

import json
from typing import Any

import requests
from hotglue_singer_sdk.exceptions import FatalAPIError
from hotglue_singer_sdk.target_sdk.client import HotglueSink
from hotglue_singer_sdk.target_sdk.common import HGJSONEncoder

from target_tax1099.common import (
    JSON_CONTENT_TYPE,
    assert_import_only,
    assert_sandbox_url,
    redact,
)


def envelope_errors(body: Any) -> list[str]:
    """Collect error messages from a Tax1099 response envelope.

    Responses look like ``{"result": ..., "validationErrors": [{"field", "message"}],
    "message": "...", "statusCode": 200, "isError": false}``.
    """
    if not isinstance(body, dict):
        return []
    errors = []
    for item in body.get("validationErrors") or []:
        if isinstance(item, dict):
            field, message = item.get("field"), item.get("message")
            errors.append(f"{field}: {message}" if field else str(message))
        else:
            errors.append(str(item))
    if body.get("isError") and not errors:
        errors.append(str(body.get("message") or "Tax1099 returned an error"))
    return errors


class Tax1099Sink(HotglueSink):
    """Base sink: bearer-session auth, ``application/*+json`` and envelope error handling."""

    # Config key holding this sink's host override, and its sandbox default.
    name = "Tax1099"
    endpoint = ""
    host_config_key = "base_url"
    default_host = ""
    # Every Tax1099 record can carry an externalId through to the state bookmark.
    allows_externalid = ["Payer", "Form1099NEC", "Form1099MISC"]
    unified_schema = None
    max_size = 1

    @property
    def base_url(self) -> str:
        host = (self.config.get(self.host_config_key) or self.default_host).rstrip("/")
        if self.config.get("environment", "sandbox") != "sandbox":
            raise ValueError("Only environment=sandbox is supported")
        return assert_sandbox_url(host)

    @property
    def authenticator(self):
        return self._target.get_authenticator()

    def url(self, endpoint=None):
        url = super().url(endpoint)
        assert_sandbox_url(url)
        assert_import_only(url)
        return url

    def _request(self, http_method, endpoint, params=None, request_data=None, headers=None,
                 verify=True):
        url = self.url(endpoint)
        data = json.dumps(request_data, cls=HGJSONEncoder) if request_data is not None else None
        for attempt in (1, 2):
            auth_headers = self.authenticator.auth_headers
            response = requests.request(
                method=http_method,
                url=url,
                params=params or {},
                headers={
                    **(headers or {}),
                    **auth_headers,
                    "Content-Type": JSON_CONTENT_TYPE,
                    "Accept": "application/json",
                },
                data=data,
                verify=verify,
                timeout=self.timeout,
            )
            if response.status_code == 401 and attempt == 1:
                self.authenticator.refresh(auth_headers["Authorization"].split(" ", 1)[1])
                continue
            break
        self.validate_response(response)
        return response

    def validate_response(self, response: requests.Response) -> None:
        if response.status_code == 429 or 500 <= response.status_code < 600:
            super().validate_response(response)  # retriable
        if 400 <= response.status_code < 500:
            raise FatalAPIError(self.describe_error(response))
        try:
            body = response.json()
        except ValueError:
            return
        errors = envelope_errors(body)
        if errors:
            raise FatalAPIError("; ".join(errors))

    def describe_error(self, response: requests.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            body = None
        errors = envelope_errors(body)
        if errors:
            text = "; ".join(errors)
        elif isinstance(body, dict) and body.get("message"):
            text = str(body["message"])
        else:
            text = response.text[:500]
        return redact(f"HTTP {response.status_code}: {text}", self.config)
