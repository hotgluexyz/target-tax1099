"""Session authentication for the Tax1099 API.

``POST {base_url}/login`` with ``{login, password, appKey}`` returns a ``sessionId`` that is
valid for one hour and is sent as ``Authorization: bearer <sessionId>``.

Tax1099 locks logins after 5 attempts, so the session is created once per process, shared by
all sinks, and refreshed only after a 401. A pre-issued ``session_id`` may be supplied in the
config to skip login entirely. The session id is never written to the target state.
"""

from __future__ import annotations

import threading
import time

import requests
from hotglue_etl_exceptions import InvalidCredentialsError
from hotglue_singer_sdk.target_sdk.auth import Authenticator

from target_tax1099.common import JSON_CONTENT_TYPE, redact

# A fresh login is never attempted more often than this (login attempts are rate limited).
MIN_RELOGIN_SECONDS = 30


class Tax1099Authenticator(Authenticator):
    """Bearer-session authenticator shared across sinks."""

    _lock = threading.Lock()

    def __init__(self, target, login_url: str):
        super().__init__(target, state={})
        self._login_url = login_url
        self._session_id: str | None = None
        self._logged_in_at = 0.0
        configured = self._config.get("session_id")
        if configured:
            self._session_id = configured

    @property
    def auth_headers(self) -> dict:
        return {"Authorization": f"bearer {self.session_id()}"}

    def session_id(self) -> str:
        with self._lock:
            if not self._session_id:
                self._login()
            return self._session_id

    def refresh(self, rejected_session_id: str | None = None) -> None:
        """Re-login after a 401, unless another thread already did."""
        with self._lock:
            if rejected_session_id and self._session_id != rejected_session_id:
                return
            if time.time() - self._logged_in_at < MIN_RELOGIN_SECONDS and self._logged_in_at:
                raise InvalidCredentialsError("Tax1099 session was rejected right after login")
            self._login()

    def _login(self) -> None:
        login = self._config.get("username") or self._config.get("login")
        password = self._config.get("password")
        app_key = self._config.get("app_key")
        if not (login and password and app_key):
            raise InvalidCredentialsError(
                "username (or login), password and app_key are required to log in to Tax1099"
            )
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
            raise InvalidCredentialsError(f"Tax1099 login failed: {message}")
        self._session_id = session_id
        self._logged_in_at = time.time()


def _find_session_id(body) -> str | None:
    """The sessionId may sit at the top level or inside the ``result`` envelope."""
    if not isinstance(body, dict):
        return None
    for container in (body, body.get("result")):
        if isinstance(container, dict) and container.get("sessionId"):
            return container["sessionId"]
    return None
