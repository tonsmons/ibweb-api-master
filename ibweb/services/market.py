"""Market data, contract lookup and scanners."""
from __future__ import annotations

from ..errors import ValidationError
from ..exchanges import US_EXCHANGES, US_GROUP, US_SEARCH
from ..validation import csv_param, enum_value, require_id
from .base import Service

# Last price and volume: what the live collector turns into bars.
DEFAULT_SNAPSHOT_FIELDS = ("31", "87")
MISS_HOURS = 24  # a symbol that was not found is searched again only after this long
DEFAULT_EXCHANGES = US_GROUP  # the US group, tried in this order (the table is ibweb/exchanges.py)
# What refresh_conids() downloads when no list is given. IBKR answers a request for "NYSE" with the whole US group
# (everything in DEFAULT_EXCHANGES), so the US exchanges need not be listed one by one.
REFRESH_EXCHANGES = (US_SEARCH, "TSE")   # ("NYSE", "TSE")
# A blank or SMART exchange is searched in this order; the first listing found wins. "US" stands for
# DEFAULT_EXCHANGES, any other word is one exchange. A named exchange is never widened (see search_conid).
SMART_PRIORITY = ("US", "TSE")


def smart_venues(priority=None) -> tuple[str, ...]:
    """The exchanges a blank / SMART search tries, in order, from a priority list like ("US", "TSE", "LSE")."""
    venues: list[str] = []
    for item in priority or SMART_PRIORITY:
        word = str(item).strip().upper()
        for venue in (DEFAULT_EXCHANGES if word == "US" else (word,)):
            if venue and venue not in venues:
                venues.append(venue)
    return tuple(venues)


class MarketData(Service):
    def snapshot(
        self, contract_ids: list, fields=DEFAULT_SNAPSHOT_FIELDS, since: int | None = None
    ) -> list[dict]:
        """Snapshot rows keyed by field id ("31" last, "87" volume, "_updated" ms timestamp).
        The first call for a contract only subscribes; prices arrive on later calls.
        Pass fields=None for the gateway's defaults."""
        self.client.ready("iserver")
        rows = self.http.get(
            "/iserver/marketdata/snapshot",
            conids=csv_param(contract_ids), since=since, fields=csv_param(fields),
        )
        return rows if isinstance(rows, list) else []

    def market_history(
        self, contract_id: str, period: str, market_bar=None, exchange: str | None = None,
        outside_regular_trading_hours: bool = True, start_time: str | None = None, direction: int | None = None,
    ) -> dict:
        """Bars ({"data": [{"t","o","h","c","l","v"}], ...}). period: 30min, 8h, 1000d, 792w, 182m, 15y.

        `start_time` ("YYYYMMDD-HH:MM:SS", UTC) moves the END of the window into the past: with the default direction the reply is the newest bars up to that moment, at most 1000, and the last
        one starts 2 bars before it (the newest bar before the moment is left out). `direction=1` goes forward from it,
        to the end of that trading day only. Without `start_time` the window ends now."""
        self.client.ready("iserver")
        params = dict(conid=contract_id, period=period, bar=enum_value(market_bar), exchange=exchange,
                      outsideRth=outside_regular_trading_hours)
        if start_time:
            params["startTime"] = start_time
        if direction is not None:
            params["direction"] = direction
        return self.http.get("/iserver/marketdata/history", **params)

    def unsubscribe(self, contract_id: str) -> dict:
        return self.http.get(f"/iserver/marketdata/{require_id(contract_id, 'contract_id')}/unsubscribe")

    def unsubscribe_all(self) -> dict:
        return self.http.get("/iserver/marketdata/unsubscribeall")

    # ---- beta endpoints ----------------------------------------------------------------
    # Library API of the Client Portal beta gateway: part of the `ibc` name map (MIGRATION.md), tested against the
    # fake HTTP layer, but not called by the trading service. Kept on purpose; remove if ibweb is ever
    # trimmed to what the service uses.

    def market_history_beta(
        self, contract_id: str, period: str, market_bar=None, outside_regular_trading_hours: bool = True
    ) -> dict:
        return self.http.get(
            "/hmds/history",
            conid=contract_id, period=period, bar=enum_value(market_bar),
            outsideRth=outside_regular_trading_hours,
        )

    def snapshot_beta(self, contract_ids: list, fields=None) -> list[dict]:
        rows = self.http.get("/md/snapshot", conids=csv_param(contract_ids), fields=csv_param(fields))
        return rows if isinstance(rows, list) else []

    def scanner_beta(self, scanner: dict) -> dict:
        return self.http.post("/hmds/scanner", scanner)


