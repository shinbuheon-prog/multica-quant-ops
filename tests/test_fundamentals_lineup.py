"""종목별 펀더멘털 나란히 표 — tools/fundamentals_lineup.py (2026-10-13, 대표 요청 「종목별 나라비 · 저평가 기준선 수치화」)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import fundamentals_lineup as fl


def _rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_self_test_passes():
    assert fl.self_test()


def test_committed_output_covers_the_whole_universe_and_price_only_list():
    rows = _rows(REPO / "ops" / "quant" / "fundamentals_lineup.csv")
    assert rows and list(rows[0].keys()) == fl.COLS
    uni = {r["ticker"].strip() for r in _rows(REPO / "ops" / "quant" / "universe_generated.csv")}
    assert {r["티커"] for r in rows if r["구분"] == "SEC"} == uni, "SEC 줄 = 유니버스 명단"
    po = {r["ticker"].strip() for r in _rows(REPO / "ops" / "quant" / "watchlist_priceonly_export_generated.csv") if r["ticker"].strip()}
    assert {r["티커"] for r in rows if r["구분"] == "가격전용"} == po, "가격전용 줄 = 가격전용 명단"
    for r in rows:
        if r["구분"] == "가격전용":
            assert r["매출TTM"] == "" and r["메모"].startswith("재무 없음"), "가격전용은 재무를 지어내지 않는다"


def test_per_agrees_with_hist_multiples_within_tolerance():
    """같은 팩트에서 따로 만든 두 P/E가 어긋나면 한쪽이 틀린 것이다 — 중앙값 비율 1 ± 0.05."""
    lineup = {r["티커"]: r for r in _rows(REPO / "ops" / "quant" / "fundamentals_lineup.csv")}
    hist = {r["ticker"]: r for r in _rows(REPO / "ops" / "quant" / "hist_multiples.csv")}
    ratios = sorted(float(lineup[t]["PER"]) / float(hist[t]["pe_now"]) for t in lineup
                    if lineup[t]["PER"] and hist.get(t, {}).get("pe_now"))
    assert len(ratios) >= 20, "대조할 종목이 너무 적다"
    assert abs(ratios[len(ratios) // 2] - 1) <= 0.05, ratios


def test_lines_file_is_confirmed_by_the_boss_and_output_says_so():
    p = REPO / "ops" / "ledgers" / "valuation_lines.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["상태"] == "확정 기준선" and "확정" in d, "2026-10-14 대표 「동의」로 확정 — 값 변경은 대표 결정"
    assert set(d["기준"]) == {"저PER", "저PBR", "고ROE", "영업이익률", "매출성장"}
    rows = _rows(REPO / "ops" / "quant" / "fundamentals_lineup.csv")
    assert {r["기준선상태"] for r in rows if r["기준선충족"]} == {"확정 기준선"}


def test_no_recommendation_or_holdings_words():
    text = (REPO / "ops" / "quant" / "fundamentals_lineup.csv").read_text(encoding="utf-8")
    for w in ("매수", "매도", "추천", "NAV", "평단", "보유비중"):
        assert w not in text, w
