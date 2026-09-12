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
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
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

    def __init__(self, downloader: Downloader | None = None, history_days: int = 150) -> None:
        self.downloader: Downloader = downloader or _yfinance_downloader
        self.history_days = history_days

    @staticmethod
    def row_key(symbol: str) -> str:
        """``2802.T`` -> ``2802`` (the key the sheet and dashboards use)."""
        return symbol.split(".")[0].strip().upper()

    def fetch_history(self, symbol: str) -> list[DailyBar]:
        try:
            bars = self.downloader(symbol, self.history_days)
        except YahooDataError:
            raise
        except Exception as exc:  # yfinance raises a zoo of exception types; all mean "no data"
            raise YahooDataError(f"Yahoo fetch failed for {symbol}: {exc}") from exc
        bars = sorted((b for b in bars if b.close_price > 0), key=lambda b: b.trading_day)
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
