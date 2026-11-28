"""/portfolio and /pa endpoints. The gateway needs /portfolio/accounts and /subaccounts called first;
`client.ready("portfolio")` does that once."""
from __future__ import annotations

from ..validation import enum_value, require_id, require_list
from .base import Service

MAX_POSITION_PAGES = 50  # safety cap; the gateway pages positions


class Portfolio(Service):
    def accounts(self) -> list:
        return self.http.get("/portfolio/accounts")

    def subaccounts(self) -> list:
        return self.http.get("/portfolio/subaccounts")

    def subaccounts2(self, page: int = 0) -> dict:
        return self.http.get("/portfolio/subaccounts2", page=str(page))

    def account_metadata(self, account_id: str) -> dict:
        return self._account(account_id, "meta")

    def account_summary(self, account_id: str) -> dict:
        return self._account(account_id, "summary")

    def ledger(self, account_id: str) -> dict:
        """Cash per currency, with the API's own keys (settledcash, cashbalance, ...)."""
        return self._account(account_id, "ledger")

    def account_allocation(self, account_id: str) -> dict:
        return self._account(account_id, "allocation")

    def portfolio_allocation(self, account_ids: list[str]) -> dict:
        self.client.ready("portfolio")
        return self.http.post("/portfolio/allocation", {"acctIds": account_ids})

    def positions(
        self, account_id: str, page: int | None = None, sort=None, direction=None, period: str | None = None
    ) -> list[dict]:
        """Positions of one page, or of every page when `page` is None."""
        account = require_id(account_id, "account_id")
        self.client.ready("portfolio")
        options = {"sort": enum_value(sort), "direction": enum_value(direction), "period": period}
        if page is not None:
            return self.http.get(f"/portfolio/{account}/positions/{page}", **options)
        rows: list[dict] = []
        for number in range(MAX_POSITION_PAGES):
            batch = self.http.get(f"/portfolio/{account}/positions/{number}", **options)
            if not isinstance(batch, list) or not batch:
                break
            rows.extend(batch)
        return rows

    def position_by_contract_id(self, account_id: str, contract_id: str) -> dict:
        account, conid = require_id(account_id, "account_id"), require_id(contract_id, "contract_id")
        self.client.ready("portfolio")
        return self.http.get(f"/portfolio/{account}/position/{conid}")

    def positions_by_contract_id(self, contract_id: str) -> dict:
        conid = require_id(contract_id, "contract_id")
        self.client.ready("portfolio")
        return self.http.get(f"/portfolio/positions/{conid}")

    def invalidate_positions_cache(self, account_id: str):
        account = require_id(account_id, "account_id")
        return self.http.post(f"/portfolio/{account}/positions/invalidate")

    def _account(self, account_id: str, part: str):
        account = require_id(account_id, "account_id")
        self.client.ready("portfolio")
        return self.http.get(f"/portfolio/{account}/{part}")


class PortfolioAnalysis(Service):
    def account_performance(self, account_ids: list[str], frequency) -> dict:
        """frequency: "D", "M" or "Q" (or enums.Frequency)."""
        require_list(account_ids, "account_ids")
        return self.http.post("/pa/performance", {"acctIds": account_ids, "freq": enum_value(frequency)})

    def account_summary(self, account_ids: list[str]) -> dict:
        require_list(account_ids, "account_ids")
        return self.http.post("/pa/summary", {"acctIds": account_ids})

    def transactions_history(
        self, account_ids: list[str] | None = None, contract_ids: list[str] | None = None,
        currency: str = "USD", days: int = 90,
    ) -> dict:
        body = {"acctIds": account_ids, "conids": contract_ids, "currency": currency, "days": days}
        return self.http.post("/pa/transactions", body)
