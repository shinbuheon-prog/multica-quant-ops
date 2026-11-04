"""Yahoo Finance daily bars for exchanges Alpha Vantage's free tier does not cover.

Why this exists (2026-09-12)
----------------------------
The Cowork sheet's nine Tokyo-listed watchlist tickers (2802, 4004, 5801, 5802,
6268, 6324, 6503, 6674, 6762) return NA from GOOGLEFINANCE("TYO:xxxx") -- measured
on 2026-09-12, all nine -- and Alpha Vantage's free plan does not serve the Tokyo
exchange at all (measured 2026-09-05). Stooq is behind a JavaScript proof-of-work
challenge (see refresh_daily_prices.py). That leaves Yahoo Finance, which does
serve ``<code>.T`` symbols.

Honesty about the source
------------------------
Yahoo has no official, documented API. This provider goes through the ``yfinance``
package, which scrapes the same endpoints a browser uses; it breaks a few times a
year when Yahoo changes something and then recovers after a package update. This
module therefore never assumes success: every failure is a per-symbol
``YahooDataError`` that the caller turns into ``stale=true`` on the previous row
(the same degradation path as every other provider), and the run itself never
fails because Yahoo is down. Do not put this provider in front of anything that
must be right today -- it is a *daily close for a chart and a watchlist*, not a
trading feed.

Symbol convention
-----------------
The ticker list (``ops/tickers_jp.txt``) carries the Yahoo symbol with its
exchange suffix (``2802.T``). The *row key* written to the CSV is the bare code
(``2802``), because that is the key the Cowork sheet (``관심종목(가격전용)`` 티커
column) and the dashboards use. ``row_key()`` does that mapping; nothing else in
the pipeline needs to know Yahoo's suffix.

``fetch_history`` is what makes this provider more useful than a quote: Yahoo
returns the last N daily bars in one call, so a brand-new ticker gets ~100 days
of history on its first run instead of accumulating one row per day. The
history writer in refresh_daily_prices.py consumes it.

In-progress bars (2026-10-09)
-----------------------------
Yahoo's daily series includes *today's* bar while the session is still open.
The scheduled run is booked for 21:30 UTC but has started 3h09m-4h20m late on
every run measured (00:39-01:50 UTC, 2026-10-01..09) -- inside the Tokyo and
Korea sessions and around the Hong Kong / Shanghai open. Those partial bars were
written as closes with ``stale=false``, and the append-only history kept them:
2802's 10-08 row was 5305 at 05:26 UTC, 5290 at 06:23 UTC, and closed at 5293;
2802 and 5801 each had 9 of 167 history dates that differ from the closed
values. ``fetch_history`` therefore drops a bar until its market's close has
passed (``SESSION_CLOSE_UTC`` by symbol suffix, ``is_session_closed``).
tools/backfill_prices.py uses the same table.

Symbol overrides (2026-10-19, night_queue N11)
----------------------------------------------
PSTG had 0 rows in daily_prices.csv and 0 bars of history although it sat in
ops/tickers_us_po.txt since 2026-10-13. The 2026-10-15 run log (job 116170971759,
step "US price-only, Yahoo") says why: ``HTTP Error 404 ... "Quote not found for
symbol: PSTG"`` / ``$PSTG: No data found, symbol may be delisted``. Pure Storage
became Everpure and its NYSE ticker changed from PSTG to ``P`` on 2026-04-17
(company press release; listing and CUSIP unchanged). The ledgers still key the
issuer as PSTG (watchlist_priceonly.csv is human-owned, and renaming a ticker
touches four lists), so the collector keeps the list symbol as the row key and
asks Yahoo for the *current* symbol from ``ops/ledgers/yahoo_symbol_overrides.json``
(``{"PSTG": {"yahoo": "P", ...}}``). ``load_symbol_overrides`` reads it;
``YahooMarketDataProvider(overrides=...)`` applies it inside ``fetch_history`` so
``fetch_quote`` and the history writer both benefit; tools/backfill_prices.py
applies the same map. A missing file means no overrides -- never a failure.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any

from multica_quant_ops.data.providers.base import MarketDataProvider, MarketQuote


class YahooDataError(ValueError):
    """Yahoo returned nothing usable for a symbol (unknown symbol, empty frame, outage)."""


@dataclass(frozen=True)
class DailyBar:
    trading_day: date
    open_price: float
    high_price: float
    low_price: float
    close_price: float
    volume: int


# When a day's bar is final, in UTC, by Yahoo symbol suffix. Each is the latest
# close of the year (winter time where the market observes DST) plus the
# closing auction and a margin -- dropping a finished bar until the next run
# costs a day of latency, keeping an unfinished one writes a wrong close forever.
SESSION_CLOSE_UTC: dict[str, time] = {
    "": time(21, 0),  # US: 16:00 New York = 21:00 UTC in winter (20:00 in summer)
    ".T": time(7, 0),  # Tokyo: 15:30 JST = 06:30 UTC
    ".KS": time(7, 0),  # Korea KOSPI: 15:30 KST = 06:30 UTC
    ".KQ": time(7, 0),  # Korea KOSDAQ: same session
    ".HK": time(8, 30),  # Hong Kong: closing auction ends 16:10 HKT = 08:10 UTC
    ".SS": time(7, 30),  # Shanghai: 15:00 CST = 07:00 UTC (fixed-price after-hours to 15:30)
    ".SZ": time(7, 30),  # Shenzhen: same session
}
# A suffix not in the table is treated as closing at the very end of the UTC
# day: a finished bar may wait one run, an unfinished one is never kept.
UNKNOWN_SESSION_CLOSE_UTC = time(23, 59)


def session_close_utc(symbol: str) -> time:
    """``2802.T`` -> 07:00, ``AAPL`` -> 21:00. See ``SESSION_CLOSE_UTC``."""
    suffix = "." + symbol.rsplit(".", 1)[1].upper() if "." in symbol else ""
    return SESSION_CLOSE_UTC.get(suffix, UNKNOWN_SESSION_CLOSE_UTC)


def is_session_closed(symbol: str, trading_day: date, now: datetime) -> bool:
    """Has the session that produced ``trading_day``'s bar ended by ``now``?

    Every market in the table closes before 24:00 UTC on its own local date, so
    the bar's date and its close share one UTC date.
    """
    return now >= datetime.combine(trading_day, session_close_utc(symbol), tzinfo=UTC)


SYMBOL_OVERRIDES_PATH = Path("ops/ledgers/yahoo_symbol_overrides.json")


def load_symbol_overrides(path: Path | str = SYMBOL_OVERRIDES_PATH) -> dict[str, str]:
    """``{list symbol: Yahoo symbol}`` from the overrides ledger; ``{}`` when the file is absent.

    The file keeps the reason and source next to each entry (see the module docstring);
    only the ``yahoo`` field is used here. Keys are compared upper-cased, like
    ``load_ticker_list`` upper-cases the list.
    """
    path = Path(path)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    for key, value in data.items():
        if key.startswith("_"):
            continue
        yahoo = value.get("yahoo") if isinstance(value, Mapping) else value
        if isinstance(yahoo, str) and yahoo.strip():
            out[key.strip().upper()] = yahoo.strip()
    return out


def yahoo_symbol(symbol: str, overrides: Mapping[str, str]) -> str:
    """The symbol to ask Yahoo for: the override when the list symbol has one, else itself."""
    return overrides.get(symbol.strip().upper(), symbol)


# A "downloader" is anything that, given a Yahoo symbol and a number of calendar
# days, returns daily bars oldest-first. The default one uses yfinance; tests
# inject a fake so no network is touched.
Downloader = Callable[[str, int], list[DailyBar]]


def _yfinance_downloader(symbol: str, days: int) -> list[DailyBar]:
    try:
        import yfinance as yf  # imported lazily: only the JP step needs it
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise YahooDataError(
            "yfinance is not installed -- `pip install yfinance` (the workflow does this in the JP step)."
        ) from exc
    frame = yf.Ticker(symbol).history(period=f"{max(days, 5)}d", interval="1d", auto_adjust=False)
    bars: list[DailyBar] = []
    for index, row in frame.iterrows():
        close = _num(row.get("Close"))
        if close is None or close <= 0:
            continue
        bars.append(
            DailyBar(
                trading_day=index.date() if hasattr(index, "date") else date.fromisoformat(str(index)[:10]),
                open_price=_num(row.get("Open")) or close,
                high_price=_num(row.get("High")) or close,
                low_price=_num(row.get("Low")) or close,
                close_price=close,
                volume=int(_num(row.get("Volume")) or 0),
            )
        )
    return bars


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out:  # NaN
        return None
    return out


class YahooMarketDataProvider(MarketDataProvider):
    """Daily bars from Yahoo Finance for symbols like ``2802.T``.

    ``history_days`` is how far back ``fetch_history`` asks for (calendar days;
    Yahoo returns only trading days inside that window).
    """

    def __init__(
        self,
        downloader: Downloader | None = None,
        history_days: int = 150,
        clock: Callable[[], datetime] | None = None,
        overrides: Mapping[str, str] | None = None,
    ) -> None:
        self.downloader: Downloader = downloader or _yfinance_downloader
        self.history_days = history_days
        # {list symbol: Yahoo symbol} -- the row key stays the list symbol (see module docstring).
        self.overrides: dict[str, str] = dict(overrides or {})
        self.clock: Callable[[], datetime] = clock or (lambda: datetime.now(UTC))
        # (row key, trading day) of every in-progress bar dropped this run, for the run's log line.
        # A set: fetch_quote and the history writer each call fetch_history for the same symbol.
        self.dropped_partial: set[tuple[str, date]] = set()

    @staticmethod
    def row_key(symbol: str) -> str:
        """``2802.T`` -> ``2802`` (the key the sheet and dashboards use)."""
        return symbol.split(".")[0].strip().upper()

    def fetch_history(self, symbol: str) -> list[DailyBar]:
        asked = yahoo_symbol(symbol, self.overrides)
        try:
            bars = self.downloader(asked, self.history_days)
        except YahooDataError:
            raise
        except Exception as exc:  # yfinance raises a zoo of exception types; all mean "no data"
            raise YahooDataError(f"Yahoo fetch failed for {symbol}: {exc}") from exc
        bars = sorted((b for b in bars if b.close_price > 0), key=lambda b: b.trading_day)
        now = self.clock()
        while bars and not is_session_closed(symbol, bars[-1].trading_day, now):
            self.dropped_partial.add((self.row_key(symbol), bars.pop().trading_day))
        if not bars:
            raise YahooDataError(f"Yahoo returned no daily bars for {symbol}.")
        return bars

    def fetch_quote(self, symbol: str) -> MarketQuote:
        bars = self.fetch_history(symbol)
        last = bars[-1]
        prev_close = bars[-2].close_price if len(bars) >= 2 else last.close_price
        change = (last.close_price / prev_close - 1.0) if prev_close > 0 else 0.0
        return MarketQuote(
            symbol=symbol,
            latest_trading_day=last.trading_day,
            open_price=last.open_price,
            high_price=last.high_price,
            low_price=last.low_price,
            price=last.close_price,
            previous_close=prev_close,
            volume=last.volume,
            change_percent=change,
        )

    def fetch_daily_closes(self, symbol: str, limit: int) -> list[float]:
        return [b.close_price for b in self.fetch_history(symbol)][-limit:]
