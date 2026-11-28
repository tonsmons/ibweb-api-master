"""Login state of the gateway session, and starting/stopping the gateway for it."""
from __future__ import annotations

import logging
import time
import webbrowser
from typing import TYPE_CHECKING

import requests

from .errors import AuthenticationError, RequestError

if TYPE_CHECKING:
    from .client import IBWebClient

logger = logging.getLogger(__name__)

# What a failed status check looks like when the gateway is down or the session expired.
UNREACHABLE = (RequestError, AuthenticationError, requests.RequestException)


class Authentication:
    def __init__(self, client: IBWebClient) -> None:
        self.client, self.http, self.gateway = client, client.session, client.gateway
        self.authenticated = False
        self.pid: int | str | None = None

    def __repr__(self) -> str:
        return f"Authentication(authenticated={self.authenticated})"

    # ---- status ----------------------------------------------------------------------

    def auth_status(self) -> dict:
        """Raw /iserver/auth/status: authenticated, connected, competing, ..."""
        status = self.http.post("/iserver/auth/status")
        return status if isinstance(status, dict) else {}

    def is_authenticated(self) -> bool:
        """Trading and market data are impossible while this is False."""
        return bool(self.auth_status().get("authenticated"))

    def check_auth(self) -> None:
        """Refresh `authenticated`; keep the old value if the gateway cannot be reached."""
        try:
            self.authenticated = self.is_authenticated()
        except UNREACHABLE:
            logger.info("Gateway not reachable while checking authentication")

    def tickle(self) -> dict:
        """Keep-alive ping; the gateway drops idle sessions after a few minutes."""
        return self.http.post("/tickle")

    def sso_validate(self) -> dict:
        return self.http.post("/sso/validate")

    def reauthenticate(self) -> dict:
        """Re-open the brokerage session; needs a valid SSO session (see sso_validate)."""
        self.client.reset()
        return self.http.post("/iserver/reauthenticate")

    def logout(self) -> dict:
        result = self.http.post("/logout")
        self.authenticated = False
        self.client.reset()
        return result

    # ---- login -----------------------------------------------------------------------

    def login(self) -> bool:
        """Get to an authenticated session. True when it is one already.

        No gateway running: install it if needed, start it, open the login page (False).
        Gateway running: reuse a live session, else try reauthenticating, else open the login page.
        """
        pid = self.gateway.find_running()
        if pid is None:
            self.gateway.setup()
            self.pid = self.gateway.start()
            webbrowser.open(self.client.login_url)
            return False
        self.pid = pid
        try:
            if not self.is_authenticated():
                logger.info("Session not authenticated, trying to reauthenticate")
                self.reauthenticate()
            if self.is_authenticated():
                self.authenticated = True
                return True
        except UNREACHABLE:
            logger.info("Gateway running but not responding")
        webbrowser.open(self.client.login_url)
        return False

    def wait_for_login(self, timeout: int = 300, poll_interval: int = 3) -> bool:
        """login(), then poll until the user has signed in. Raises AuthenticationError on timeout."""
        if self.login():
            return True
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(poll_interval)
            self.check_auth()
            if self.authenticated:
                return True
        raise AuthenticationError(f"Authentication timed out after {timeout}s; finish the login in the browser")

    def close_gateway(self, pid: int | str | None = None) -> str:
        """Stop the gateway process (default: the one started or found by login())."""
        pid = pid or self.pid
        if pid is None:
            raise AuthenticationError("No gateway process id known; is the gateway running?")
        return self.gateway.stop(pid)
