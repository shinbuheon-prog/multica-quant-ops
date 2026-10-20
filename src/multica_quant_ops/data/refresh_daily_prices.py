"""Daily batch price refresh for the full ticker universe.

This is the deterministic, network-dependent counterpart to the low-frequency
same-day preparation flow: it is meant to run once a day (see
`.github/workflows/refresh-daily-prices.yml`), independent of whether a
Cowork session happens to be open, which is what fixes the price-staleness
gap described in docs/FUNDAMENTALS_INTEGRATION.md section 5-4.

Design point (section 9-3 of that doc): one bad ticker must never fail the
whole run. Each symbol is fetched independently; on failure the previous
row is carried forward and flagged `stale=true` rather than dropped, so a
transient provider hiccup degrades gracefully instead of blanking a price.

Provider history (see docs/FUNDAMENTALS_INTEGRATION.md 9-3, 9-6..9-12):
Stooq was the original choice specifically because it needed no key, but by
2026-09 it requires passing a JavaScript proof-of-work challenge that only a
real browser's JS engine can complete -- automating that is bot-detection
bypass, which this project does not do, so the default provider is now
Alpha Vantage (`--provider alphavantage`, the default). A free-tier key is
roughly 25 calls/day, well under 44 tickers, so a run only *attempts*
`--batch-size` tickers (default 20 -- always 20, regardless of how many
`ALPHAVANTAGE_API_KEY_2`, `_3`, ... keys are registered, see 9-12) and
rotates through the ticker list across runs via a persisted cursor file --
every ticker gets refreshed roughly every couple of days rather than daily.
Extra keys give `MultiKeyAlphaVantageProvider` backup capacity *within* that
fixed 20-ticker batch (falling through to the next key once the current one
gets rejected, whether our own local tracker predicted it or not), but they
deliberately do not raise `--batch-size` itself -- a real run with 3 keys
showed only ~25 calls/day actually succeeding in total, not 75 (9-12), and
assuming otherwise would silently starve whichever tickers land after that
real cutoff every single day. `--provider stooq` is kept available (with
the same-day-flow degrade-per-ticker behavior) in case Stooq's requirement
changes again.
"""

import argparse
import csv
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from multica_quant_ops.data.providers.alphavantage import (
    AlphaVantageMarketDataProvider,
    MultiKeyAlphaVantageProvider,
)
from multica_quant_ops.data.providers.base import MarketDataProvider
from multica_quant_ops.data.providers.stooq import StooqDataError, StooqMarketDataProvider
from multica_quant_ops.data.providers.usage import (
    DailyCallLimitExceededError,
    ProviderRateLimitError,
)
from multica_quant_ops.data.providers.yahoo import (
    YahooDataError,
    YahooMarketDataProvider,
    load_symbol_overrides,
)

CSV_FIELDS = [
    "ticker",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "updated_at",
    "source",
    "stale",
    # Added 2026-09-12 with the Yahoo/Tokyo step: readers index columns by header
    # name (Apps Script fetchGithubDailyPrices_, the Cowork mirror), so appending
    # a column is backward compatible; rows written before this column exist are
    # read back with currency "" (unknown), never a guessed value.
    "currency",
]

# ── Price history (2026-09-12) ─────────────────────────────────────────────────
# daily_prices.csv holds one row per ticker: the latest close. That is enough for
# the sheet's "current price" tier but useless for anything that needs a series
# (50-day averages, the Cowork pipeline's prices_av/ panel). The history file
# accumulates every successfully fetched bar, append-only, in EXACTLY the schema
# the Cowork session's s0_prices_av_sync.py --import already accepts
# (ticker,timestamp,open,high,low,close,volume) so the daily Cowork routine can
# mirror it into Drive without a converter. Stale (carried-forward) rows are never
# written to history -- history is what actually happened, not what we assumed.
HISTORY_FIELDS = ["ticker", "timestamp", "open", "high", "low", "close", "volume"]
HISTORY_MAX_ROWS_PER_TICKER = 400


