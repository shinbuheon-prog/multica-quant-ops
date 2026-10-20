"""N11 (2026-10-19) — PSTG 시세 0건 결함의 재현과 수정.

원인(2026-10-15 refresh-daily-prices 로그 · job 116170971759 · US price-only 단계):
  HTTP Error 404 {"quoteSummary":{"error":{"description":"Quote not found for symbol: PSTG"}}}
  $PSTG: No data found, symbol may be delisted
Pure Storage가 Everpure로 바뀌며 NYSE 티커가 PSTG → P (2026-04-17 발효, 상장 · CUSIP 불변 — 회사 보도자료).
ops/tickers_us_po.txt는 2026-10-13 편입 때의 옛 심볼 PSTG를 들고 있어 Yahoo가 모른다. 코드 결함이 아니라 심볼이 낡았다.

수정: ops/ledgers/yahoo_symbol_overrides.json {"PSTG": {"yahoo": "P"}} — 행 키는 목록 심볼(PSTG) 그대로, Yahoo에는 P로 묻는다.
대장 네 곳의 티커를 P로 바꾸는 것은 사람 결정(watchlist_priceonly.csv는 사람 소유)이라 여기서 하지 않는다.
"""
from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from multica_quant_ops.data import refresh_daily_prices as rdp
from multica_quant_ops.data.providers.yahoo import (
    DailyBar,
    YahooDataError,
    YahooMarketDataProvider,
    load_symbol_overrides,
    yahoo_symbol,
)

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 10, 15, 0, 3, tzinfo=UTC)   # 실제 로그의 실행 시각 — 10-14 미국 장 마감(21:00 UTC) 뒤


def _bars() -> list[DailyBar]:
    return [DailyBar(date(2026, 10, 13), 89.0, 91.0, 88.0, 90.0, 1000), DailyBar(date(2026, 10, 14), 90.0, 92.0, 89.0, 91.5, 1100)]


def _yahoo_as_of_2026_10(symbol: str, days: int) -> list[DailyBar]:
    """2026-10-15 로그 그대로: PSTG는 404, P(Everpure)는 봉이 온다."""
    if symbol == "PSTG":
        raise RuntimeError('HTTP Error 404: {"quoteSummary":{"result":null,"error":{"code":"Not Found","description":"Quote not found for symbol: PSTG"}}}')
    if symbol == "P":
        return _bars()
    raise RuntimeError(f"No data found, symbol may be delisted: {symbol}")


def test_reproduce_pstg_has_no_row_without_override():
    """수정 전 상태: 덮어쓰기 없이 PSTG를 물으면 YahooDataError → 이전 행도 없어 결과에서 빠진다(로그의 「never successfully fetched」)."""
    p = YahooMarketDataProvider(downloader=_yahoo_as_of_2026_10, clock=lambda: NOW)
    with pytest.raises(YahooDataError):
        p.fetch_quote("PSTG")
    rows, failures = rdp.refresh_prices(["PSTG", "NTAP"], p, existing={}, now=NOW, source_name="yahoo", currency="USD")
    assert "PSTG" not in rows and [t for t, _ in failures] == ["PSTG", "NTAP"]


def test_override_fetches_p_but_writes_row_key_pstg():
    p = YahooMarketDataProvider(downloader=_yahoo_as_of_2026_10, clock=lambda: NOW, overrides={"PSTG": "P"})
    rows, failures = rdp.refresh_prices(["PSTG"], p, existing={}, now=NOW, source_name="yahoo", currency="USD")
    assert failures == []
    assert set(rows) == {"PSTG"}                       # 행 키는 목록 심볼
    assert rows["PSTG"].close_price == 91.5 and rows["PSTG"].trading_day == date(2026, 10, 14) and not rows["PSTG"].stale
    assert p.row_key("PSTG") == "PSTG"
    # 덮어쓰기 없는 심볼은 그대로 묻는다
    assert yahoo_symbol("AAPL", {"PSTG": "P"}) == "AAPL" and yahoo_symbol("2802.T", {"PSTG": "P"}) == "2802.T"
    assert yahoo_symbol("pstg", {"PSTG": "P"}) == "P"   # 목록은 upper()로 읽힌다


def test_repo_override_file_maps_pstg_to_p_with_source():
    path = ROOT / "ops/ledgers/yahoo_symbol_overrides.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["PSTG"]["yahoo"] == "P"
    assert data["PSTG"]["source"].startswith("https://")      # 근거 없는 별칭은 두지 않는다
    assert load_symbol_overrides(path) == {"PSTG": "P"}
    # 목록에 있는 PSTG가 실제로 덮어쓰기 대상이다
    listed = rdp.load_ticker_list(ROOT / "ops/tickers_us_po.txt")
    assert "PSTG" in listed


def test_missing_override_file_means_no_overrides(tmp_path: Path):
    assert load_symbol_overrides(tmp_path / "nope.json") == {}
    p = YahooMarketDataProvider(downloader=_yahoo_as_of_2026_10, clock=lambda: NOW, overrides=load_symbol_overrides(tmp_path / "nope.json"))
    with pytest.raises(YahooDataError):
        p.fetch_quote("PSTG")


def test_override_file_ignores_meta_keys_and_blank_values(tmp_path: Path):
    f = tmp_path / "o.json"
    f.write_text(json.dumps({"_설명": "x", "PSTG": {"yahoo": "P"}, "FOO": {"yahoo": ""}, "bar": "BAZ.T"}), encoding="utf-8")
    assert load_symbol_overrides(f) == {"PSTG": "P", "BAR": "BAZ.T"}


def test_main_yahoo_passes_repo_overrides(monkeypatch, tmp_path: Path):
    """main --provider yahoo 가 레포의 덮어쓰기 파일을 provider에 넘긴다."""
    seen = {}

    def fake_run(tickers_file, output, provider, **kw):
        seen["overrides"] = provider.overrides
        return 0

    monkeypatch.setattr(rdp, "run", fake_run)
    monkeypatch.chdir(ROOT)
    tf = tmp_path / "t.txt"; tf.write_text("PSTG\n", encoding="utf-8")
    assert rdp.main(["--provider", "yahoo", "--tickers-file", str(tf), "--output", str(tmp_path / "o.csv")]) == 0
    assert seen["overrides"] == {"PSTG": "P"}
