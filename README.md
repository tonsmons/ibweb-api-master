# ibweb-api

A small, plain-dict Python client for the
[Interactive Brokers Client Portal Web API](https://www.interactivebrokers.com/campus/ibkr-api-page/cpapi-v1/).
It replaces the external `ibc` package: every call returns the gateway's JSON unchanged, with no
dataclass models in between.

Version: `0.1.0`

## Features

- One `IBWebClient` per Client Portal session, with every service attached
  (`auth`, `accounts`, `pnl`, `customer`, `orders`, `trades`, `portfolio_accounts`,
  `portfolio_analysis`, `market_data`, `contracts`, `scanners`, `alerts`, `data`, `fyi`).
- Plain `dict` / `list` results, straight from the gateway.
- Nothing happens in the constructor: the gateway is only started when you log in, and it is
  never downloaded unless you ask for it.
- Rate limiting and `429` retry handling in the session layer.
- Typed errors: `IBWebError`, `RequestError`, `RateLimitError`, `AuthenticationError`,
  `ValidationError`.
- Only one runtime dependency: `requests`.

## Requirements

- Python 3.9+
- [`requests`](https://pypi.org/project/requests/)
- Java 8 or newer, to run the IBKR Client Portal Gateway
- An Interactive Brokers account

## Installation

Clone the repository and install the dependency:

```bash
git clone https://github.com/tonsmons/ibweb-api-master.git
```

```bash
cd ibweb-api-master
```

```bash
pip install -r requirements.txt
```

### Installing the Client Portal Gateway

The gateway is a Java program from IBKR and is installed by hand:

1. Install Java 8 or newer (check with `java -version`).
2. Download <https://download2.interactivebrokers.com/portal/clientportal.beta.gw.zip>.
3. Unzip it so that `_gateway/clientportal.beta.gw/bin/run.sh` (or `bin\run.bat` on Windows)
   exists in the project root. Set `IBWEB_GATEWAY_DIR` to use another location.
4. In `_gateway/clientportal.beta.gw/root/conf.yaml`, make sure `listenPort` matches the port
   in the client's `baseurl` (default `5001`).

Alternatively, `Gateway().setup(force=True)` downloads and unpacks it for you. Doing that over an
existing install overwrites `root/conf.yaml`, so keep a copy first.

## Quick start

```python
from ibweb import IBWebClient

with IBWebClient(baseurl="https://localhost:5001/v1/api") as client:
    client.auth.wait_for_login()      # starts the gateway if needed and opens the login page
    print(client.accounts.account_status())
    print(client.orders.live_orders())
```

`wait_for_login()` opens the gateway's login page in your browser and waits until the session is
authenticated (5 minutes by default).

### More examples

```python
# Market data snapshot (fields default to "31" last price and "87" volume)
client.market_data.snapshot(contract_ids=[265598])

# Historical bars
client.market_data.market_history(contract_id="265598", period="1d", market_bar="5min")

# Portfolio positions (page=None reads every page)
client.portfolio_accounts.positions(account_id)

# Cash ledger by currency
client.portfolio_accounts.ledger(account_id)

# Low-level access to any endpoint
client.session.get("/iserver/accounts")
```

Some endpoints only work after a "priming" call. `client.ready("iserver")` and
`client.ready("portfolio")` make those calls once per session. Order methods such as
`orders.place_order` deliberately do not prime by themselves.

## Error handling

```python
from ibweb import AuthenticationError, RateLimitError, RequestError

try:
    client.orders.live_orders()
except AuthenticationError:
    ...  # not logged in
except RateLimitError:
    ...  # too many requests
except RequestError as exc:
    ...  # the gateway returned an error
```

`ValidationError` is also a `ValueError`, raised when arguments are rejected before a request is sent.

## Project layout

```
ibweb/
├── client.py        # IBWebClient
├── session.py       # HTTP session, rate limiting, retries
├── auth.py          # login, status, tickle, logout
├── gateway.py       # find, start and stop the Client Portal Gateway
├── services/        # accounts, orders, portfolio, market data, info endpoints
├── enums.py         # enums used by the API
├── exchanges.py     # exchange lists
├── validation.py    # argument checks
├── errors.py        # exception types
├── MIGRATION.md     # ibc -> ibweb name map
└── tests/           # tests against a fake HTTP layer
```

## Migrating from `ibc`

See [`ibweb/MIGRATION.md`](ibweb/MIGRATION.md) for the full name map and the behavior changes.

## Running the tests

The tests use a fake HTTP layer, so no gateway is needed. Run them from the project root:

```bash
pip install pytest
```

```bash
python -m pytest ibweb/tests
```

## Disclaimer

This project is not affiliated with or endorsed by Interactive Brokers. Trading involves risk;
test with a paper trading account before using real money.

## Credits

Based on [interactive-brokers-api](https://github.com/areed1192/interactive-brokers-api) by Alex Reed,
released under the MIT License. The code has since been rewritten and changed.

## License

Released under the [MIT License](LICENSE). The license file keeps the original copyright notice
alongside this project's.
