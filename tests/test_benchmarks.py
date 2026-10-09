"""벤치마크 전용 목록(ops/benchmarks.txt, 2026-10-09)의 계약.

① 목록 형식 · 3종(SPY · 1306.T · 069500.KS) · 시장당 하나 · 키가 backfill_prices.row_key와 같다
② backfill_prices.py만 수집 목록에 덧붙여 읽는다 — 합성 다운로더로 시험(야후에 닿지 않아도 돈다)
③ risk_metrics.py가 시장별로 이 목록의 벤치마크를 쓴다(홍콩 · 중국은 「벤치마크 없음」), 벤치마크 자신은 행이 없다
④ 벤치마크 티커는 universe · 채점 · 시트 지표 · 투자대기 · 웹 종목 표 · 수집 목록에 **0행**
"""
import csv
import importlib.util
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BENCH_FILE = REPO / "ops" / "benchmarks.txt"


def _load(name):
    sys.path.insert(0, str(REPO / "tools"))
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, m)
    spec.loader.exec_module(m)
    return m


bm = _load("benchmarks")
bp = _load("backfill_prices")
rm = _load("risk_metrics")


# ── ① 목록 ────────────────────────────────────────────────────────────────
def test_repo_list_is_the_three_benchmarks():
    got = [(b.symbol, b.market, b.key) for b in bm.load(BENCH_FILE)]
    assert got == [("SPY", "US", "SPY"), ("1306.T", "JP", "1306"), ("069500.KS", "KR", "069500")]
    assert all("beta" in b.purpose for b in bm.load(BENCH_FILE))
    assert bm.by_market(BENCH_FILE) == {"US": "SPY", "JP": "1306", "KR": "069500"}


@pytest.mark.parametrize("sym", ["SPY", "1306.T", "069500.KS", "0700.HK", "688521.SS", "AAPL"])
def test_key_matches_backfill_row_key(sym):
    assert bm.key_of(sym) == bp.row_key(sym)


@pytest.mark.parametrize("text", [
    "SPY | US\n",                       # 열 부족
    "SPY | XX | beta\n",                # 모르는 시장
    "SPY | US | a\nQQQ | US | b\n",     # 시장당 하나
    "SPY | US | \n",                    # 빈 용도
])
def test_bad_list_fails_loudly(tmp_path, text):
    f = tmp_path / "b.txt"
    f.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        bm.load(f)


def test_comments_and_blanks_ignored(tmp_path):
    f = tmp_path / "b.txt"
    f.write_text("# c\n\nSPY | US | beta  # 뒤 주석\n", encoding="utf-8")
    assert [b.symbol for b in bm.load(f)] == ["SPY"]


# ── ② 수집: 합성 다운로더 ─────────────────────────────────────────────────
def _fake_bars(n=5):
    base = date(2026, 9, 1)
    return [bp.Bar(base + timedelta(days=i), 10, 11, 9, 10 + i, 10 + i, 100) for i in range(n)]


def _run(monkeypatch, tmp_path, argv):
    called = []

    def fake(symbol, days):
        called.append(symbol)
        return _fake_bars()

    monkeypatch.setattr(bp, "yfinance_downloader", fake)
    out = tmp_path / "h.csv"
    rc = bp.main([*argv, "--output", str(out)])
    return rc, called, out


def test_benchmarks_only_fetches_just_the_three(monkeypatch, tmp_path):
    rc, called, out = _run(monkeypatch, tmp_path, ["--benchmarks-file", str(BENCH_FILE), "--benchmarks-only"])
    assert rc == 0 and called == ["SPY", "1306.T", "069500.KS"]
    keys = {r["ticker"] for r in csv.DictReader(out.open(encoding="utf-8"))}
    assert keys == {"SPY", "1306", "069500"}


def test_benchmarks_appended_after_ticker_files(monkeypatch, tmp_path):
    t = tmp_path / "t.txt"
    t.write_text("AAPL\n7203.T\n", encoding="utf-8")
    rc, called, _ = _run(monkeypatch, tmp_path,
                           ["--tickers-file", str(t), "--benchmarks-file", str(BENCH_FILE)])
    assert rc == 0 and called == ["AAPL", "7203.T", "SPY", "1306.T", "069500.KS"]


def test_without_flag_benchmarks_are_not_read(monkeypatch, tmp_path):
    t = tmp_path / "t.txt"
    t.write_text("AAPL\n", encoding="utf-8")
    _, called, _ = _run(monkeypatch, tmp_path, ["--tickers-file", str(t)])
    assert called == ["AAPL"]


def test_rerun_does_not_overwrite_existing_rows(monkeypatch, tmp_path):
    _, _, out = _run(monkeypatch, tmp_path, ["--benchmarks-file", str(BENCH_FILE), "--benchmarks-only"])
    before = out.read_bytes()
    rc, _, _ = _run(monkeypatch, tmp_path, ["--benchmarks-file", str(BENCH_FILE), "--benchmarks-only"])
    assert rc == 0 and out.read_bytes() == before


