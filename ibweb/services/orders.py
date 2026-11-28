from __future__ import annotations

from ..validation import require_id
from .base import Service


class Orders(Service):
    def live_orders(self, force: bool = False) -> dict:
        """Today's orders ({"orders": [...]}); poll it, the gateway fills it lazily: the first call after a login
        can come back empty. `force=True` asks the gateway to throw away what it saved and build the list again
        (the `force` query parameter of /iserver/account/orders); read the list again afterwards."""
        self.client.ready("iserver")
        if force:
            return self.http.get("/iserver/account/orders", force="true")
        return self.http.get("/iserver/account/orders")

    def order_status(self, order_id: str) -> dict:
        order = require_id(order_id, "order_id")
        self.client.ready("iserver")
        return self.http.get(f"/iserver/account/order/status/{order}")

    # Placing and changing orders deliberately skip ready(): an extra call before a send could fail
    # and be mistaken for an ambiguous placement. Log in and call Accounts.account_status() first.
    # They also pass retry_429=False: the HTTP layer must not re-send an order on a 429.

    def place_order(self, account_id: str, order: dict):
        """Single-order endpoint. The reply may be confirmation questions; see reply()."""
        account = require_id(account_id, "account_id")
        return self.http.post(f"/iserver/account/{account}/order", order, retry_429=False)

    def place_bracket_order(self, account_id: str, orders: dict):
        account = require_id(account_id, "account_id")
        return self.http.post(f"/iserver/account/{account}/orders", orders, retry_429=False)

    def place_orders_for_fa_group(self, fa_group: str, orders: dict):
        group = require_id(fa_group, "fa_group")
        return self.http.post(f"/iserver/account/orders/{group}", orders, retry_429=False)

    def place_whatif_order(self, account_id: str, order: dict):
        account = require_id(account_id, "account_id")
        return self.http.post(f"/iserver/account/{account}/order/whatif", order)

    def place_whatif_orders(self, account_id: str, orders: dict):
        account = require_id(account_id, "account_id")
        return self.http.post(f"/iserver/account/{account}/orders/whatif", orders)

    def modify_order(self, account_id: str, order_id: str, order: dict):
        account, order_ref = require_id(account_id, "account_id"), require_id(order_id, "order_id")
        return self.http.post(f"/iserver/account/{account}/order/{order_ref}", order, retry_429=False)

    def cancel_order(self, account_id: str, order_id: str):
        account, order_ref = require_id(account_id, "account_id"), require_id(order_id, "order_id")
        return self.http.delete(f"/iserver/account/{account}/order/{order_ref}")

    def reply(self, reply_id: str, message: dict):
        """Answer a confirmation question from place_order, e.g. {"confirmed": True}."""
        reply = require_id(reply_id, "reply_id")
        return self.http.post(f"/iserver/reply/{reply}", message, retry_429=False)


class Trades(Service):
    def trades(self) -> list[dict]:
        """Executions of the selected account for the current day and six previous days."""
        rows = self.http.get("/iserver/account/trades")
        return rows if isinstance(rows, list) else []