@dataclass(frozen=True)
class PriceRow:
    ticker: str
    trading_day: date
    open_price: float
    high_price: float
    low_price: float
    close_price: float
    volume: int
    updated_at: datetime
    source: str
    stale: bool
    currency: str = ""

    def to_csv_row(self) -> dict[str, str]:
        return {
            "ticker": self.ticker,
            "date": self.trading_day.isoformat(),
            "open": f"{self.open_price:.4f}",
            "high": f"{self.high_price:.4f}",
            "low": f"{self.low_price:.4f}",
            "close": f"{self.close_price:.4f}",
            "volume": str(self.volume),
            "updated_at": self.updated_at.isoformat(),
            "source": self.source,
            "stale": "true" if self.stale else "false",
            "currency": self.currency,
        }

    @classmethod
    def from_csv_row(cls, row: dict[str, str]) -> "PriceRow":
        return cls(
            ticker=row["ticker"],
            trading_day=date.fromisoformat(row["date"]),
            open_price=float(row["open"]),
            high_price=float(row["high"]),
            low_price=float(row["low"]),
            close_price=float(row["close"]),
            volume=int(row["volume"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            source=row["source"],
            stale=row["stale"].strip().lower() == "true",
            currency=(row.get("currency") or "").strip(),
        )


def load_ticker_list(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(
            f"Ticker list not found at {path}. Populate it (one ticker per line, "
            f"'#' comments allowed) before running the daily refresh."
        )
    tickers: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        tickers.append(stripped.upper())
    return tickers


def load_existing_prices(path: Path) -> dict[str, PriceRow]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return {row["ticker"]: PriceRow.from_csv_row(row) for row in reader}


# Failures that mean "the provider refused to serve *anyone* right now" (the
# day's quota is gone), as opposed to "this one symbol has no data". The
# first kind says nothing about the ticker -- it was never really tried --
# so it must not cost that ticker its place in the rotation (see
# `next_cursor_after`).
QUOTA_ERRORS: tuple[type[Exception], ...] = (DailyCallLimitExceededError, ProviderRateLimitError)


def next_cursor_after(
    batch_start: int, n_tickers: int, batch: list[str], quota_failed: list[str], planned_next: int
) -> int:
    """Where the next run should start.

    Normally that is `planned_next` (the end of this batch). But if the
    provider's daily quota ran out partway through, every ticker from the
    first quota-refused one onward was skipped, not fetched -- so the next
    run starts *there* and retries them first. 2026-10-07: all 20 of a batch
    were refused by Alpha Vantage's daily limit on the first call, the cursor
    advanced anyway, and FORM..LHX then waited a full rotation (stale since
    10-01) while the cursor went round again.

    Only quota refusals hold the cursor. A per-symbol failure (no data,
    delisted, malformed) still advances it -- otherwise one dead ticker
    would pin the rotation on itself forever.
    """
    if not quota_failed or n_tickers <= 0:
        return planned_next
    first = min(batch.index(t) for t in quota_failed if t in batch)
    return (batch_start + first) % n_tickers


def select_ticker_batch(tickers: list[str], cursor: int, batch_size: int) -> tuple[list[str], int]:
    """Pick the next `batch_size` tickers starting at `cursor`, wrapping
    around the list, and return (this run's tickers, the cursor to persist
    for the next run).

    This is how a free-tier daily call quota turns into "every ticker gets
    refreshed roughly every len(tickers)/batch_size runs" instead of
    "daily" -- see the module docstring and docs/FUNDAMENTALS_INTEGRATION.md
    9-10.
    """
    if not tickers or batch_size <= 0:
        return [], cursor
    n = len(tickers)
    start = cursor % n
    size = min(batch_size, n)
    batch = [tickers[(start + i) % n] for i in range(size)]
    next_cursor = (start + size) % n
    return batch, next_cursor


def expected_trading_day(now: datetime, close_utc: time) -> date:
    """The latest weekday whose session close (`close_utc`) is already behind `now`.

    2026-10-09: the first Yahoo run for the US list (01:20 UTC, i.e. the evening
    of 10-08 in New York) got 10-07 as the last bar for all 70 tickers and still
    printed "70/70 fresh" -- `fresh` only means "the provider answered", not
    "the provider answered with the latest session". This is the date a fresh
    row *should* carry. No holiday calendar: on a market holiday this expects a
    day that never traded, so the check can only over-warn, never under-warn.
    """
    day = now.astimezone(UTC).date()
    while True:
        if day.weekday() < 5 and now >= datetime.combine(day, close_utc, tzinfo=UTC):
            return day
        day -= timedelta(days=1)


def parse_close_utc(text: str) -> time:
    """'21:00' -> time(21, 0). Raises ValueError on anything else."""
    hh, _, mm = text.partition(":")
    return time(int(hh), int(mm or 0))


def select_not_fresh(
    tickers: list[str],
    existing: Mapping[str, "PriceRow"],
    key_of: Any,
    limit: int | None,
    expected: date | None = None,
) -> list[str]:
    """Tickers in `tickers` whose current row is missing, stale, or older than
    the newest fresh row among them -- oldest first, at most `limit`. With
    `expected`, a row older than that trading day also counts as not fresh
    (so a whole list that came back one session late is still backed up).

    This is the backup pass (`--only-stale`, 2026-10-08): the US list is now
    fetched from Yahoo for all 70 tickers every day, and Alpha Vantage only
    fills whatever Yahoo could not. Oldest-first (ties in list order) means a
    multi-day Yahoo outage still cycles through every ticker within AV's daily
    quota instead of re-fetching the same first N forever.
    """
    rows = {t: existing.get(key_of(t)) for t in tickers}
    fresh_days = [r.trading_day for r in rows.values() if r is not None and not r.stale]
    newest = max(fresh_days) if fresh_days else None

    def behind(row: "PriceRow | None") -> bool:
        return (
            row is None
            or row.stale
            or (newest is not None and row.trading_day < newest)
            or (expected is not None and row.trading_day < expected)
        )

    def day_of(row: "PriceRow | None") -> date:
        return row.trading_day if row is not None else date.min

    picked = [(i, t) for i, t in enumerate(tickers) if behind(rows[t])]
    picked.sort(key=lambda it: (day_of(rows[it[1]]), it[0]))
    out = [t for _, t in picked]
    return out if limit is None else out[: max(limit, 0)]


def load_cursor(path: Path) -> int:
    if not path.exists():
        return 0
    text = path.read_text(encoding="utf-8").strip()
    try:
        return int(text)
    except ValueError:
        return 0


def save_cursor(path: Path, cursor: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(cursor), encoding="utf-8")


def collect_alphavantage_api_keys(env: Mapping[str, str] = os.environ) -> list[str]:
    """`ALPHAVANTAGE_API_KEY` plus any `ALPHAVANTAGE_API_KEY_2`,
    `_3`, ... found in order (see docs/FUNDAMENTALS_INTEGRATION.md 9-11).
    Stops at the first missing/blank suffix, so keys must be numbered
    contiguously from 2. Each should be a key *dedicated* to this workflow
    (see the workflow file's header comment) -- sharing one with another
    flow just moves the quota-collision problem instead of solving it.
    """
    keys: list[str] = []
    primary = env.get("ALPHAVANTAGE_API_KEY")
    if primary:
        keys.append(primary)
    index = 2
    while True:
        extra = env.get(f"ALPHAVANTAGE_API_KEY_{index}")
        if not extra:
            break
        keys.append(extra)
        index += 1
    return keys


def usage_file_for_key(base: Path, key_index: int) -> Path:
    """Each Alpha Vantage key needs its own usage-tracking file -- sharing
    one file across keys would conflate independent quotas into a single
    (wrong) count. Key 1 keeps the original path unchanged (so single-key
    setups, and history already on disk, are untouched); key N>=2 gets a
    sibling file named `<stem>_<N><suffix>`.
    """
    if key_index <= 1:
        return base
    return base.with_name(f"{base.stem}_{key_index}{base.suffix}")


def refresh_prices(
    tickers: list[str],
    provider: MarketDataProvider,
    existing: dict[str, PriceRow],
    now: datetime,
    source_name: str = "stooq",
    currency: str = "",
    quota_failed: list[str] | None = None,
) -> tuple[dict[str, PriceRow], list[tuple[str, str]]]:
    """Fetch a fresh quote per ticker; fall back to the previous row on failure.

    Returns the merged {ticker: PriceRow} map and a list of (ticker, reason)
    failures so the caller can surface them (log, alert) without the run
    itself failing. If `quota_failed` is given, tickers whose failure was a
    provider quota refusal (`QUOTA_ERRORS`) are appended to it in order.
    """
    results: dict[str, PriceRow] = {}
    failures: list[tuple[str, str]] = []
    # The row key is the ticker as the sheet knows it. Yahoo symbols carry an
    # exchange suffix (2802.T) that must not leak into the CSV -- the provider
    # says how to strip it; every other provider uses the symbol as-is.
    key_of = getattr(provider, "row_key", None) or (lambda symbol: symbol)

    for ticker in tickers:
        key = key_of(ticker)
        try:
            quote = provider.fetch_quote(ticker)
            results[key] = PriceRow(
                ticker=key,
                trading_day=quote.latest_trading_day,
                open_price=quote.open_price,
                high_price=quote.high_price,
                low_price=quote.low_price,
                close_price=quote.price,
                volume=quote.volume,
                updated_at=now,
                source=source_name,
                stale=False,
                currency=currency,
            )
        except (StooqDataError, YahooDataError, ValueError) as exc:
            failures.append((ticker, str(exc)))
            if quota_failed is not None and isinstance(exc, QUOTA_ERRORS):
                quota_failed.append(ticker)
            previous = existing.get(key)
            if previous is not None:
                results[key] = replace(previous, stale=True)

    return results, failures


def load_history(path: Path) -> dict[tuple[str, str], list[str]]:
    """{(ticker, date): row} from the append-only history file (missing file = empty)."""
    if not path.exists():
        return {}
    out: dict[tuple[str, str], list[str]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        head = next(reader, None)
        if head is None:
            return {}
        if [c.strip() for c in head] != HISTORY_FIELDS:
            raise ValueError(
                f"History file {path} has header {head}, expected {HISTORY_FIELDS} -- "
                "refusing to append to a file whose shape we do not recognise."
            )
        for row in reader:
            if len(row) != len(HISTORY_FIELDS) or not row[0].strip() or not row[1].strip():
                continue
            out[(row[0].strip(), row[1].strip())] = [c.strip() for c in row]
    return out


def append_history(
    path: Path,
    rows: dict[str, PriceRow],
    provider: MarketDataProvider,
    tickers: list[str],
) -> int:
    """Append today's fetched bars (and, for providers that can, the last
    ~100 bars) to the history file. Dedupes on (ticker, date); never rewrites
    a date that is already there -- a correction from the provider does not
    silently overwrite history, it would show up as a mismatch when someone
    compares. Returns the number of new rows.
    """
    history = load_history(path)
    before = len(history)
    key_of = getattr(provider, "row_key", None) or (lambda symbol: symbol)
    fetch_history = getattr(provider, "fetch_history", None)

    for ticker in tickers:
        key = key_of(ticker)
        row = rows.get(key)
        if row is None or row.stale:
            continue  # nothing real was fetched for this ticker today
        bars: list[Any] = []
        if fetch_history is not None:
            try:
                bars = list(fetch_history(ticker))
            except Exception:  # history is a bonus; the quote row below is the guarantee
                bars = []
        for bar in bars:
            k = (key, bar.trading_day.isoformat())
            if k not in history:
                history[k] = [
                    key,
                    bar.trading_day.isoformat(),
                    f"{bar.open_price:.4f}",
                    f"{bar.high_price:.4f}",
                    f"{bar.low_price:.4f}",
                    f"{bar.close_price:.4f}",
                    str(int(bar.volume)),
                ]
        k = (key, row.trading_day.isoformat())
        if k not in history:
            history[k] = [
                key,
                row.trading_day.isoformat(),
                f"{row.open_price:.4f}",
                f"{row.high_price:.4f}",
                f"{row.low_price:.4f}",
                f"{row.close_price:.4f}",
                str(int(row.volume)),
            ]

    # Cap per ticker (newest kept) so the file cannot grow without bound.
    by_ticker: dict[str, list[list[str]]] = {}
    for (ticker, _day), r in history.items():
        by_ticker.setdefault(ticker, []).append(r)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HISTORY_FIELDS)
        for ticker in sorted(by_ticker):
            kept = sorted(by_ticker[ticker], key=lambda r: r[1])[-HISTORY_MAX_ROWS_PER_TICKER:]
            for r in kept:
                writer.writerow(r)
    return len(history) - before


def write_prices_csv(path: Path, rows: dict[str, PriceRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for ticker in sorted(rows):
            writer.writerow(rows[ticker].to_csv_row())


def run(
    tickers_file: Path,
    output_file: Path,
    provider: MarketDataProvider | None = None,
    api_key: str | None = None,
    cursor_file: Path | None = None,
    batch_size: int | None = None,
    source_name: str = "stooq",
    currency: str = "",
    history_file: Path | None = None,
    only_stale: bool = False,
    expect_close_utc: time | None = None,
    now: datetime | None = None,
) -> int:
    provider = provider or StooqMarketDataProvider(api_key=api_key)
    tickers = load_ticker_list(tickers_file)
    existing = load_existing_prices(output_file)
    now = now or datetime.now(UTC)
    expected = expected_trading_day(now, expect_close_utc) if expect_close_utc is not None else None

    rotating = not only_stale and cursor_file is not None and batch_size is not None
    cursor = 0
    if only_stale:
        key_of_sel = getattr(provider, "row_key", None) or (lambda symbol: symbol)
        candidates = select_not_fresh(tickers, existing, key_of_sel, None, expected)
        batch, next_cursor = candidates[: batch_size if batch_size is not None else len(candidates)], None
        print(
            f"--only-stale: {len(candidates)}/{len(tickers)} ticker(s) not fresh; "
            f"attempting {len(batch)} (oldest first)."
        )
        if not batch:
            print("Nothing to back up -- every ticker already has a fresh row.")
            return 0
    elif rotating:
        assert cursor_file is not None and batch_size is not None  # narrowed by `rotating`
        cursor = load_cursor(cursor_file)
        batch, next_cursor = select_ticker_batch(tickers, cursor, batch_size)
    else:
        batch, next_cursor = tickers, None

    quota_failed: list[str] = []
    batch_results, failures = refresh_prices(
        batch, provider, existing, now, source_name=source_name, currency=currency,
        quota_failed=quota_failed,
    )
    # Tickers outside this run's batch keep whatever row they already had --
    # they're not "failed", just not due for a refresh yet under rotation.
    merged = {**existing, **batch_results}
    write_prices_csv(output_file, merged)
    if history_file is not None:
        added = append_history(history_file, batch_results, provider, batch)
        print(f"History: +{added} new bar(s) -> {history_file}")

    if rotating:
        assert cursor_file is not None and next_cursor is not None
        planned = next_cursor
        next_cursor = next_cursor_after(
            cursor % len(tickers) if tickers else 0, len(tickers), batch, quota_failed, planned
        )
        save_cursor(cursor_file, next_cursor)
        if next_cursor != planned:
            print(
                f"Cursor held at {next_cursor} (not {planned}): the provider's daily quota refused "
                f"{len(quota_failed)} ticker(s) starting at {quota_failed[0]}, so the next run retries them first."
            )

    # `batch_results` also holds the carried-forward (stale) rows, so it is not
    # "how many were refreshed" -- count fresh and kept-previous separately.
    # 2026-10-07 printed "Refreshed 20/20" for a batch where all 20 were refused.
    fresh = sum(1 for row in batch_results.values() if not row.stale)
    kept = len(batch_results) - fresh
    print(
        f"Fetched {fresh}/{len(batch)} fresh in this run's batch, "
        f"{kept} kept the previous price (stale), {len(batch) - len(batch_results)} have none -> {output_file}"
    )
    dropped = sorted(getattr(provider, "dropped_partial", ()))
    if dropped:
        # Yahoo serves today's bar while the session is still open (providers/yahoo.py
        # "In-progress bars"); those rows keep yesterday's close instead.
        days = sorted({str(day) for _, day in dropped})
        print(
            f"Dropped {len(dropped)} in-progress bar(s) dated {', '.join(days)} -- "
            "their market had not closed yet; the previous closed bar was used."
        )
    if expected is not None:
        late = sorted(t for t, row in batch_results.items() if not row.stale and row.trading_day < expected)
        print(
            f"Expected trading day {expected} (close {expect_close_utc:%H:%M} UTC): "
            f"{len(late)}/{fresh} fresh row(s) carry an older date."
        )
        if late:
            # Annotation only, like the one below. The --only-stale backup pass with
            # the same --expect-close-utc retries these.
            days = sorted({str(batch_results[t].trading_day) for t in late})
            print(
                f"::warning title=Prices older than expected ({source_name})::{len(late)} ticker(s) "
                f"answered with {', '.join(days)} instead of {expected}: {' '.join(late[:15])}"
                + (" ..." if len(late) > 15 else "")
            )
    if batch and fresh == 0:
        # Annotation only: the workflow's later steps (other markets, the commit)
        # must still run, so this never changes the exit code.
        print(
            f"::warning title=No fresh prices ({source_name})::all {len(batch)} ticker(s) in this batch "
            f"failed -- first reason: {failures[0][1] if failures else 'unknown'}"
        )
    if rotating and batch_size is not None and len(batch) < len(tickers):
        print(
            f"Batch covered {len(batch)}/{len(tickers)} tickers total "
            f"(rotating via {cursor_file} -- see docs/FUNDAMENTALS_INTEGRATION.md 9-10)."
        )
    if failures:
        print(f"{len(failures)} ticker(s) fell back to the previous price (stale=true):")
        for ticker, reason in failures:
            print(f"  {ticker}: {reason}")

    key_of = getattr(provider, "row_key", None) or (lambda symbol: symbol)
    missing_overall = [t for t in tickers if key_of(t) not in merged]
    if missing_overall:
        print(
            f"{len(missing_overall)} ticker(s) have no price at all yet "
            f"(never successfully fetched): {missing_overall}"
        )

    usage = getattr(provider, "last_usage_snapshot", None)
    if usage is not None:
        print(
            f"Provider usage today ({usage.date}): {usage.used_calls}/{usage.daily_limit} "
            f"calls used, {usage.remaining_calls} remaining."
        )

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tickers-file",
        type=Path,
        default=Path("ops/tickers.txt"),
        help="Newline-separated ticker list ('#' comments allowed).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("ops/prices/daily_prices.csv"),
        help="CSV file to write/update.",
    )
    parser.add_argument(
        "--provider",
        choices=["alphavantage", "stooq", "yahoo"],
        default="alphavantage",
        help=(
            "Which market data provider to use. alphavantage (default) requires "
            "ALPHAVANTAGE_API_KEY and rotates through the ticker list under its "
            "free-tier daily call cap (see --batch-size). stooq requires no key "
            "but as of 2026-09 fails a JavaScript bot-verification challenge from "
            "automated environments (docs/FUNDAMENTALS_INTEGRATION.md 9-9) -- kept "
            "available in case that changes."
        ),
    )
    parser.add_argument(
        "--currency",
        default="",
        help=(
            "Currency label written to the new `currency` column for every row this "
            "run fetches (e.g. JPY for the Tokyo list, USD for the US list). Empty "
            "means unknown -- never guessed."
        ),
    )
    parser.add_argument(
        "--history-file",
        type=Path,
        default=None,
        help=(
            "Append-only bar history in the Cowork backup schema "
            "(ticker,timestamp,open,high,low,close,volume). Omit to skip history."
        ),
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=None,
        help=(
            "Alpha Vantage only: max tickers to attempt in this run (default 20, "
            "regardless of how many ALPHAVANTAGE_API_KEY_2/_3/... keys are "
            "registered -- see docs/FUNDAMENTALS_INTEGRATION.md 9-12 for why extra "
            "keys aren't assumed to raise this automatically). Ignored for "
            "--provider stooq, which always attempts every ticker."
        ),
    )
    parser.add_argument(
        "--cursor-file",
        type=Path,
        default=Path("ops/prices/refresh_cursor.txt"),
        help="Alpha Vantage only: where to persist rotation position between runs.",
    )
    parser.add_argument(
        "--only-stale",
        action="store_true",
        help=(
            "Backup pass: only attempt tickers whose row is missing, stale or older than the "
            "newest fresh row in the list (oldest first, at most --batch-size); no rotation "
            "cursor. Used for Alpha Vantage after the Yahoo pass on the US list (2026-10-08)."
        ),
    )
    parser.add_argument(
        "--expect-close-utc",
        type=parse_close_utc,
        default=None,
        metavar="HH:MM",
        help=(
            "Session close in UTC for this list (e.g. 21:00 for US). Fresh rows dated before the "
            "latest weekday whose close has passed are reported (::warning), and --only-stale "
            "treats them as not fresh. No holiday calendar -- it can over-warn on holidays."
        ),
    )
    parser.add_argument(
        "--alphavantage-usage-file",
        type=Path,
        default=Path("ops/prices/alphavantage_usage.json"),
        help="Alpha Vantage only: where to persist today's call count between runs.",
    )
    parser.add_argument(
        "--alphavantage-daily-limit",
        type=int,
        default=25,
        help="Alpha Vantage only: the account's actual daily call cap.",
    )
    args = parser.parse_args(argv)

    if args.provider == "yahoo":
        # No key, no rotation: the Tokyo list is nine symbols and Yahoo's daily
        # bars come in one call per symbol. Every symbol is attempted every run;
        # a Yahoo outage degrades each symbol to stale=true, never fails the run.
        # N11 (2026-10-19): a list symbol whose Yahoo symbol changed (PSTG -> P) is
        # fetched under the current symbol but still written under the list key.
        yahoo_provider = YahooMarketDataProvider(overrides=load_symbol_overrides())
        return run(
            args.tickers_file,
            args.output,
            provider=yahoo_provider,
            source_name="yahoo",
            currency=args.currency,
            history_file=args.history_file,
            expect_close_utc=args.expect_close_utc,
        )

    if args.provider == "stooq":
        # Stooq's /q/d/l/ endpoint has required a key since 2026-03 (see
        # docs/FUNDAMENTALS_INTEGRATION.md 9-7) -- read it from the environment
        # rather than a CLI flag so it never appears in a shell history or a
        # workflow log. Missing/empty is fine: every request will 404 and each
        # ticker degrades to stale=true via the same per-symbol failure path as
        # any other Stooq outage.
        stooq_provider = StooqMarketDataProvider(api_key=os.environ.get("STOOQ_API_KEY") or None)
        return run(
            args.tickers_file,
            args.output,
            provider=stooq_provider,
            source_name="stooq",
            expect_close_utc=args.expect_close_utc,
        )

    api_keys = collect_alphavantage_api_keys()
    if not api_keys:
        raise SystemExit(
            "ALPHAVANTAGE_API_KEY is required for --provider alphavantage (the default). "
            "Set --provider stooq to use the key-less (currently blocked, see "
            "docs/FUNDAMENTALS_INTEGRATION.md 9-9) Stooq provider instead."
        )

    if len(api_keys) == 1:
        alphavantage_provider: MarketDataProvider = AlphaVantageMarketDataProvider.build_free_mode(
            api_key=api_keys[0],
            usage_file=args.alphavantage_usage_file,
            daily_limit=args.alphavantage_daily_limit,
        )
    else:
        alphavantage_provider = MultiKeyAlphaVantageProvider(
            [
                AlphaVantageMarketDataProvider.build_free_mode(
                    api_key=key,
                    usage_file=usage_file_for_key(args.alphavantage_usage_file, index),
                    daily_limit=args.alphavantage_daily_limit,
                )
                for index, key in enumerate(api_keys, start=1)
            ]
        )

    batch_size = args.batch_size
    if batch_size is None:
        # Deliberately NOT "num_keys * daily_limit" regardless of how many
        # keys are configured -- a real run with 3 keys showed only ~25
        # calls/day actually going through in total, not 75 (9-12), so
        # scaling the batch size up with key count would risk permanently
        # starving whichever tickers land after that real cutoff (the
        # rotation cursor never advances once batch_size >= the full list,
        # so the same tail tickers would silently never refresh). Extra
        # keys still help *within* this fixed batch, as backup capacity
        # when the current key gets rejected mid-batch (see
        # MultiKeyAlphaVantageProvider) -- they just don't get to grow the
        # batch itself. Pass --batch-size explicitly to opt into a larger
        # batch and accept that tail-starvation risk.
        batch_size = 20

    return run(
        args.tickers_file,
        args.output,
        provider=alphavantage_provider,
        cursor_file=None if args.only_stale else args.cursor_file,
        batch_size=batch_size,
        only_stale=args.only_stale,
        expect_close_utc=args.expect_close_utc,
        source_name="alphavantage",
        currency=args.currency,
        history_file=args.history_file,
    )


if __name__ == "__main__":
    sys.exit(main())