def test_benchmarks_only_requires_file():
    with pytest.raises(SystemExit):
        bp.main(["--benchmarks-only"])


# ── ③ risk_metrics 연결 ──────────────────────────────────────────────────
def _wavy(n):
    import math
    px, out = 100.0, []
    for i in range(n):
        px *= 1 + 0.01 * math.sin(i * 0.7) + 0.002
        out.append((f"d{i:05d}", px))
    return out


def test_beta_uses_market_benchmark_from_list():
    spy, jp, kr = _wavy(300), _wavy(300), _wavy(300)
    stock = [(d, p * 2) for d, p in spy]       # 같은 수익률 → 베타 1
    P = {"SPY": spy, "1306": jp, "069500": kr}
    bm_map = rm.load_benchmarks(BENCH_FILE)
    for tk, mk in (("AAA", "US"), ("7203", "JP"), ("005930", "KR")):
        row = rm.metrics(tk, stock, P, {tk: mk}, bm_map)
        assert row["beta"] == "1.00" and "벤치마크 없음" not in row["note"], (tk, row)


@pytest.mark.parametrize("mk", ["HK", "CN"])
def test_no_counterpart_market_stays_without_benchmark(mk):
    spy = _wavy(300)
    row = rm.metrics("X", spy, {"SPY": spy}, {"X": mk}, rm.load_benchmarks(BENCH_FILE))
    assert row["beta"] == "" and f"벤치마크 없음({mk} 벤치마크 미정)" in row["note"]


def test_missing_history_note_points_at_benchmark_backfill():
    row = rm.metrics("X", _wavy(300), {}, {"X": "US"}, rm.load_benchmarks(BENCH_FILE))
    assert row["beta"] == "" and "벤치마크 없음(SPY 이력 없음" in row["note"]


def test_bench_warnings_below_beta_min_plus_one():
    bm_map = rm.load_benchmarks(BENCH_FILE)
    n = rm.BETA_MIN + 1
    P = {"SPY": _wavy(n), "1306": _wavy(n - 1)}          # SPY 121개 = 충분 · 1306 120개 · 069500 없음
    w = rm.bench_warnings(P, bm_map)
    assert len(w) == 2 and all(x.startswith("::warning") for x in w)
    assert "1306" in w[0] and "120개" in w[0] and "069500" in w[1] and "0개" in w[1]
    assert rm.bench_warnings({k: _wavy(n) for k in bm_map.values()}, bm_map) == []


def test_missing_list_file_means_no_benchmarks(tmp_path):
    assert rm.load_benchmarks(tmp_path / "none.txt") == {}


def test_build_makes_no_row_for_the_benchmarks_themselves():
    P = {"SPY": _wavy(300), "1306": _wavy(300), "AAA": _wavy(300)}
    rows = rm.build(P, {"AAA": "US"}, bench_map=rm.load_benchmarks(BENCH_FILE))
    assert [r["ticker"] for r in rows] == ["AAA"] and rows[0]["beta"] != ""


# ── ④ 산출물에 0행 ────────────────────────────────────────────────────────
def _col(rel, *cols):
    p = REPO / rel
    if not p.exists():
        return None
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = [ln for ln in f.read().splitlines() if ln.strip() and not ln.startswith("#")]
    out = set()
    for r in csv.DictReader(rows):
        for c in cols:
            if c in r:
                out.add((r[c] or "").strip().split(".")[0].upper())
    return out


ARTIFACTS = [
    ("ops/fundamentals/universe.csv", ("ticker",)),
    ("ops/fundamentals/sheet_export.csv", ("ticker", "티커")),
    ("ops/quant/sheet_export_generated.csv", ("티커",)),
    ("ops/quant/risk_metrics.csv", ("ticker",)),
    ("ops/quant/candidates.csv", ("ticker", "티커")),
    ("ops/quant/watchlist_priceonly_export_generated.csv", ("티커", "ticker")),
    ("ops/ledgers/judgment_scores.csv", ("ticker", "티커")),
    ("ops/ledgers/watchlist_priceonly.csv", ("ticker", "티커", "symbol")),
]


@pytest.mark.parametrize("rel,cols", ARTIFACTS)
def test_benchmark_tickers_absent_from_outputs(rel, cols):
    found = _col(rel, *cols)
    if found is None:
        pytest.skip(f"{rel} 없음")
    keys = {b.key.upper() for b in bm.load(BENCH_FILE)}
    assert found & keys == set(), f"{rel}에 벤치마크 티커가 있다: {sorted(found & keys)}"


def test_benchmarks_not_in_collection_lists():
    keys = {b.key.upper() for b in bm.load(BENCH_FILE)}
    for f in sorted((REPO / "ops").glob("tickers*.txt")):
        syms = {ln.split("#")[0].strip().split(".")[0].upper() for ln in f.read_text(encoding="utf-8").splitlines()}
        assert syms & keys == set(), f.name
