"""HTTP session for the Client Portal Gateway: rate limit, 429 retry, error mapping."""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

import requests
import urllib3

from .errors import AuthenticationError, RateLimitError, RequestError

logger = logging.getLogger(__name__)

# Includes the "/api" prefix, so endpoints below are written as "/iserver/accounts".
DEFAULT_BASEURL = "https://localhost:5001/v1/api"
# The gateway rejects requests without a browser-like User-Agent.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0"
)
METHODS = {"get", "post", "put", "delete", "patch"}
# Calls asked again and again while a gateway is down or logged out: the session keeper's /tickle every minute and the
# store recovery probe's /iserver/auth/status. A failure of one of them is logged ONCE when it starts or changes (another
# status), at DEBUG while it repeats, and once at INFO when it answers again; the store notice of the session keeper
# says the same to the operator. Every other request logs each failure as before (an order error is always shown).
QUIET_ENDPOINTS = frozenset({"/tickle", "/iserver/auth/status"})


def root_cause(exc: BaseException) -> str:
    """The innermost reason of a requests/urllib3 connection error, on one line.

    str(exc) of a refused connection is `HTTPSConnectionPool(...): Max retries exceeded with url: ... (Caused by
    NewConnectionError('<... object at 0x7f...>: Failed to establish a new connection: [Errno 111] Connection
    refused'))`: the URL, the pool and the object address come first and the cause comes last, where a length
    limit cuts it. Follow `reason` / the first argument down to the innermost error and show only that."""
    error = exc
    for _ in range(8):  # requests.ConnectionError(MaxRetryError(reason=NewConnectionError(...)))
        inner = getattr(error, "reason", None)
        if not isinstance(inner, BaseException):
            inner = error.args[0] if error.args and isinstance(error.args[0], BaseException) else None
        if inner is None:
            break
        error = inner
    text = " ".join(str(error).split())
    return re.sub(r"^<[^>]*>:\s*", "", text)[:300]  # drop the "<urllib3.connection... object at 0x...>: " prefix


class TokenBucket:
    """Thread-safe token bucket: at most `rate` requests per second."""

    def __init__(self, rate: float) -> None:
        self.rate, self.tokens, self.last = rate, rate, time.monotonic()
        self.lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self.lock:
                now = time.monotonic()
                self.tokens = min(self.rate, self.tokens + (now - self.last) * self.rate)
                self.last = now
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
            time.sleep(1.0 / self.rate)


class Session:
    def __init__(
        self,
        baseurl: str = DEFAULT_BASEURL,
        verify_ssl: bool | str = False,
        *,
        max_retries: int = 3,
        backoff_min: float = 1.0,
        backoff_max: float = 10.0,
        rate_limit: float = 10.0,
        timeout: float | None = 30.0,
    ) -> None:
        self.baseurl = baseurl.rstrip("/")
        self.max_retries = max(1, max_retries)
        self.backoff_min, self.backoff_max = backoff_min, backoff_max
        self.timeout = timeout or None  # 0 disables the timeout
        self._bucket = TokenBucket(rate_limit)
        self._quiet_failures: dict[str, int] = {}   # QUIET_ENDPOINTS that fail now -> the status last logged
        self._http = requests.Session()
        self._http.verify = verify_ssl
        self._http.headers.update({"Content-Type": "application/json", "User-Agent": USER_AGENT})
        if not verify_ssl:  # the gateway's certificate is self-signed
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    def __repr__(self) -> str:
        return f"Session({self.baseurl})"

    def close(self) -> None:
        self._http.close()

    def request(
        self, method: str, endpoint: str, params: dict | None = None, body: Any = None,
        timeout: float | None = None, retry_429: bool = True,
    ) -> Any:
        """Send one request and return the parsed JSON (an empty reply becomes a small status dict).
        A 429 is re-sent after a pause unless `retry_429` is False; calls that may place or change an order
        pass False, so such a request leaves this process exactly once."""
        method = method.lower()
        if method not in METHODS:
            raise ValueError(f"Unsupported HTTP method {method!r}; use one of {sorted(METHODS)}")
        url = self.baseurl + endpoint
        wait = self.backoff_min
        attempts = self.max_retries if retry_429 else 1
        for attempt in range(1, attempts + 1):
            self._bucket.acquire()
            try:
                response = self._http.request(
                    method, url, params=params, json=body,
                    timeout=self.timeout if timeout is None else timeout,
                )
            except requests.ConnectionError as exc:
                # requests.ConnectionError covers a refused connection, a name that does not resolve, an SSL
                # failure and a reset: say which, in one line (the URL is already in the message).
                raise AuthenticationError(
                    f"Cannot reach the Client Portal Gateway at {url}. Is it running and logged in? "
                    f"({type(exc).__name__}: {root_cause(exc)})"
                ) from exc
            if response.status_code != 429 or attempt == attempts:
                break
            logger.warning("HTTP 429 from %s, retrying in %.1fs", url, wait)
            time.sleep(wait)
            wait = min(wait * 2, self.backoff_max)

        if response.ok:
            if self._quiet_failures.pop(endpoint, None) is not None:
                logger.info("%s %s answers again (HTTP %s)", method.upper(), url, response.status_code)
            if not response.content:
                return {"message": "response successful", "status_code": response.status_code}
            try:
                return response.json()
            except ValueError:
                return {"content": response.text}
        try:
            payload = response.json() if response.content else ""
        except ValueError:
            payload = {"content": response.text}
        self._log_failure(method, endpoint, url, response.status_code, payload)
        error = RateLimitError if response.status_code == 429 else RequestError
        raise error(
            status_code=response.status_code, url=response.url, method=method.upper(), response_body=payload
        )

    def _log_failure(self, method: str, endpoint: str, url: str, status: int, payload: Any) -> None:
        if endpoint not in QUIET_ENDPOINTS:
            logger.error("%s %s -> HTTP %s: %s", method.upper(), url, status, payload)
        elif self._quiet_failures.get(endpoint) == status:
            logger.debug("%s %s -> HTTP %s again", method.upper(), url, status)
        else:
            self._quiet_failures[endpoint] = status
            logger.warning("%s %s -> HTTP %s: %s (logged once; the next line says when it answers again)",
                           method.upper(), url, status, payload)

    def get(self, endpoint: str, **params: Any) -> Any:
        return self.request("get", endpoint, params or None)

    def post(self, endpoint: str, body: Any = None, *, retry_429: bool = True, **params: Any) -> Any:
        return self.request("post", endpoint, params or None, body, retry_429=retry_429)

    def put(self, endpoint: str, body: Any = None) -> Any:
        return self.request("put", endpoint, None, body)

    def delete(self, endpoint: str) -> Any:
        return self.request("delete", endpoint)

    def health_check(self) -> bool:
        """True when the gateway answers /tickle (it need not be logged in)."""
        try:
            self.post("/tickle")
        except Exception:  # noqa: BLE001
            return False
        return True
