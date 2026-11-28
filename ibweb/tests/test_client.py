"""ibweb against a fake HTTP layer (no gateway needed). Run from the project root."""
import os
import sys

import pytest
import requests
import urllib3

sys.path.insert(0, os.getcwd())

import ibweb.auth as auth_module  # noqa: E402
from ibweb import (  # noqa: E402
    AuthenticationError, IBWebClient, RateLimitError, RequestError, ValidationError,
)

BASE = "https://gw:3000/v1/api"


class Resp:
    def __init__(self, status=200, data=None, text=""):
        self.status_code, self._data, self.text, self.url = status, data, text, BASE
        self.content = b"" if data is None and not text else b"x"

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


class FakeHTTP:
    """routes: (method, path) -> data | Resp | callable(params, body)."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def request(self, method, url, params=None, json=None, timeout=None):
        path = url.removeprefix(BASE)
        self.calls.append((method, path, params, json))
        value = self.routes[(method, path)]
        if callable(value):
            value = value(params, json)
        return value if isinstance(value, Resp) else Resp(200, value)

    def paths(self):
        return [(method, path) for method, path, _, _ in self.calls]


def make(routes=None):
    client = IBWebClient("DU1", baseurl=BASE, rate_limit=1000, backoff_min=0)
    http = FakeHTTP(routes or {})
    client.session._http = http
    return client, http


ISERVER = {("get", "/iserver/accounts"): {"accounts": ["DU1"], "selectedAccount": "DU1"}}


# ---- session ------------------------------------------------------------------------------
def test_empty_reply_becomes_status_dict_and_non_json_is_wrapped():
    client, _ = make({("get", "/a"): Resp(204), ("get", "/b"): Resp(200, text="plain")})
    assert client.session.get("/a") == {"message": "response successful", "status_code": 204}
    assert client.session.get("/b") == {"content": "plain"}


def test_429_is_retried_then_succeeds():
    seen = []

    def flaky(params, body):
        seen.append(1)
        return Resp(429, {"error": "slow"}) if len(seen) < 3 else {"ok": True}

    client, _ = make({("get", "/x"): flaky})
    assert client.session.get("/x") == {"ok": True} and len(seen) == 3


def test_429_after_all_retries_raises_rate_limit_error_with_status_code():
    client, _ = make({("get", "/x"): Resp(429, {"error": "slow"})})
    with pytest.raises(RateLimitError) as caught:
        client.session.get("/x")
    assert caught.value.status_code == 429  # the job queue reads this to back off


def test_post_is_retried_on_429_by_default_but_not_with_retry_429_false():
    seen = []

    def throttled(params, body):
        seen.append(1)
        return Resp(429, {"error": "slow"})

    client, _ = make({("post", "/x"): throttled})
    with pytest.raises(RateLimitError):
        client.session.post("/x", {"a": 1})
    assert len(seen) == 3
    seen.clear()
    with pytest.raises(RateLimitError) as caught:
        client.session.post("/x", {"a": 1}, retry_429=False)
    assert len(seen) == 1 and caught.value.status_code == 429


def test_orders_are_sent_once_even_when_the_gateway_answers_429():
    """Placing, changing and replying must leave the process exactly once (issue 017 #3)."""
    seen = []

    def throttled(params, body):
        seen.append(1)
        return Resp(429, {"error": "slow"})

    paths = [
        ("/iserver/account/DU1/order", lambda c: c.orders.place_order("DU1", {"conid": 1})),
        ("/iserver/account/DU1/orders", lambda c: c.orders.place_bracket_order("DU1", {"orders": []})),
        ("/iserver/account/orders/G1", lambda c: c.orders.place_orders_for_fa_group("G1", {"orders": []})),
        ("/iserver/account/DU1/order/7", lambda c: c.orders.modify_order("DU1", "7", {"conid": 1})),
        ("/iserver/reply/abc", lambda c: c.orders.reply("abc", {"confirmed": True})),
    ]
    for path, call in paths:
        client, _ = make({("post", path): throttled})
        seen.clear()
        with pytest.raises(RateLimitError):
            call(client)
        assert len(seen) == 1, path


def test_whatif_orders_and_reads_are_still_retried_on_429():
    seen = []

    def throttled(params, body):
        seen.append(1)
        return Resp(429, {"error": "slow"})

    client, _ = make({("post", "/iserver/account/DU1/order/whatif"): throttled})
    with pytest.raises(RateLimitError):
        client.orders.place_whatif_order("DU1", {"conid": 1})
    assert len(seen) == 3                      # a what-if order places nothing


def test_http_error_carries_status_and_body():
    client, _ = make({("get", "/x"): Resp(404, {"error": "nope"})})
    with pytest.raises(RequestError) as caught:
        client.session.get("/x")
    assert (caught.value.status_code, caught.value.response_body) == (404, {"error": "nope"})


def test_unreachable_gateway_is_an_authentication_error():
    def down(params, body):
        raise requests.ConnectionError("refused")

    client, _ = make({("get", "/x"): down})
    with pytest.raises(AuthenticationError, match=r"Cannot reach.*/x.*ConnectionError: refused"):  # says why
        client.session.get("/x")


def test_unreachable_gateway_message_shows_the_root_cause_not_the_pool_text():
    """Dry run 01, stage 5.8: the long pool text pushed `[Errno 111] Connection refused` past the length cut."""
    class Conn:
        def __repr__(self):
            return "<urllib3.connection.HTTPSConnection object at 0x7f00>"

    inner = urllib3.exceptions.NewConnectionError(
        Conn(), "Failed to establish a new connection: [Errno 111] Connection refused"
    )
    outer = urllib3.exceptions.MaxRetryError(None, "/x?conid=" + "1" * 400, reason=inner)

    def down(params, body):
        raise requests.ConnectionError(outer)

    client, _ = make({("get", "/x"): down})
    with pytest.raises(AuthenticationError) as caught:
        client.session.get("/x")
    text = str(caught.value)
    assert "[Errno 111] Connection refused" in text
    assert "Max retries" not in text and "0x7f00" not in text


def test_unsupported_method_is_rejected():
    with pytest.raises(ValueError):
        make()[0].session.request("trace", "/x")


# ---- priming ------------------------------------------------------------------------------
def test_iserver_priming_runs_once_and_does_not_deadlock():
    client, http = make({**ISERVER, ("get", "/iserver/account/orders"): {"orders": [{"orderId": 1}]}})
    assert client.orders.live_orders() == {"orders": [{"orderId": 1}]}
    client.orders.live_orders()
    assert http.paths() == [
        ("get", "/iserver/accounts"), ("get", "/iserver/account/orders"), ("get", "/iserver/account/orders"),
    ]


def test_live_orders_force_asks_the_gateway_to_rebuild_its_list():
    """Issue 022: the gateway fills its order list lazily; cancel-all asks for a rebuild."""
    client, http = make({**ISERVER, ("get", "/iserver/account/orders"): {"orders": []}})
    client.orders.live_orders()
    client.orders.live_orders(force=True)
    orders = [(path, params) for method, path, params, _ in http.calls if path == "/iserver/account/orders"]
    assert orders == [("/iserver/account/orders", None), ("/iserver/account/orders", {"force": "true"})]


def test_account_status_marks_iserver_ready():
    client, http = make({**ISERVER, ("get", "/iserver/account/order/status/7"): {"order_status": "Filled"}})
    client.accounts.account_status()
    client.orders.order_status("7")
    assert http.paths().count(("get", "/iserver/accounts")) == 1


def test_reset_makes_priming_run_again():
    client, http = make({**ISERVER, ("get", "/iserver/account/orders"): {"orders": []}})
    client.orders.live_orders()
    client.reset()
    client.orders.live_orders()
    assert http.paths().count(("get", "/iserver/accounts")) == 2


# ---- services -----------------------------------------------------------------------------
def test_placing_and_cancelling_orders_do_not_prime_and_keep_the_payload():
    order = {"conid": 1, "side": "BUY", "quantity": 5, "orderType": "LMT", "price": 10}
    client, http = make({
        ("post", "/iserver/account/DU1/order"): [{"order_id": "9"}],
        ("delete", "/iserver/account/DU1/order/9"): {"msg": "cancelled"},
    })
    assert client.orders.place_order(account_id="DU1", order=order) == [{"order_id": "9"}]
    assert client.orders.cancel_order(account_id="DU1", order_id="9") == {"msg": "cancelled"}
    assert http.calls[0][3] == order
    assert ("get", "/iserver/accounts") not in http.paths()


def test_switch_account_posts_the_account():
    client, http = make({**ISERVER, ("post", "/iserver/account"): {"set": True}})
    assert client.accounts.switch_account("DU1") == {"set": True}
    assert http.calls[-1][3] == {"acctId": "DU1"}


def test_positions_reads_all_pages_and_one_page_on_request():
    client, http = make({
        ("get", "/portfolio/accounts"): [], ("get", "/portfolio/subaccounts"): [],
        ("get", "/portfolio/DU1/positions/0"): [{"conid": 1}],
        ("get", "/portfolio/DU1/positions/1"): [{"conid": 2}],
        ("get", "/portfolio/DU1/positions/2"): [],
    })
    assert client.portfolio_accounts.positions("DU1") == [{"conid": 1}, {"conid": 2}]
    assert client.portfolio_accounts.positions("DU1", page=1) == [{"conid": 2}]
    assert http.paths().count(("get", "/portfolio/accounts")) == 1  # primed once


def test_ledger_is_raw():
    ledger = {"USD": {"settledcash": 10.0, "cashbalance": 12.0}}
    client, _ = make({("get", "/portfolio/accounts"): [], ("get", "/portfolio/subaccounts"): [],
                      ("get", "/portfolio/DU1/ledger"): ledger})
    assert client.portfolio_accounts.ledger("DU1") == ledger


def test_snapshot_defaults_to_last_price_and_volume_and_ignores_non_lists():
    rows = [{"conid": 1, "31": "10.5", "87": "3K", "_updated": 1_767_623_400_000}]
    client, http = make({**ISERVER, ("get", "/iserver/marketdata/snapshot"): rows})
    assert client.market_data.snapshot(contract_ids=["265598@TSE", 5]) == rows
    assert http.calls[-1][2]["conids"] == "265598@TSE,5" and http.calls[-1][2]["fields"] == "31,87"
    client.session._http.routes[("get", "/iserver/marketdata/snapshot")] = {"message": "x"}
    assert client.market_data.snapshot(contract_ids=["1"]) == []


def test_market_history_params():
    client, http = make({**ISERVER, ("get", "/iserver/marketdata/history"): {"data": []}})
    client.market_data.market_history(
        contract_id="1", period="1d", market_bar="5min", exchange="TSE", outside_regular_trading_hours=False
    )
    assert http.calls[-1][2] == {
        "conid": "1", "period": "1d", "bar": "5min", "exchange": "TSE", "outsideRth": False
    }


def test_market_history_start_time_and_direction_are_sent_only_when_given():
    client, http = make({**ISERVER, ("get", "/iserver/marketdata/history"): {"data": []}})
    client.market_data.market_history(
        contract_id="1", period="1d", market_bar="1min", start_time="20261104-21:00:00", direction=1)
    assert http.calls[-1][2] == {"conid": "1", "period": "1d", "bar": "1min", "exchange": None, "outsideRth": True,
                                 "startTime": "20261104-21:00:00", "direction": 1}
    client.market_data.market_history(contract_id="1", period="1d", market_bar="1min")
    assert "startTime" not in http.calls[-1][2] and "direction" not in http.calls[-1][2]


def test_trades_and_pnl():
    client, _ = make({
        ("get", "/iserver/account/trades"): [{"execution_id": "E1"}],
        ("get", "/iserver/account/pnl/partitioned"): {"upnl": {}},
    })
    assert client.trades.trades() == [{"execution_id": "E1"}]
    assert client.pnl.partitioned() == {"upnl": {}}


def test_validation():
    client = make()[0]
    for bad in (None, "", "  ", True):
        with pytest.raises(ValidationError):
            client.portfolio_accounts.ledger(bad)
    assert issubclass(ValidationError, ValueError)
    with pytest.raises(ValidationError):
        client.portfolio_analysis.account_summary([])
    with pytest.raises(ValidationError):
        client.scanners.run_scanner({})


def test_int_contract_ids_are_accepted():
    client, _ = make({("get", "/iserver/contract/265598/info"): {"symbol": "AAPL"}})
    assert client.contracts.contract_info(265598) == {"symbol": "AAPL"}


# ---- auth ---------------------------------------------------------------------------------
class FakeGateway:
    def __init__(self, running):
        self.running, self.calls = running, []

    def find_running(self):
        return self.running

    def setup(self):
        self.calls.append("setup")

    def start(self):
        self.calls.append("start")
        return 42


def gateway_client(running, routes=None, monkeypatch=None):
    client, http = make(routes)
    client.gateway = client.auth.gateway = FakeGateway(running)
    opened = []
    monkeypatch.setattr(auth_module.webbrowser, "open", opened.append)
    return client, opened


def test_gateway_setup_never_downloads_and_explains_a_manual_install(tmp_path):
    from ibweb.gateway import DOWNLOAD_URL, FOLDER_NAME, MARKER, Gateway

    gateway = Gateway(tmp_path)
    assert gateway.installed is False
    with pytest.raises(AuthenticationError) as caught:
        gateway.setup()
    text = str(caught.value)
    assert DOWNLOAD_URL in text and FOLDER_NAME in text and MARKER in text and "Java" in text
    with pytest.raises(AuthenticationError):  # start() refuses too, without launching anything
        gateway.start()
    assert not (tmp_path / FOLDER_NAME).exists()  # nothing was created
    marker = tmp_path / FOLDER_NAME / MARKER
    marker.parent.mkdir(parents=True)
    marker.write_text("")
    gateway.setup()  # installed: no error


def test_forced_gateway_setup_downloads_and_unpacks_the_zip(tmp_path, monkeypatch):
    import io
    import zipfile

    from ibweb.errors import IBWebError
    from ibweb.gateway import FOLDER_NAME, MARKER, Gateway

    def zipped(*names):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name in names:
                archive.writestr(name, "x")
        return buffer.getvalue()

    served = {}
    seen = []

    def fake_get(url, timeout):
        seen.append(url)
        reply = Resp(200, text="zip")
        reply.content = served["body"]
        reply.raise_for_status = lambda: None
        return reply

    monkeypatch.setattr(requests, "get", fake_get)
    gateway = Gateway(tmp_path)
    served["body"] = zipped(MARKER, "root/conf.yaml")
    gateway.setup(force=True)                                  # not installed yet: force still downloads
    assert seen == [gateway.download_url] and gateway.installed
    assert (tmp_path / FOLDER_NAME / "root" / "conf.yaml").exists()
    served["body"] = b"not a zip"
    with pytest.raises(IBWebError, match="not a valid zip"):
        gateway.setup(force=True)
    served["body"] = zipped("../outside.txt")
    with pytest.raises(IBWebError, match="Unsafe path"):
        gateway.setup(force=True)
    assert not (tmp_path / "outside.txt").exists()


def test_login_url_is_the_gateway_origin():
    assert make()[0].login_url == "https://gw:3000"


def test_login_installs_and_starts_the_gateway_when_it_is_not_running(monkeypatch):
    client, opened = gateway_client(None, monkeypatch=monkeypatch)
    assert client.auth.login() is False
    assert client.gateway.calls == ["setup", "start"] and client.auth.pid == 42
    assert opened == ["https://gw:3000"]


def test_login_reuses_an_authenticated_session(monkeypatch):
    client, opened = gateway_client(7, {("post", "/iserver/auth/status"): {"authenticated": True}}, monkeypatch)
    assert client.auth.login() is True and client.auth.authenticated and opened == []


def test_login_reauthenticates_before_asking_for_a_browser_login(monkeypatch):
    states = iter([False, True])
    client, opened = gateway_client(7, {
        ("post", "/iserver/auth/status"): lambda p, b: {"authenticated": next(states)},
        ("post", "/iserver/reauthenticate"): {"message": "triggered"},
    }, monkeypatch)
    assert client.auth.login() is True and opened == []


def test_login_opens_the_browser_when_the_gateway_does_not_answer(monkeypatch):
    def down(params, body):
        raise requests.ConnectionError("refused")

    client, opened = gateway_client(7, {("post", "/iserver/auth/status"): down}, monkeypatch)
    assert client.auth.login() is False and opened == ["https://gw:3000"]


def test_wait_for_login_times_out(monkeypatch):
    client, _ = gateway_client(7, {("post", "/iserver/auth/status"): {"authenticated": False},
                                   ("post", "/iserver/reauthenticate"): {}}, monkeypatch)
    with pytest.raises(AuthenticationError):
        client.auth.wait_for_login(timeout=0.05, poll_interval=0.01)


def test_logout_clears_state_and_priming():
    client, http = make({**ISERVER, ("post", "/logout"): {"status": True},
                         ("get", "/iserver/account/orders"): {"orders": []}})
    client.auth.authenticated = True
    client.orders.live_orders()
    client.auth.logout()
    assert client.auth.authenticated is False
    client.orders.live_orders()
    assert http.paths().count(("get", "/iserver/accounts")) == 2


# ---- conid lookup -------------------------------------------------------------------------
class MemCache:
    def __init__(self, rows=None):
        self.rows, self.saved, self.misses = dict(rows or {}), [], set()

    def get_miss(self, symbol, exchange, max_age_hours=24):
        return (symbol, exchange) in self.misses

    def save_miss(self, symbol, exchange):
        self.misses.add((symbol, exchange))

    def get(self, symbol, exchange, max_age_hours=24):
        return self.rows.get((symbol, exchange))

    def save(self, rows):
        self.saved = list(rows)


SEARCH = [
    {"conid": 756733, "symbol": "SPY", "description": "NYSE"},
    {"conid": 111, "symbol": "SPY", "description": "TSE"},
    {"conid": 222, "symbol": "SPYG", "description": "NYSE"},
]


def test_all_conids_sends_exchange_and_asset_class():
    client, http = make({("get", "/trsrv/all-conids"): [{"ticker": "A", "conid": 1, "exchange": "NYSE"}]})
    assert client.contracts.all_conids("NYSE")[0]["conid"] == 1
    assert http.calls[0][2] == {"exchange": "NYSE", "assetClass": "STK"}


def test_search_conid_defaults_to_nyse_saves_both_exchanges_and_handles_tse():
    cache = MemCache()
    client, http = make({("post", "/iserver/secdef/search"): SEARCH})
    client.conid_cache = cache
    assert client.contracts.search_conid("spy") == 756733
    assert sorted(cache.saved) == [("SPY", "NYSE", 756733), ("SPY", "TSE", 111)]
    assert client.contracts.search_conid("SPY", "TSE") == 111


def test_search_conid_uses_cache_without_calling_gateway():
    client, http = make()
    client.conid_cache = MemCache({("SPY", "NYSE"): 5})
    assert client.contracts.search_conid("SPY") == 5 and http.calls == []


def test_search_conid_without_exchange_matches_any_us_venue():
    client, _ = make({("post", "/iserver/secdef/search"): [{"conid": 9, "symbol": "AAPL", "description": "NMS"}]})
    client.conid_cache = MemCache()
    assert client.contracts.search_conid("AAPL") == 9
    assert client.contracts.search_conid("AAPL", "TSE") is None
    client.conid_cache = MemCache({("AAPL", "SCM"): 4})
    assert client.contracts.search_conid("AAPL") == 4


RY_BOTH = [{"conid": 8, "symbol": "RY", "description": "NYSE"}, {"conid": 111, "symbol": "RY", "description": "TSE"}]
RY_TSE = [{"conid": 111, "symbol": "RY", "description": "TSE"}]


def test_a_smart_search_tries_the_us_group_first_and_then_tse():
    client, _ = make({("post", "/iserver/secdef/search"): RY_BOTH})
    client.conid_cache = MemCache()
    assert client.contracts.search_conid("RY") == 8                    # a US listing beats TSE
    client, _ = make({("post", "/iserver/secdef/search"): RY_TSE})
    client.conid_cache = MemCache()
    assert client.contracts.search_conid("RY") == 111                  # only on TSE: SMART still finds it
    client.conid_cache = MemCache({("RY", "TSE"): 111, ("RY", "SCM"): 5})
    assert client.contracts.search_conid("RY") == 5                    # from the table: US group before TSE
    client.conid_cache = MemCache({("RY", "TSE"): 111})
    assert client.contracts.search_conid("RY") == 111 and client.contracts.search_conid("RY", "") == 111


def test_the_smart_priority_list_is_adjustable_and_a_named_exchange_is_never_widened():
    from ibweb.services.market import DEFAULT_EXCHANGES, smart_venues

    assert smart_venues() == (*DEFAULT_EXCHANGES, "TSE")
    assert smart_venues(("tse", "us", "TSE", "lse")) == ("TSE", *DEFAULT_EXCHANGES, "LSE")
    client, _ = make({("post", "/iserver/secdef/search"): RY_BOTH})
    client.conid_cache = MemCache()
    client.smart_priority = ("TSE", "US")
    assert client.contracts.search_conid("RY") == 111                  # TSE first now
    client, _ = make({("post", "/iserver/secdef/search"): RY_TSE})     # RY exists on TSE only
    client.conid_cache = MemCache()
    client.smart_priority = ("US",)
    assert client.contracts.search_conid("RY") is None                 # TSE is not in the list: not searched
    client.smart_priority = None
    client.conid_cache = MemCache()
    assert client.contracts.search_conid("RY", "NMS") is None          # a US venue by name: the US group only
    assert client.contracts.search_conid("RY", "LSE") is None          # any other name: that exchange only
    assert client.contracts.search_conid("RY", "TSE") == 111


def test_refresh_conids_downloads_each_exchange_into_the_cache():
    def rows(params, body):
        return [{"ticker": "A" + params["exchange"], "conid": 1, "exchange": params["exchange"]}, {"ticker": "", "conid": 2}]

    client, http = make({("get", "/trsrv/all-conids"): rows})
    client.conid_cache = MemCache()
    from ibweb.services.market import REFRESH_EXCHANGES

    expected = list(REFRESH_EXCHANGES)                    # NYSE (IBKR answers with the whole US group) and TSE
    assert expected == ["NYSE", "TSE"]
    assert client.contracts.refresh_conids() == {name: 2 for name in expected}
    assert [c[2]["exchange"] for c in http.calls] == expected
    assert client.conid_cache.saved == [("ATSE", "TSE", 1)]  # MemCache keeps the last batch
    http.calls.clear()
    assert client.contracts.refresh_conids(["TSE"]) == {"TSE": 2}
    assert [c[2]["exchange"] for c in http.calls] == ["TSE"]


@pytest.mark.parametrize("reply", [
    {"message": "response successful", "status_code": 200},      # an empty 200 body, as the HTTP layer reports it
    {"content": "not json"},
    "no contracts",
    ["junk", 5, None],                                            # a list, but nothing in it is a contract
    None,
])
def test_search_conid_treats_a_reply_that_is_not_a_list_of_contracts_as_not_found(reply):
    """0005 on SEHK: IBKR answered with no contracts, and the lookup died with 'str' object has no attribute 'get'."""
    client, http = make({("post", "/iserver/secdef/search"): reply})
    client.conid_cache = MemCache()
    assert client.contracts.search_conid("0005", "SEHK") is None
    assert client.conid_cache.misses == {("0005", "SEHK")}                       # remembered: IBKR is not asked again
    assert client.contracts.search_conid("0005", "SEHK") is None and len(http.calls) == 1


def test_search_conid_ignores_junk_rows_next_to_a_real_contract():
    client, _ = make({("post", "/iserver/secdef/search"): ["junk", {"conid": 5, "symbol": "5", "description": "SEHK"}]})
    client.conid_cache = MemCache()
    assert client.contracts.search_conid("5", "SEHK") == 5


def test_search_conid_remembers_a_miss_and_does_not_ask_ibkr_again():
    client, http = make({("post", "/iserver/secdef/search"): []})
    client.conid_cache = MemCache()
    assert client.contracts.search_conid("ZZZZ") is None
    assert client.conid_cache.misses == {("ZZZZ", "NYSE")}
    assert client.contracts.search_conid("ZZZZ") is None and len(http.calls) == 1
