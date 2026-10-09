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
from multica_quant_ops.data.providers.yahoo import (
    DailyBar,
    YahooDataError,
    YahooMarketDataProvider,
    is_session_closed,
    session_close_utc,
)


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


# ── 장중 봉 (2026-10-09) ────────────────────────────────────────────────────
# 예약 21:30 UTC인 매일 시세가 실제로는 00:39~01:50 UTC에 돌았다 — 도쿄·한국 장중이다.
# 야후는 장중에도 오늘 봉을 주고, 그 값이 종가로(stale=false) 적혀 이력에 영원히 남았다.

AT_0120 = datetime(2026, 10, 9, 1, 20, tzinfo=UTC)   # 10-09 실제 실행 시각


@pytest.mark.parametrize(
    "symbol, hhmm",
    [("AAPL", "21:00"), ("2802.T", "07:00"), ("005930.KS", "07:00"), ("035720.KQ", "07:00"),
     ("9880.HK", "08:30"), ("688521.SS", "07:30"), ("000001.SZ", "07:30"), ("X.ZZ", "23:59")],
)
def test_session_close_by_suffix(symbol: str, hhmm: str):
    assert f"{session_close_utc(symbol):%H:%M}" == hhmm


def test_session_closed_compares_the_bar_date_with_its_own_close():
    assert not is_session_closed("2802.T", date(2026, 10, 9), AT_0120)      # 도쿄 10:20 JST — 장중
    assert is_session_closed("2802.T", date(2026, 10, 8), AT_0120)
    assert is_session_closed("AAPL", date(2026, 10, 8), AT_0120)           # 뉴욕 전날 21:20 — 마감 뒤
    assert not is_session_closed("AAPL", date(2026, 10, 9), AT_0120)


def test_tokyo_bar_of_an_open_session_is_dropped_and_yesterday_is_the_quote():
    bars = _bars(["2026-10-07", "2026-10-08", "2026-10-09"], 5290.0)
    p = YahooMarketDataProvider(downloader=_fake_downloader({"2802.T": bars}), clock=lambda: AT_0120)
    q = p.fetch_quote("2802.T")
    assert q.latest_trading_day == date(2026, 10, 8) and q.price == 5291.0 and q.previous_close == 5290.0
    assert [b.trading_day for b in p.fetch_history("2802.T")] == [date(2026, 10, 7), date(2026, 10, 8)]
    assert p.dropped_partial == {("2802", date(2026, 10, 9))}, "두 번 불러도 한 건"


def test_tokyo_bar_after_the_close_is_kept():
    bars = _bars(["2026-10-08", "2026-10-09"], 5290.0)
    late = datetime(2026, 10, 9, 7, 0, tzinfo=UTC)
    p = YahooMarketDataProvider(downloader=_fake_downloader({"2802.T": bars}), clock=lambda: late)
    assert p.fetch_quote("2802.T").latest_trading_day == date(2026, 10, 9) and not p.dropped_partial


def test_only_an_in_progress_bar_is_a_yahoo_error_not_a_crash():
    p = YahooMarketDataProvider(downloader=_fake_downloader({"2802.T": _bars(["2026-10-09"], 1.0)}),
                                clock=lambda: AT_0120)
    with pytest.raises(YahooDataError):
        p.fetch_quote("2802.T")


def test_run_logs_dropped_bars_and_history_keeps_only_closed_days(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    tickers = tmp_path / "t.txt"
    tickers.write_text("2802.T\n", encoding="utf-8")
    out, hist = tmp_path / "d.csv", tmp_path / "h.csv"
    p = YahooMarketDataProvider(downloader=_fake_downloader({"2802.T": _bars(["2026-10-08", "2026-10-09"], 5290.0)}),
                                clock=lambda: AT_0120)
    assert rdp.run(tickers, out, provider=p, source_name="yahoo", currency="JPY", history_file=hist) == 0
    assert "Dropped 1 in-progress bar(s) dated 2026-10-09" in capsys.readouterr().out
    row = next(csv.DictReader(out.open(encoding="utf-8")))
    assert (row["date"], row["stale"]) == ("2026-10-08", "false")
    assert [r[1] for r in list(csv.reader(hist.open(encoding="utf-8")))[1:]] == ["2026-10-08"]


def test_backfill_uses_the_same_close_table_and_passes_its_self_test():
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[1]
    text = (repo / "tools/backfill_prices.py").read_text(encoding="utf-8")
    assert "from multica_quant_ops.data.providers.yahoo import is_session_closed" in text, "표가 두 벌이 되면 어긋난다"
    # -I: PYTHONPATH 없이도(파이프라인 venv처럼) 스스로 src를 찾는지
    done = subprocess.run([sys.executable, "-I", str(repo / "tools/backfill_prices.py"), "--self-test"],
                          capture_output=True, text=True, cwd=repo / "tests", check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "도쿄 장중(01:45 UTC)에는 오늘 봉을 뗀다" in done.stdout
