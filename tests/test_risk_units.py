"""tools/risk_units.py — 리스크 단위(ATR · 스톱 거리 · 1R당 크기 환산 · 추세)의 계약 (전략 설계 M1, 2026-10-15).

① 합성 시계열로 ATR · 이동평균 · 환산을 **손계산 값**과 대조한다(식을 다시 쓰지 않고 숫자로)
② 관측 부족은 빈칸 + note — 0으로 채우지 않는다
③ 수정주가 보정: adj ≠ close인 행도 high · low를 같은 비율로 맞춘다
④ 레포 산출물 risk_units.csv = 지금 이력으로 다시 계산한 값 · 포지션/보유 열 없음 · 매매 문구 없음
"""
import csv
import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, m)
    spec.loader.exec_module(m)
    return m


ru = _load("risk_units")


def _rows(n, close=100.0, half=1.0, start=0):
    """종가 고정 · 고저 ±half인 n개 행 — TR은 전부 2*half."""
    return [(f"d{i + start:05d}", close + half, close - half, close) for i in range(n)]


def test_atr_constant_range_equals_range():
    r = ru.compute(_rows(40, 100.0, 1.0))
    assert float(r["atr14"]) == pytest.approx(2.0)
    assert float(r["atr14_pct"]) == pytest.approx(2.0)          # 2 / 100
    assert float(r["stop2_pct"]) == pytest.approx(4.0)
    assert float(r["stop3_pct"]) == pytest.approx(6.0)
    assert float(r["w_per_r_k2"]) == pytest.approx(25.0)        # 100 / 4
    assert float(r["w_per_r_k3"]) == pytest.approx(100 / 6, abs=0.01)


def test_wilder_smoothing_hand_value():
    # TR: 14개는 2, 다음 하나는 16 → (2*13 + 16) / 14 = 3.0
    trs = [2.0] * 14 + [16.0]
    assert ru.wilder_atr(trs) == pytest.approx(3.0)
    assert ru.wilder_atr([2.0] * 13) is None


def test_true_range_uses_gap_from_previous_close():
    rows = [("d0", 101, 99, 100), ("d1", 111, 109, 110)]        # 고−저 = 2, 고−전일종가 = 11
    assert ru.true_ranges(rows) == [11]


def test_ma_and_trend_states():
    up = [(f"d{i:05d}", 0, 0, 100 + i) for i in range(250)]     # 꾸준히 오름: 종가 > 50일선 > 200일선
    r = ru.compute([(d, c + 1, c - 1, c) for d, _, _, c in up])
    assert r["trend"] == "상승"
    c = 349.0
    m50 = sum(range(300, 350)) / 50                              # 마지막 50개 종가 300..349
    assert float(r["ma50_pct"]) == pytest.approx((c / m50 - 1) * 100, abs=0.01)
    assert float(r["high55_pct"]) == pytest.approx(0.0)
    down = [(f"d{i:05d}", 0, 0, 400 - i) for i in range(250)]
    r2 = ru.compute([(d, c + 1, c - 1, c) for d, _, _, c in down])
    assert r2["trend"] == "하락" and float(r2["high55_pct"]) < 0
    assert ru.trend_state(100, 110, 90) == "혼조"


def test_short_history_is_blank_with_note_not_zero():
    r = ru.compute(_rows(33))
    assert r["atr14"] != "" and r["ma200_pct"] == "" and r["trend"] == "관측 부족"
    assert "200일선 관측 부족" in r["note"]
    r2 = ru.compute(_rows(10))
    assert r2["atr14"] == "" and r2["stop2_pct"] == "" and r2["w_per_r_k2"] == ""
    assert "ATR 관측 부족" in r2["note"]


def test_adjusted_ohlc_scales_high_low_by_adj_over_close(tmp_path):
    p = tmp_path / "p.csv"
    rows = ["ticker,timestamp,open,high,low,close,adj_close,volume"]
    for i in range(20):                                          # adj = close/2 → 수정 TR = 1.0 (원 TR 2.0)
        rows.append(f"X,2026-01-{i + 1:02d},100,101,99,100,50,1")
    rows.append("Y,2026-01-01,,,,,,")                            # 빈 행은 버린다
    rows.append("Z,2026-01-01,1,2,1,0,0,1")                      # close ≤ 0은 버린다
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    out = ru.build(str(p))
    assert [r["ticker"] for r in out] == ["X"]
    assert float(out[0]["atr14"]) == pytest.approx(1.0)
    assert float(out[0]["atr14_pct"]) == pytest.approx(2.0)      # 1.0 / 50


def test_no_position_columns_and_no_trade_words():
    forbidden = {"position", "qty", "평단", "보유수량", "평가금액", "nav"}
    assert not forbidden & {c.lower() for c in ru.COLS}
    src = (REPO / "tools" / "risk_units.py").read_text(encoding="utf-8")
    for w in ("매수", "매도", "추천"):
        assert w not in src.replace("매매 문구를 쓰지 않는다", "")


def test_main_writes_csv(tmp_path):
    p = tmp_path / "p.csv"
    lines = ["ticker,timestamp,open,high,low,close,adj_close,volume"]
    for i in range(30):
        lines.append(f"A,2026-02-{i + 1:02d},100,101,99,100,100,1")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = tmp_path / "o.csv"
    assert ru.main(["--prices", str(p), "--out", str(out)]) == 0
    got = list(csv.DictReader(out.open(encoding="utf-8")))
    assert list(got[0]) == ru.COLS and got[0]["ticker"] == "A"


def test_shipped_csv_matches_recompute():
    shipped = REPO / "ops" / "quant" / "risk_units.csv"
    prices = REPO / "ops" / "prices" / "prices_long_history.csv"
    if not shipped.exists() or not prices.exists():
        pytest.skip("산출물 없음")
    now = {r["ticker"]: r for r in ru.build(str(prices))}
    got = {r["ticker"]: r for r in csv.DictReader(shipped.open(encoding="utf-8"))}
    # 시세는 매일 늘어난다 — 같은 날(asof)까지 같은 이력으로 만든 행만 값을 대조하고, 종목 집합은 반드시 같다
    assert set(got) == set(now)
    same = [t for t in got if got[t]["asof"] == now[t]["asof"]]
    assert same, "대조할 행이 없다"
    for t in same:
        for k in ru.COLS:
            assert got[t][k] == str(now[t][k]), (t, k)
