"""Session-level account endpoints: which account is selected, and its PnL."""
from __future__ import annotations

from ..validation import require_id
from .base import Service


class Accounts(Service):
    def account_status(self) -> dict:
        """/iserver/accounts: tradable accounts, aliases and the currently selected account.
        The gateway wants this called once before orders, snapshots and history."""
        status = self.http.get("/iserver/accounts")
        self.client.mark("iserver")
        return status

    def switch_account(self, account_id: str) -> dict:
        """Select the account that session-scoped endpoints (orders, trades, pnl) report on."""
        account = require_id(account_id, "account_id")
        self.client.ready("iserver")
        return self.http.post("/iserver/account", {"acctId": account})


class PnL(Service):
    def partitioned(self) -> dict:
        """PnL of the selected account and its models (see Accounts.switch_account)."""
        return self.http.get("/iserver/account/pnl/partitioned")


class Customer(Service):
    def info(self) -> dict:
        return self.http.get("/ibcust/entity/info")
