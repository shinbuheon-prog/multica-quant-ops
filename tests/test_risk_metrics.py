"""tools/risk_metrics.py — 종목 단위 리스크 열(R-1, 2026-10-09)의 계약.

① 합성 시계열로 변동성 · 낙폭 · 베타를 **손계산 값**과 대조한다(식을 다시 쓰지 않고 숫자로)
② 관측 부족(<120) · 벤치마크 없음 · 시장 미상은 빈칸 + note — 0으로 채우지 않는다
③ 시장은 수집 목록 접미사로 정한다(홍콩 4자리 · 중국 6자리를 일본 · 한국으로 오인하지 않는다)
④ 시트 열 붙이기: 기존 열 순서 · BOM · CRLF 유지 · 다시 돌려도 같다
⑤ 레포 산출물: risk_metrics.csv = 지금 이력으로 다시 계산한 값 · 시트 열 = risk_metrics.csv 값 ·
   52주낙폭은 candidates.py technicals()의 dd52와 같은 값 · 포지션 열 없음 · 웹 분류는 「계산」
"""
import csv
import importlib.util
import io
import math
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, m)     # dataclass(build_web_dash)가 자기 모듈을 찾는다
    spec.loader.exec_module(m)
    return m


rm = _load("risk_metrics")


def _series(prices, start=0):
    return [(f"d{i + start:05d}", p) for i, p in enumerate(prices)]


def _alt(n, a=0.01, p0=100.0):
    """±a 교대 수익률의 가격 n+1개."""
    px = [p0]
    for i in range(n):
        px.append(px[-1] * (1 + (a if i % 2 == 0 else -a)))
    return px


# ── ① 손계산 대조 ──────────────────────────────────────────────────────────
def test_vol_hand_calc_three_returns():
    # 가격 100 → 110 → 99 → 108.9 : 수익률 +0.1, −0.1, +0.1
    # 평균 1/30 · 편차 2/30, −4/30, 2/30 · 제곱합 24/900 = 0.08/3 · 표본분산 (0.08/3)/2 = 0.04/3
    expected = math.sqrt(0.04 / 3) * math.sqrt(252) * 100   # = 183.30…%
    assert rm.ann_vol([100, 110, 99, 108.9], 3) == pytest.approx(expected, rel=1e-12)
    assert round(expected, 2) == 183.30


def test_vol60_vol120_alternating():
    px = _alt(200)
    # ±1% 교대, 평균 0 → 표본표준편차 = 0.01·√(n/(n−1))
    assert rm.ann_vol(px, 60) == pytest.approx(0.01 * math.sqrt(60 / 59) * math.sqrt(252) * 100, rel=1e-9)
    assert rm.ann_vol(px, 120) == pytest.approx(0.01 * math.sqrt(120 / 119) * math.sqrt(252) * 100, rel=1e-9)
    assert rm.ann_vol(px[:60], 60) is None          # 가격 60개 = 수익률 59개 → 없음


def test_vol_uses_only_last_window():
    # 앞부분이 아무리 출렁여도 최근 61개 가격이 평평하면 vol60 = 0
    px = _alt(100, a=0.2) + [50.0] * 61
    assert rm.ann_vol(px, 60) == 0.0


def test_drawdowns_hand_calc():
    assert rm.max_drawdown([100, 200, 50, 150]) == pytest.approx(-75.0)       # 200 → 50
    assert rm.max_drawdown([100, 110, 120]) == 0.0
    assert rm.max_drawdown([100, 80, 120, 90]) == pytest.approx(-25.0)       # 120 → 90 이 100 → 80(−20)보다 깊다
    # 52주 = 최근 252개 — 그 밖의 옛 고점(300)은 보지 않는다
    px = [300.0] + [100.0] * 100 + [200.0] + [150.0] * 160
    assert len(px[-252:]) == 252 and 300.0 not in px[-252:]
    assert rm.dd_from_high(px) == pytest.approx(-25.0)                        # 150 / 200 − 1
    assert rm.max_drawdown(px) == pytest.approx(-100 * 200 / 300)            # 300 → 100 = −66.67