class Contracts(Service):
    def contract_info(self, contract_id: str) -> dict:
        return self.http.get(f"/iserver/contract/{require_id(contract_id, 'contract_id')}/info")

    def contract_info_and_rules(self, contract_id: str, is_buy: bool = True) -> dict:
        conid = require_id(contract_id, "contract_id")
        return self.http.get(f"/iserver/contract/{conid}/info-and-rules", isBuy=is_buy)

    def contract_rules(self, contract_id: str, is_buy: bool = True) -> dict:
        conid = require_id(contract_id, "contract_id")
        return self.http.post("/iserver/contract/rules", {"conid": int(conid), "isBuy": is_buy})

    def contract_algos(
        self, contract_id: str, algos: str | None = None, add_description: str | None = None,
        add_params: str | None = None,
    ) -> list:
        conid = require_id(contract_id, "contract_id")
        return self.http.get(
            f"/iserver/contract/{conid}/algos",
            algos=algos, addDescription=add_description, addParams=add_params,
        )

    def search_symbol(self, symbol: str, name: bool = False, security_type: str | None = None) -> list:
        return self.http.post(
            "/iserver/secdef/search", {"symbol": symbol, "name": name, "secType": security_type}
        )

    def all_conids(self, exchange: str, asset_class: str = "STK") -> list:
        """Every contract on an exchange: [{"ticker", "conid", "exchange"}]."""
        if not exchange:
            raise ValidationError("exchange is required")
        return self.http.get("/trsrv/all-conids", exchange=exchange, assetClass=asset_class)

    def refresh_conids(self, exchanges=None, asset_class: str = "STK") -> dict[str, int]:
        """Download every contract of each exchange with all_conids() into the lookup table
        (default REFRESH_EXCHANGES: the US group plus TSE). It doesn't touch instruments; the
        service runs it daily through the `conids` collector.
        Returns {exchange: rows saved}. Needs the client's `conid_cache`."""
        exchanges = tuple(exchanges or REFRESH_EXCHANGES)
        cache = self.client.conid_cache
        if cache is None:
            raise ValidationError("refresh_conids needs a conid_cache on the client")
        counts = {}
        for exchange in exchanges:
            rows = self.all_conids(exchange, asset_class)
            cache.save(
                (row["ticker"], row.get("exchange") or exchange, row["conid"])
                for row in rows if isinstance(row, dict) and row.get("ticker") and row.get("conid")
            )
            counts[exchange] = len(rows)
        return counts

    def search_conid(
        self, symbol: str, exchange: str | None = None, max_age_hours: float | None = 24
    ) -> int | None:
        """Conid of a stock on an exchange. Without an exchange (blank or SMART) the venues of the client's
        `smart_priority` are tried in order, by default the US group of ibweb/exchanges.py (NYSE, the NASDAQ venues
        NMS and SCM, AMEX, ARCA...: a symbol is unique across them) and then TSE. A US venue named on its own searches the US
        group only, and any other named exchange only itself: a named lookup never falls back to another
        listing. Uses the daily lookup table when the client has one (`conid_cache`), otherwise
        search_symbol(); fresh results are saved. Table rows older than max_age_hours are ignored (None:
        any age). A miss is remembered under the first venue tried."""
        symbol = symbol.strip().upper()
        exchange = (exchange or "").strip().upper()
        if not exchange:
            wanted = smart_venues(getattr(self.client, "smart_priority", None))
        elif exchange in US_EXCHANGES:  # NYSE, NMS, SCM... are one group (a frozenset: one lookup)
            wanted = DEFAULT_EXCHANGES
        else:
            wanted = (exchange,)
        cache = self.client.conid_cache
        if cache is not None:
            for venue in wanted:
                conid = cache.get(symbol, venue, max_age_hours=max_age_hours)
                if conid is not None:
                    return conid
            if cache.get_miss(symbol, wanted[0], MISS_HOURS):
                return None  # searched recently and nothing there: don't ask IBKR again yet
        found = {}  # one conid per exchange
        reply = self.search_symbol(symbol, security_type="STK")
        # A symbol IBKR does not know can come back as an empty 200 reply, which the HTTP layer turns into a small dict
        # ({"message": "response successful", ...}): looping over it gave strings and `'str' object has no attribute
        # 'get'` (dry run 01: 0005 on SEHK; IBKR lists Hong Kong stocks as 5). Only a list of dicts holds contracts;
        # anything else is "not found", remembered below like an empty list.
        rows = [row for row in reply if isinstance(row, dict)] if isinstance(reply, list) else []
        for row in rows:
            if str(row.get("symbol", "")).upper() != symbol or not row.get("conid"):
                continue
            venue = str(row.get("description") or "").strip().upper()  # listing exchange: NYSE, TSE...
            if venue:
                found.setdefault(venue, int(row["conid"]))
        if cache is not None and found:
            cache.save((symbol, venue, conid) for venue, conid in found.items())
        conid = next((found[venue] for venue in wanted if venue in found), None)
        if cache is not None and conid is None:
            cache.save_miss(symbol, wanted[0])  # wanted[0] stands for the whole group
        return conid

    def search_stocks(self, symbols: list[str]) -> dict:
        return self.http.get("/trsrv/stocks", symbols=",".join(symbols))

    def search_futures(self, symbols: list[str]) -> dict:
        return self.http.get("/trsrv/futures", symbols=",".join(symbols))

    def search_multiple_contracts(self, contract_ids: list[int]) -> list:
        return self.http.post("/trsrv/secdef", {"conids": contract_ids})

    def trading_schedule(self, asset_class: str, symbol: str, exchange: str | None = None) -> dict:
        return self.http.get(
            "/trsrv/secdef/schedule", assetClass=asset_class, symbol=symbol, exchange=exchange
        )

    def secdef_strikes(self, contract_id: str, sectype: str, month: str, exchange: str | None = None) -> dict:
        conid = require_id(contract_id, "contract_id")
        return self.http.get(
            "/iserver/secdef/strikes", conid=conid, sectype=sectype, month=month, exchange=exchange
        )

    def secdef_info(
        self, contract_id: str, sectype: str, month: str | None = None, exchange: str | None = None,
        strike: str | None = None, right: str | None = None,
    ) -> list:
        conid = require_id(contract_id, "contract_id")
        return self.http.get(
            "/iserver/secdef/info",
            conid=conid, sectype=sectype, month=month, exchange=exchange, strike=strike, right=right,
        )

    def currency_pairs(self, currency: str) -> dict:
        return self.http.get("/iserver/currency/pairs", currency=currency)


class Scanners(Service):
    def scanners(self) -> dict:
        """Scanner parameters: instruments, locations, filters."""
        return self.http.get("/iserver/scanner/params")

    def run_scanner(self, scanner: dict) -> dict:
        if not isinstance(scanner, dict) or not scanner:
            raise ValidationError(f"scanner must be a non-empty dict, got {type(scanner).__name__}")
        return self.http.post("/iserver/scanner/run", scanner)
