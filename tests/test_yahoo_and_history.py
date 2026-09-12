"""Yahoo(Tokyo) 프로바이더와 이력 파일 — 네트워크 없이 검증한다.

무엇을 지키는가
--------------
- 행 키는 시트가 아는 티커(2802)이지 Yahoo 심볼(2802.T)이 아니다. 여기가 어긋나면
  Apps Script fetchGithubDailyPrices_()가 일본 종목을 영원히 못 찾는다(조용한 누락).
- Yahoo 실패는 run을 죽이지 않고 그 종목만 stale=true로 이월된다.
- 이력 파일은 Cowork s0_prices_av_sync.py --import가 받는 스키마 그대로이며,
  append-only(같은 날짜는 덮어쓰지 않음)·stale 행 미기록·종목당 상한이 지켜진다.
- currency 열이 없던 옛 CSV도 그대로 읽힌다(빈 값 = 모름, 지어내지 않음).
"""

from __future__ import annotations

import csv
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from multica_quant_ops.data import refresh_daily_prices as rdp
from multica_quant_ops.data.providers.yahoo import DailyBar, YahooDataError, YahooMarketDataProvider


def _bars(days: list[str], base: float) -> list[DailyBar]:
    out = []
    for i, d in enumerate(days):
        c = base + i
        out.append(DailyBar(date.fromisoformat(d), c - 0.5, c + 0.5, c - 1, c, 1000 + i))
    return out


def _fake_downloader(table: dict[str, list[DailyBar]]):
    def download(symbol: str, days: int) -> list[DailyBar]:
        if symbol not in table:
            raise RuntimeError(f"No data found, symbol may be delisted: {symbol}")
        return table[symbol]

    return download


DAYS = ["2026-09-08", "2026-09-09", "2026-09-10", "2026-09-11"]


def test_row_key_strips_yahoo_suffix():
    assert YahooMarketDataProvider.row_key("2802.T") == "2802"
    assert YahooMarketDataProvider.row_key("aapl") == "AAPL"


def test_fetch_quote_uses_last_bar_and_previous_close():
    p = YahooMarketDataProvider(downloader=_fake_downloader({"2802.T": _bars(DAYS, 3000.0)}))
    q = p.fetch_quote("2802.T")
    assert q.latest_trading_day == date(2026, 9, 11)
    assert q.price == 3003.0 and q.previous_close == 3002.0
    assert q.change_percent == pytest.approx(3003.0 / 3002.0 - 1)


def test_unknown_symbol_is_a_yahoo_error_not_a_crash():
    p = YahooMarketDataProvider(downloader=_fake_downloader({}))
    with pytest.raises(YahooDataError):
        p.fetch_quote("9999.T")


def test_run_writes_bare_ticker_currency_and_history(tmp_path: Path):
    tickers = tmp_path / "tickers_jp.txt"
    tickers.write_text("# tokyo\n2802.T\n4004.T\n9999.T\n", encoding="utf-8")
    out = tmp_path / "daily_prices.csv"
    hist = tmp_path / "prices_av_backup.csv"
    # 4004 already has a row from yesterday's run (so a failure today must carry it forward)
    out.write_text(
        "ticker,date,open,high,low,close,volume,updated_at,source,stale\n"
        "4004,2026-09-10,1,2,0.5,1.5,10,2026-09-10T22:00:00+00:00,yahoo,false\n",
        encoding="utf-8",
    )
    provider = YahooMarketDataProvider(downloader=_fake_downloader({"2802.T": _bars(DAYS, 3000.0)}))
    rc = rdp.run(tickers, out, provider=provider, source_name="yahoo", currency="JPY", history_file=hist)
    assert rc == 0

    rows = {r["ticker"]: r for r in csv.DictReader(out.open(encoding="utf-8"))}
    assert set(rows) == {"2802", "4004"}, "9999 never fetched -> no row; keys are bare codes"
    assert rows["2802"]["currency"] == "JPY" and rows["2802"]["stale"] == "false"
    assert rows["2802"]["close"] == "3003.0000"
    assert rows["4004"]["stale"] == "true" and rows["4004"]["currency"] == "", "carried forward, currency unknown"

    with hist.open(encoding="utf-8", newline="") as fh:
        hrows = list(csv.reader(fh))
    assert hrows[0] == rdp.HISTORY_FIELDS
    body = hrows[1:]
    assert [r[0] for r in body] == ["2802"] * 4, "stale 4004 must not enter history"
    assert [r[1] for r in body] == DAYS


def test_history_is_append_only_and_capped(tmp_path: Path):
    hist = tmp_path / "h.csv"
    hist.write_text(
        "ticker,timestamp,open,high,low,close,volume\n2802,2026-09-11,9,9,9,9,9\n", encoding="utf-8"
    )
    many = [f"2026-0{m}-{d:02d}" for m in (5, 6, 7, 8) for d in range(1, 29)] + DAYS  # 116 days
    provider = YahooMarketDataProvider(downloader=_fake_downloader({"2802.T": _bars(many, 100.0)}))
    now = datetime(2026, 9, 12, tzinfo=UTC)
    rows, failures = rdp.refresh_prices(["2802.T"], provider, {}, now, source_name="yahoo", currency="JPY")
    assert not failures
    rdp.HISTORY_MAX_ROWS_PER_TICKER, saved = 50, rdp.HISTORY_MAX_ROWS_PER_TICKER
    try:
        added = rdp.append_history(hist, rows, provider, ["2802.T"])
    finally:
        rdp.HISTORY_MAX_ROWS_PER_TICKER = saved
    body = list(csv.reader(hist.open(encoding="utf-8")))[1:]
    assert added == len(many) - 1, "the one pre-existing date is not counted twice"
    assert len(body) == 50, "capped to the newest N rows per ticker"
    assert body[-1][1] == "2026-09-11" and body[-1][5] == "9", "existing 09-11 row kept verbatim, not overwritten"


def test_history_refuses_unknown_header(tmp_path: Path):
    hist = tmp_path / "h.csv"
    hist.write_text("완전히,다른,헤더\n1,2,3\n", encoding="utf-8")
    with pytest.raises(ValueError):
        rdp.load_history(hist)


def test_old_csv_without_currency_column_still_loads(tmp_path: Path):
    out = tmp_path / "daily_prices.csv"
    out.write_text(
        "ticker,date,open,high,low,close,volume,updated_at,source,stale\n"
        "AAPL,2026-09-10,1,2,0.5,1.5,10,2026-09-10T22:00:00+00:00,alphavantage,false\n",
        encoding="utf-8",
    )
    rows = rdp.load_existing_prices(out)
    assert rows["AAPL"].currency == ""
    rdp.write_prices_csv(out, rows)
    head = out.read_text(encoding="utf-8").splitlines()[0]
    assert head.endswith(",currency"), "column appended at the end -> header-name readers unaffected"
