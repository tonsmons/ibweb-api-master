"""IBWebClient: one Client Portal session with all services attached."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .auth import Authentication
from .gateway import Gateway
from .services import (
    FYI, Accounts, Alerts, Contracts, Customer, Data, MarketData, Orders, PnL, Portfolio,
    PortfolioAnalysis, Scanners, Trades,
)
from .session import DEFAULT_BASEURL, Session


class IBWebClient:
    """Plain-dict client for the IBKR Client Portal Web API.

    `baseurl` includes the "/api" prefix (default https://localhost:5001/v1/api). Nothing is downloaded
    or started here; Authentication.login() does that when asked.
    """

    def __init__(
        self,
        account_number: str | None = None,
        *,
        baseurl: str = DEFAULT_BASEURL,
        verify_ssl: bool | str = False,
        gateway_dir: str | Path | None = None,
        conid_cache: Any = None,
        **session_options: Any,
    ) -> None:
        self.account_number = account_number
        self.conid_cache = conid_cache  # optional get(symbol, exchange, max_age_hours) / save(rows)
        self.smart_priority: tuple[str, ...] | None = None  # venues a blank/SMART conid search tries; None: services.market.SMART_PRIORITY
        self.session = Session(baseurl, verify_ssl, **session_options)
        self.gateway = Gateway(gateway_dir)
        self.auth = Authentication(self)
        self.accounts = Accounts(self)
        self.pnl = PnL(self)
        self.customer = Customer(self)
        self.orders = Orders(self)
        self.trades = Trades(self)
        self.portfolio_accounts = Portfolio(self)
        self.portfolio_analysis = PortfolioAnalysis(self)
        self.market_data = MarketData(self)
        self.contracts = Contracts(self)
        self.scanners = Scanners(self)
        self.alerts = Alerts(self)
        self.data = Data(self)
        self.fyi = FYI(self)
        self._lock = threading.RLock()  # ready() calls services that call mark()
        self._ready: set[str] = set()

    def __repr__(self) -> str:
        return f"IBWebClient({self.session.baseurl})"

    def __enter__(self) -> IBWebClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self.session.close()

    @property
    def login_url(self) -> str:
        """Where the user signs in: the gateway's own origin."""
        parts = urlsplit(self.session.baseurl)
        return f"{parts.scheme}://{parts.netloc}"

    # ---- endpoint prerequisites --------------------------------------------------------
    # The gateway rejects or empties some endpoints until a session-priming call was made.

    def mark(self, scope: str) -> None:
        with self._lock:
            self._ready.add(scope)

    def reset(self) -> None:
        """Forget what was primed (after a logout or reauthentication)."""
        with self._lock:
            self._ready.clear()

    def ready(self, scope: str) -> None:
        """Run a scope's priming calls once: "iserver" (/iserver/accounts) or "portfolio"."""
        with self._lock:
            if scope in self._ready:
                return
            if scope == "iserver":
                self.accounts.account_status()  # also marks the scope
            elif scope == "portfolio":
                self.portfolio_accounts.accounts()
                self.portfolio_accounts.subaccounts()
            else:
                raise ValueError(f"unknown scope {scope}")
            self._ready.add(scope)
