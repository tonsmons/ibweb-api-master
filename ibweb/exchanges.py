"""Everything the project knows about an IBKR exchange name and the market it trades in, in ONE place.

Two tables:
  * MARKETS: one row per trading place (New York, Toronto, Hong Kong, London ...): its name, IANA time zone, regular
    session hours and extended (pre- / after-market) hours. Several exchanges share one market: NYSE, NMS, ARCA ... all
    trade on New York's clock and hours.
  * EXCHANGES: one row per IBKR exchange name: its market, cash currency, calendar, US group, letter, export folder.

Add or change a market or an exchange here; every other list is derived below. It imports nothing from the rest of
`ibweb`, so any module can use it.
"""
from __future__ import annotations

from typing import NamedTuple


class Market(NamedTuple):
    """A trading place: the clock and the hours its exchanges share. Times are local "HH:MM", Monday to Friday, start
    included, end not. The hours are the fallback when exchange_calendars is not installed or has no calendar for the
    exchange (then holidays and early closes are not known)."""
    name: str                                   # for texts: "New York"
    zone: str                                   # IANA time zone: export times, the trading-hours filter, the schedule
    sessions: tuple[tuple[str, str], ...] = ()  # the regular session(s); () = not known: no filter, always fetched
    extended: tuple[str, str] | None = None     # pre-market start, after-market end, for outside_rth; None = none


NEW_YORK = Market("New York", "America/New_York", (("09:30", "16:00"),), extended=("04:00", "20:00"))
TORONTO = Market("Toronto", "America/Toronto", (("09:30", "16:00"),))
HONG_KONG = Market("Hong Kong", "Asia/Hong_Kong", (("09:30", "12:00"), ("13:00", "16:00")))   # lunch break 12:00-13:00
LONDON = Market("London", "Europe/London", (("08:00", "16:30"),))
SYDNEY = Market("Sydney", "Australia/Sydney")       # hours not entered yet: export times only, no hours filter
SINGAPORE = Market("Singapore", "Asia/Singapore")   # hours not entered yet: export times only, no hours filter
MARKETS: tuple[Market, ...] = (NEW_YORK, TORONTO, HONG_KONG, LONDON, SYDNEY, SINGAPORE)


class Exchange(NamedTuple):
    name: str                      # IBKR's name, as stored in instruments.exchange
    currency: str | None = None    # the cash a smart order sizes on; None: give `currency` yourself (LSE quotes in pence)
    market: Market | None = None   # where it trades: zone and hours (MARKETS); None = no zone, no hours (always open)
    calendar: str | None = None    # exchange_calendars name, for the gap check and the trading-hours filter
    us: bool = False               # part of the US group: a blank / SMART exchange searches it, "no exchange" means it
    letter: str | None = None      # one-letter shorthand a person may type (resolve_exchange): T = TSE
    folder: str | None = None      # the export folder when it is not `name` (NMS and SCM files go in NASDAQ/)

    @property
    def zone(self) -> str | None:
        """The IANA time zone of its market."""
        return self.market.zone if self.market else None


# The US rows come first and IN THE ORDER a conid search tries them and a listing is preferred: NYSE first (a miss is
# remembered under it).
# A letter is input shorthand only (UI, CLI, API): resolve_exchange turns it into `name` at once, and only the name is
# ever stored or sent to IBKR. Every exchange has one; free letters: F H J K P Q W Z.
# NASDAQ is not a row (owner's choice, 2026-11-12): N means NMS, the name NASDAQ stocks are stored under. An exchange
# called NASDAQ is then unknown here: not in the US group (a US search does not try it), no currency, zone or calendar.
EXCHANGES: tuple[Exchange, ...] = (
    Exchange("NYSE", "USD", NEW_YORK, "XNYS", us=True, letter="Y"),
    Exchange("NMS", "USD", NEW_YORK, "XNAS", us=True, letter="N", folder="NASDAQ"),   # NASDAQ National Market (NVDA, AAPL)
    Exchange("SCM", "USD", NEW_YORK, "XNAS", us=True, letter="M", folder="NASDAQ"),   # NASDAQ SmallCap
    Exchange("AMEX", "USD", NEW_YORK, "XNYS", us=True, letter="X"),
    Exchange("ARCA", "USD", NEW_YORK, "XNYS", us=True, letter="A"),
    Exchange("BATS", "USD", NEW_YORK, "XNYS", us=True, letter="B"),
    # Exchange("NASDAQ", "USD", NEW_YORK, "XNAS", us=True, letter="N"),
    Exchange("ISLAND", "USD", NEW_YORK, "XNAS", us=True, letter="D"),
    Exchange("CBOE", "USD", NEW_YORK, us=True, letter="C"),
    Exchange("IEX", "USD", NEW_YORK, us=True, letter="E"),
    # Texas Stock Exchange: a US listing venue (26 rows in conid_lookup, 2026-11-12). Last in the US group, so a symbol
    # listed elsewhere too keeps that listing. US session hours, so New York; exchange_calendars has no calendar for it.
    Exchange("TXSE", "USD", NEW_YORK, us=True, letter="R"),
    Exchange("TSE", "CAD", TORONTO, "XTSE", letter="T"),
    Exchange("VENTURE", "CAD", TORONTO, letter="V"),
    Exchange("SEHK", "HKD", HONG_KONG, "XHKG", letter="S"),
    Exchange("ASX", "AUD", SYDNEY, letter="U"),
    Exchange("SGX", "SGD", SINGAPORE, letter="G"),
    Exchange("LSE", None, LONDON, "XLON", letter="L"),   # prices in pence (GBX), cash in pounds: no automatic currency
    # Metals futures: not a stock listing, so not in the US group; no market, because New York's stock hours would cut
    # its nearly round-the-clock session out of an export and out of the history schedule.
    Exchange("COMEX", "USD", letter="O"),
    Exchange("IDEALPRO", letter="I"),                    # IBKR's forex venue: no currency, market or calendar of its own
)
LETTER_HELP = " ".join(f"{row.letter}={row.name}" for row in EXCHANGES if row.letter)   # for --help texts

BY_NAME: dict[str, Exchange] = {row.name: row for row in EXCHANGES}

# The derived lists. Each is built once, at import; a lookup is one dict / frozenset access.
CURRENCY: dict[str, str] = {row.name: row.currency for row in EXCHANGES if row.currency}
MARKET_OF: dict[str, Market] = {row.name: row.market for row in EXCHANGES if row.market}   # exchange -> its market
ZONES: dict[str, str] = {name: market.zone for name, market in MARKET_OF.items()}
CALENDARS: dict[str, str] = {row.name: row.calendar for row in EXCHANGES if row.calendar}
FOLDERS: dict[str, str] = {row.name: row.folder for row in EXCHANGES if row.folder}
LETTERS: dict[str, str] = {row.letter: row.name for row in EXCHANGES if row.letter}
US_GROUP: tuple[str, ...] = tuple(row.name for row in EXCHANGES if row.us)    # ordered: the conid search order
US_EXCHANGES: frozenset[str] = frozenset(US_GROUP)
US_OR_SMART: frozenset[str] = US_EXCHANGES | {"SMART"}                       # "the US listing" of an instrument
US_SEARCH = US_GROUP[0]   # pass this to search_conid for "the US group only": any US venue searches the whole group
US_LISTING = US_GROUP[0]  # the exchange whose market a blank / SMART exchange trades in (NYSE: New York hours)
