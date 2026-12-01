"""Session authentication for the Tax1099 sandbox API.

``POST https://tax1099api.1099cloud.com/api/v1/login`` with
``{login, password, appKey}`` returns a flat body whose ``sessionId`` is a JWT.

Send that JWT on every later call as ``Authorization: Bearer <sessionId>``.

Exactly one login attempt per target process. The JWT is kept only in memory
(never written to disk or target state) and is reused for every sink/record.
"""

from __future__ import annotations

import base64
import json
import threading

import requests
from hotglue_etl_exceptions import InvalidCredentialsError
from hotglue_singer_sdk.target_sdk.auth import Authenticator

from target_tax1099.common import JSON_CONTENT_TYPE, redact


class Tax1099Authenticator(Authenticator):
    """Bearer JWT authenticator shared across sinks (one login per run)."""

    _lock = threading.Lock()

    def __init__(self, target, login_url: str):
        super().__init__(target, state={})
        self._login_url = login_url
        self._session_id: str | None = None
        self._expires_at: float | None = None
        self._login_attempts = 0
        self._login_error: Exception | None = None

    @property
    def login_attempts(self) -> int:
        return self._login_attempts

    @property
    def auth_headers(self) -> dict:
        return {"Authorization": f"Bearer {self.session_id()}"}

    def session_id(self) -> str:
        with self._lock:
            if self._session_id:
                return self._session_id
            if self._login_error is not None:
                # Do not attempt login again in this process.
                raise self._login_error
            self._login()
            return self._session_id

    def refresh(self, rejected_session_id: str | None = None) -> None:
        """Auth failures are not retried — stop so the operator can intervene."""
        raise InvalidCredentialsError(
            "Tax1099 returned 401; not retrying login. Check secrets/tax1099.json and ask before continuing."
        )

    def _login(self) -> None:
        login = self._config.get("username") or self._config.get("login")
        password = self._config.get("password")
        app_key = self._config.get("app_key")
        if not (login and password and app_key):
            err = InvalidCredentialsError(
                "username (or login), password and app_key are required to log in to Tax1099"
            )
            self._login_error = err
            raise err

        self._login_attempts += 1
        response = requests.post(
            self._login_url,
            json={"login": login, "password": password, "appKey": app_key},
            headers={"Content-Type": JSON_CONTENT_TYPE},
            timeout=60,
        )
        try:
            body = response.json()
        except ValueError:
            body = {}
        session_id = _find_session_id(body)
        if response.status_code != 200 or not session_id:
            message = redact(
                (body.get("message") if isinstance(body, dict) else None)
                or f"HTTP {response.status_code}",
                self._config,
            )
            err = InvalidCredentialsError(f"Tax1099 login failed: {message}")
            self._login_error = err
            raise err
        self._session_id = session_id
        self._expires_at = _jwt_exp(session_id)


def _find_session_id(body) -> str | None:
    """OpenAPI: flat ``{sessionId, validationMessages}`` (also tolerate a result wrapper)."""
    if not isinstance(body, dict):
        return None
    if body.get("sessionId"):
        return body["sessionId"]
    result = body.get("result")
    if isinstance(result, dict) and result.get("sessionId"):
        return result["sessionId"]
    return None


def _jwt_exp(token: str) -> float | None:
    """Read the JWT ``exp`` claim without verifying the signature. Never log the token."""
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return None
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")))
        exp = claims.get("exp")
        return float(exp) if exp is not None else None
    except Exception:
        return None
