# ibc -> ibweb

`ibweb` replaces the external `ibc` package. Differences that matter:

- **Plain dicts.** Every call returns the gateway's JSON. The dataclass models (`Order`, `Position`,
  `Trade`, `MarketData`, `HistoryData`, `Ledger`, `OrderStatus`, `AuthStatus`, ...) and the request
  builders (`OrderRequest`, `ModifyOrder`, `ScannerParams`) are gone; build request dicts directly.
- **No work in the constructor.** `ibc` downloaded the gateway when the client was created. Now
  `client.auth.login()` only starts a gateway that is already installed (by hand), when it is not already
  running, and raises the install instructions otherwise. The one download is `Gateway().setup(force=True)`.
- **Gateway location:** `_gateway/clientportal.beta.gw` (or `$IBWEB_GATEWAY_DIR`), not `ibc/resources`.
  Copy your existing folder there to keep its `root/conf.yaml`.
- **Priming:** `client.ready("iserver")` / `ready("portfolio")` call the endpoints the gateway wants
  first, once. `Orders.place_order` and friends deliberately do not.
- **Dependencies:** `requests` only (`fake_useragent` and `tenacity` are gone). The `ibc` async session and
  WebSocket client were not carried over (nothing used them; issue 029).
- **Errors:** `IBCError` -> `IBWebError`, `IBCRequestError` -> `RequestError`,
  `IBCRateLimitError` -> `RateLimitError`, `IBCAuthenticationError` -> `AuthenticationError`,
  `IBCValidationError` -> `ValidationError` (also a `ValueError`).
- Connection failures during `login()` / `check_auth()` are now handled (`ibc` let them escape).
  `ibc` logged full request headers (cookies) on errors; `ibweb` does not.

## Name map

| ibc | ibweb |
|---|---|
| `InteractiveBrokersClient(account_number, verify_ssl)` | `IBWebClient(account_number, baseurl=, verify_ssl=, gateway_dir=)` |
| `client.authentication` | `client.auth` |
| `client.client_portal` (`ClientPortalGateway`) | `client.gateway` (`Gateway`) |
| `client.data_services` / `client.customers` | `client.data` / `client.customer` |
| `client.session.make_request(method=, endpoint=, params=, json_payload=)` | `client.session.request(method, endpoint, params, body)` or `.get/.post/.put/.delete` |
| `endpoint="/api/..."` | `endpoint="/..."` |
| `authentication.is_authenticated()` -> `AuthStatus` | `auth.auth_status()` -> dict; `auth.is_authenticated()` -> bool |
| `authentication.login()` -> `AuthStatus` | `auth.login()` -> bool |
| `authentication.update_server_account(id)` | `accounts.switch_account(id)` |
| `accounts.accounts()` -> `list[Account]` | `accounts.account_status()` -> raw dict (`accounts`, `selectedAccount`, ...) |
| `accounts.pnl_server_account()`, `pnl.pnl_server_account()` | `pnl.partitioned()` |
| `customers.customer_info()` | `customer.info()` |
| `orders.orders()` -> `list[Order]` | `orders.live_orders()` -> raw `{"orders": [...]}` |
| `orders.delete_order(...)` | `orders.cancel_order(...)` |
| `orders.place_order / place_bracket_order / modify_order / place_whatif_order(s) / place_orders_for_fa_group / reply / order_status` | same names; `order_status` returns a dict |
| `trades.get_trades()` | `trades.trades()` |
| `portfolio_accounts.account_ledger(id)` | `portfolio_accounts.ledger(id)` -> raw dict by currency |
| `portfolio_accounts.portfolio_positions(id, page_id, ...)` | `portfolio_accounts.positions(id, page=None, ...)`; `page=None` reads every page |
| other `portfolio_accounts.*`, `portfolio_analysis.*` | same names, dict results |
| `market_data.snapshot(contract_ids, since, fields)` | same; fields default to `("31", "87")`, raw rows (`"31"`, `"87"`, `"_updated"`) |
| `market_data.market_history(...)` | same arguments; raw `{"data": [{"t","o","h","l","c","v"}]}` |
| `market_data.unsubscribe / unsubscribe_all / market_history_beta / snapshot_beta / scanner_beta` | same |
| `contracts.*`, `scanners.*`, `alerts.*`, `fyi.*` | same names, dict results |
| `data_services.*` | `data.*` |
| `utils.enums` | `ibweb.enums` |
| `ibc.websocket.IBWebSocketClient`, `ibc.async_session.AsyncInteractiveBrokersSession` | removed |