def test_beta_hand_calc():
    bench = _series(_alt(200, a=0.01))
    # 종목 수익률 = 벤치 수익률 × 2 → 베타 2 · × −1 → 베타 −1
    for k, want in ((2.0, 2.0), (-1.0, -1.0)):
        px = [50.0]
        for i in range(1, len(bench)):
            px.append(px[-1] * (1 + k * (bench[i][1] / bench[i - 1][1] - 1)))
        b, n = rm.beta(_series(px), bench)
        assert b == pytest.approx(want, rel=1e-9)
        assert n == 200                                    # 가격 201개 → 수익률 200개(창 252 안)


def _wavy(n, p0=100.0):
    """주기가 없는 결정적 수익률(0.01·sin(1.7i)) — 하루 걸러 빼도 분산이 남는다."""
    px = [p0]
    for i in range(n):
        px.append(px[-1] * (1 + 0.01 * math.sin(1.7 * i)))
    return px


def test_beta_aligns_on_common_dates_and_minimum():
    bench = _series(_wavy(300))
    stock = [(d, p * 3) for d, p in bench]                 # 같은 수익률 → 베타 1
    gappy = dict(bench)
    for d, _ in bench[::2]:
        gappy.pop(d)                                       # 벤치가 하루 걸러 빠졌다
    b, n = rm.beta(stock, sorted(gappy.items()))
    assert n == 150 - 1 and b == pytest.approx(1.0)        # 공통 날짜 150개 → 수익률 149개
    b, n = rm.beta(stock[:100], bench)
    assert b is None and n == 99                           # 120 미만은 비운다


# ── ② 빈칸 + 사유 ──────────────────────────────────────────────────────────
def test_short_history_blank_with_note():
    r = rm.metrics("X", _series(_alt(118)), {}, {"X": "US"})   # 가격 119개
    assert r["obs"] == "119"
    assert [r[k] for k in ("vol60", "vol120", "beta", "dd52w", "mdd")] == [""] * 5
    assert "관측 부족" in r["note"]


def test_exactly_120_prices_has_vol60_but_not_vol120():
    r = rm.metrics("X", _series(_alt(119)), {}, {"X": "US"})   # 가격 120개 → 수익률 119개
    assert r["vol60"] != "" and r["vol120"] == "" and r["mdd"] != ""
    assert "vol120 관측 부족" in r["note"]


def test_benchmark_missing_and_present():
    ser = _series(_alt(300))
    assert "SPY 이력 없음" in rm.metrics("X", ser, {}, {"X": "US"})["note"]
    assert rm.metrics("X", ser, {}, {"X": "US"})["beta"] == ""
    P = {"SPY": ser}
    r = rm.metrics("X", [(d, p * 7) for d, p in ser], P, {"X": "US"})
    assert r["beta"] == "1.00" and "벤치마크" not in r["note"]
    assert "시장 미상" in rm.metrics("X", ser, P, {})["note"]
    assert "HK 벤치마크 미정" in rm.metrics("X", ser, P, {"X": "HK"})["note"]


def test_no_prices_row():
    r = rm.metrics("NOPX", [], {}, {})
    assert r["obs"] == "0" and r["note"] == "시세 이력 없음" and r["vol60"] == ""


def test_load_prices_skips_blank_and_nonpositive_adj_close(tmp_path):
    p = tmp_path / "px.csv"
    p.write_bytes(b"ticker,timestamp,open,high,low,close,adj_close,volume\r\n"
                   b"A,2026-01-02,1,1,1,10,9.5,1\r\nA,2026-01-03,1,1,1,11,,1\r\n"
                   b"A,2026-01-05,1,1,1,12,0,1\r\nA,2026-01-01,1,1,1,9,8.5,1\r\n")
    assert rm.load_prices(p) == {"A": [("2026-01-01", 8.5), ("2026-01-02", 9.5)]}   # 종가로 채우지 않는다


