"""ibweb: plain-dict client for the IBKR Client Portal Web API (replaces the external ``ibc`` package).

    client = IBWebClient(baseurl="https://localhost:5001/v1/api")   # DEFAULT_BASEURL; set it to your gateway's port
    client.auth.wait_for_login()           # starts the gateway if needed, opens the login page
    client.orders.live_orders()

Every call returns the gateway's JSON unchanged. See MIGRATION.md for the ibc -> ibweb name map.
"""
from .client import IBWebClient
from .errors import AuthenticationError, IBWebError, RateLimitError, RequestError, ValidationError
from .gateway import Gateway
from .session import DEFAULT_BASEURL, Session

__all__ = [
    "AuthenticationError", "DEFAULT_BASEURL", "Gateway", "IBWebClient", "IBWebError", "RateLimitError",
    "RequestError", "Session", "ValidationError",
]
