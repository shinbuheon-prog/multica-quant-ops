"""건전성 v2 「모델 비적용」 계약 — derived에 행이 없는 부적용 종목(CCJ)도 행이 나온다.

CCJ는 40-F 제출사라 SEC companyfacts에 us-gaap이 없어 facts·derived에서 빠지고, 웹이
「유니버스 중 1종목 없음」 경고를 띄웠다(2026-10-01 collect-facts 로그로 확정).
"""
import copy
import csv
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FIN_PERIOD_END = "FY-END"  # 재무제표 기준일 자리 — 값은 시험에 상관없어 날짜를 박지 않는다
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
    return {r["ticker"]: r for r in hs.run([{"ticker": "AA", "asof": FIN_PERIOD_END, "cr": "3"},
                                            {"ticker": "BANK", "asof": FIN_PERIOD_END, "cr": "9"}], RUBRIC)}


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


def test_na_state_is_distinct_from_zero_and_from_unscorable():
    """「모델 비적용」은 0점도 결측(산출불가)도 아니다 — 같은 빈 점수라도 note·n_items로 갈라진다."""
    rub = dict(RUBRIC, min_items=1)
    out = {r["ticker"]: r for r in hs.run([{"ticker": "ZERO", "cr": "0.1"}, {"ticker": "GAP", "cr": ""}],
                                          dict(rub, not_applicable={"_설명": "x", "NOFACTS": "us-gaap 없음"}))}
    assert out["ZERO"]["health_v2"] == "0"                         # 진짜 0점은 숫자로 남는다
    assert out["GAP"]["health_v2"] == "" and out["GAP"]["note"].startswith("산출불가")
    assert out["NOFACTS"]["health_v2"] == "" and out["NOFACTS"]["note"].startswith("모델 비적용")
    assert out["NOFACTS"]["note"] != out["GAP"]["note"]


def test_real_data_other_tickers_unchanged_by_ccj_na():
    """실제 derived·루브릭으로 CCJ를 비적용에 넣어도 다른 종목의 점수·등급·순위는 그대로다."""
    rub = json.loads((REPO / "ops/ledgers/health_rubric.json").read_text(encoding="utf-8"))
    derived = list(csv.DictReader(open(REPO / "ops/metrics/derived.csv", encoding="utf-8-sig")))
    without = copy.deepcopy(rub)
    without["not_applicable"].pop("CCJ")
    a = {r["ticker"]: r for r in hs.run(derived, without)}
    b = {r["ticker"]: r for r in hs.run(derived, rub)}
    assert "CCJ" not in a and b["CCJ"]["note"].startswith("모델 비적용")
    assert {t: r for t, r in b.items() if t != "CCJ"} == a        # 행 전체(점수·등급·근거·v1)가 같다

    def rank(rows):
        scored = [(float(r["health_v2"]), t) for t, r in rows.items() if r["health_v2"] != ""]
        return [t for _, t in sorted(scored, key=lambda x: (-x[0], x[1]))]

    assert rank(a) == rank(b)


def test_real_ccj_row_names_the_confirmed_reason():
    na = json.loads((REPO / "ops/ledgers/health_rubric.json").read_text(encoding="utf-8"))["not_applicable"]["CCJ"]
    assert "us-gaap" in na and "ifrs-full" in na and "40-F" in na