# ── ③ 시장 판정 ────────────────────────────────────────────────────────────
def test_markets_from_suffix_not_shape(tmp_path):
    (tmp_path / "tickers.txt").write_text("# c\nAAPL\nBRK.B\n", encoding="utf-8")
    (tmp_path / "tickers_jp.txt").write_text("7203.T\n", encoding="utf-8")
    (tmp_path / "tickers_hk.txt").write_text("9880.HK  # 홍콩 4자리\n", encoding="utf-8")
    (tmp_path / "tickers_kr.txt").write_text("009540.KS\n", encoding="utf-8")
    (tmp_path / "tickers_cn.txt").write_text("688521.SS\n", encoding="utf-8")
    m = rm.load_markets(sorted(tmp_path.glob("tickers*.txt")))
    assert m == {"AAPL": "US", "BRK": "?", "7203": "JP", "9880": "HK", "009540": "KR", "688521": "CN"}
    # BRK.B의 「.B」는 모르는 접미사 → 「?」(짐작하지 않는다 → 시장 미상)


def test_market_conflict_is_unknown(tmp_path):
    (tmp_path / "a.txt").write_text("1234.T\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("1234.HK\n", encoding="utf-8")
    assert rm.load_markets([tmp_path / "a.txt", tmp_path / "b.txt"])["1234"] is None


# ── ④ 시트 열 붙이기 ───────────────────────────────────────────────────────
SHEET = "﻿티커,종목명,가격일\r\nAAA,에이,2026-10-06\r\nBBB,\"비, 쉼표\",2026-10-06\r\n".encode()


def test_attach_keeps_order_bom_crlf_and_is_idempotent():
    row = rm.metrics("AAA", _series(_alt(300)), {}, {"AAA": "US"})
    once = rm.attach(SHEET, {"AAA": row})
    assert once.startswith(b"\xef\xbb\xbf")
    assert once.count(b"\r\n") == 3 and b"\n" not in once.replace(b"\r\n", b"")
    rows = list(csv.reader(io.StringIO(once.decode("utf-8-sig"))))
    assert rows[0] == ["티커", "종목명", "가격일"] + [n for n, _ in rm.SHEET_COLS]
    assert rows[1][:3] == ["AAA", "에이", "2026-10-06"] and rows[2][:3] == ["BBB", "비, 쉼표", "2026-10-06"]
    got = dict(zip(rows[0], rows[1]))
    assert [got[n] for n, k in rm.SHEET_COLS] == [row[k] for _, k in rm.SHEET_COLS]
    assert dict(zip(rows[0], rows[2]))["리스크메모"] == "리스크 행 없음"
    assert rm.attach(once, {"AAA": row}) == once


def test_attach_needs_ticker_column():
    with pytest.raises(ValueError):
        rm.attach(b"a,b\r\n1,2\r\n", {})


def test_self_test_passes():
    assert rm.self_test()


# ── ⑤ 레포 산출물 ──────────────────────────────────────────────────────────
def _csv(rel):
    with open(REPO / rel, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_repo_risk_metrics_matches_recompute():
    P = rm.load_prices(REPO / "ops/prices/prices_long_history.csv")
    markets = rm.load_markets(sorted((REPO / "ops").glob("tickers*.txt")))
    saved = {r["ticker"]: r for r in _csv("ops/quant/risk_metrics.csv")}
    assert set(P) <= set(saved)
    for t in P:
        assert rm.metrics(t, P[t], P, markets) == saved[t], t


def test_repo_sheet_columns_match_risk_metrics_and_keep_order():
    sx = _csv("ops/quant/sheet_export_generated.csv")
    head = list(sx[0])
    names = [n for n, _ in rm.SHEET_COLS]
    assert head[-len(names):] == names and head[0] == "티커"
    saved = {r["ticker"]: r for r in _csv("ops/quant/risk_metrics.csv")}
    for r in sx:
        m = saved.get(r["티커"])
        assert m is not None, r["티커"]
        assert [r[n] for n, _ in rm.SHEET_COLS] == [m[k] for _, k in rm.SHEET_COLS]


def test_repo_dd52w_equals_candidates_technicals():
    cd = _load("candidates")
    P = cd.load_prices(str(REPO / "ops/prices/prices_long_history.csv"))
    n = 0
    for r in _csv("ops/quant/risk_metrics.csv"):
        if not r["dd52w"]:
            continue
        tech = cd.technicals(P[r["ticker"]])
        assert float(r["dd52w"]) == pytest.approx(round(tech["dd52"], 2), abs=1e-9), r["ticker"]
        n += 1
    assert n >= 70


def test_no_position_columns():
    bw = _load("build_web_dash")
    bad = {c.lower() for c in bw.FORBIDDEN_COLUMNS}
    assert not bad & {c.lower() for c in rm.COLS}
    assert not bad & {n.lower() for n, _ in rm.SHEET_COLS}


def test_web_classifies_risk_columns_as_calc():
    bw = _load("build_web_dash")
    for n, _ in rm.SHEET_COLS:
        assert bw.column_kind(n) == bw.CALC, n
        assert n in bw.INPUTS["sheet_export"]["known"], n          # 계약 밖 「새 열」 경고가 아니다
        assert n not in bw.INPUTS["sheet_export"]["cols"], n       # 필수 아님 — 붙기 전 회차도 빌드된다


# ── ⑥ 벤치마크 수집 목록 (2026-10-09) ────────────────────────────────────────
def test_bench_list_matches_benchmarks_and_markets():
    m = rm.load_markets([REPO / "ops/tickers_bench.txt"])
    assert m == {b: mk for mk, b in rm.BENCHMARKS.items()}      # SPY→US · 1306→JP · 069500→KR
    # 전체 목록으로 읽어도 시장이 겹쳐 「모름」이 되지 않는다
    allm = rm.load_markets(sorted((REPO / "ops").glob("tickers*.txt")))
    assert all(allm[b] == mk for mk, b in rm.BENCHMARKS.items())


def test_bench_not_in_stock_lists():
    """벤치마크는 종목이 아니다 — tickers.txt(SEC 수집 · 0층 명단)와 관심종목 목록에 넣지 않는다."""
    for f in (REPO / "ops").glob("tickers*.txt"):
        if f.name == "tickers_bench.txt":
            continue
        keys = set(rm.load_markets([f]))
        assert not keys & set(rm.BENCHMARKS.values()), f.name


def test_bench_list_is_collected():
    rp = (REPO / ".github/workflows/run-pipeline.yml").read_text(encoding="utf-8")
    i = rp.index("--tickers-file ops/tickers_bench.txt")
    assert "--days 1500" in rp[i:i + 120]                      # 30일 증분으로는 120 표본에 못 닿는다
    bf = (REPO / ".github/workflows/backfill-prices.yml").read_text(encoding="utf-8")
    assert bf.count("--tickers-file ops/tickers_bench.txt") == 2   # smoke · full
    assert '"ops/tickers_bench.txt"' in (REPO / "tools/backfill_prices.py").read_text(encoding="utf-8")


def test_bench_warnings_when_short_or_missing():
    """수집 실패가 조용히 지나가지 않는다 — 벤치마크가 없거나 121개 미만이면 Actions 경고(PR #117 리뷰)."""
    w = rm.bench_warnings({})
    assert len(w) == 3 and all(x.startswith("::warning::") for x in w)
    full = _series(_alt(rm.BETA_MIN))                        # 가격 121개 = 수익률 120개 → 충분
    P = {"SPY": full, "1306": full, "069500": full[:-1]}     # 069500만 120개
    w = rm.bench_warnings(P)
    assert len(w) == 1 and "069500" in w[0]
