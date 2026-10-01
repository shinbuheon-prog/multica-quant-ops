"""건전성 v2 「모델 비적용」 계약 — derived에 행이 없는 부적용 종목(CCJ)도 행이 나온다.

CCJ는 40-F 제출사라 SEC companyfacts에 us-gaap이 없어 facts·derived에서 빠지고, 웹이
「유니버스 중 1종목 없음」 경고를 띄웠다(2026-10-01 collect-facts 로그로 확정).
"""
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("health_score", REPO / "tools" / "health_score.py")
hs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hs)

RUBRIC = {
    "items": {"유동성": {"metric": "cr", "low": 0.8, "high": 2.0, "invert": False, "points": 20}},
    "min_items": 1,
    "grades": [["A", 85], ["F", 0]],
    "not_applicable": {"_설명": "x", "BANK": "은행", "NOFACTS": "us-gaap 없음"},
}


def _rows():
    return {r["ticker"]: r for r in hs.run([{"ticker": "AA", "asof": "2026-06-30", "cr": "3"},
                                            {"ticker": "BANK", "asof": "2026-06-30", "cr": "9"}], RUBRIC)}


def test_na_ticker_without_derived_row_gets_a_row():
    r = _rows()["NOFACTS"]
    assert (r["health_v2"], r["grade_v2"], r["asof"]) == ("", "", "")
    assert r["note"] == "모델 비적용 — us-gaap 없음"


def test_na_ticker_with_derived_row_is_not_duplicated():
    out = hs.run([{"ticker": "BANK", "cr": "9"}], RUBRIC)
    assert [r["ticker"] for r in out].count("BANK") == 1


def test_description_key_never_becomes_a_row():
    assert "_설명" not in _rows()


def test_scored_ticker_is_unchanged():
    assert (_rows()["AA"]["health_v2"], _rows()["AA"]["grade_v2"]) == ("100", "A")


def test_real_rubric_lists_ccj_with_a_reason():
    na = json.loads((REPO / "ops/ledgers/health_rubric.json").read_text(encoding="utf-8"))["not_applicable"]
    assert na.get("CCJ", "").strip()
