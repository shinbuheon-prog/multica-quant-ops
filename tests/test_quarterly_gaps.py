"""q_series의 YTD 차감 + 분기 결측 조사(tools/quarterly_gaps.py) — 2026-10-09.

기대값은 손계산이다. 날짜는 시험 입력일이고 ON 값은 facts.csv 원문(CAPEX 누계)을 옮긴 것이다.
"""
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kc = _load("kill_check")
qg = _load("quarterly_gaps")


def _r(con, st, en, val, t="X", form="10-Q"):
    return {"ticker": t, "concept": con, "start": st, "end": en, "val": str(val), "filed": "2026-08-01", "accn": "a", "form": form}


def _d(rows):
    return kc.load_facts(rows)["X"]


def _q(d, con, **kw):
    return [(en, round(v, 6), dv) for en, v, dv in kc.q_series(d, con, **kw)]


# 현금흐름표: 누계 100(89일) · 250(180일) · 420(272일) · 연간 600(364일)
YTD = [("2025-01-01", "2025-03-31", 100), ("2025-01-01", "2025-06-30", 250),
       ("2025-01-01", "2025-09-30", 420), ("2025-01-01", "2025-12-31", 600)]


def test_ytd_only_concept_gets_all_four_quarters():
    # Q1 = 100 (89일 = 3개월 값) · Q2 = 250−100 = 150 · Q3 = 420−250 = 170 · Q4 = 600−420 = 180
    d = _d([_r("OCF", st, en, v) for st, en, v in YTD])
    assert _q(d, "OCF") == [("2025-12-31", 180.0, True), ("2025-09-30", 170.0, True),
                            ("2025-06-30", 150.0, True), ("2025-03-31", 100.0, False)]


def test_ytd_off_reproduces_old_behavior_only_q1():
    d = _d([_r("OCF", st, en, v) for st, en, v in YTD])
    assert _q(d, "OCF", ytd=False) == [("2025-03-31", 100.0, False)]


def test_direct_three_month_values_win_over_ytd_difference():
    # 3개월 값 Q1~Q3 = 10·20·30 과 누계 10·35·65(일부러 어긋나게)가 같이 있으면 3개월 값이 이긴다
    rows = [_r("REV", "2025-01-01", "2025-03-31", 10), _r("REV", "2025-04-01", "2025-06-30", 20),
            _r("REV", "2025-07-01", "2025-09-30", 30), _r("REV", "2025-01-01", "2025-06-30", 35),
            _r("REV", "2025-01-01", "2025-09-30", 65), _r("REV", "2025-01-01", "2025-12-31", 100)]
    got = _q(_d(rows), "REV")
    assert got == [("2025-12-31", 40.0, True), ("2025-09-30", 30.0, False),     # Q4 = 100−(10+20+30)
                   ("2025-06-30", 20.0, False), ("2025-03-31", 10.0, False)]
    assert got == _q(_d(rows), "REV", ytd=False)


def test_no_prior_cumulative_means_no_quarter_not_a_guess():
    # SPCX 꼴: 6개월 누계(180일)와 연간만 있고 Q1 누계가 없다 → Q2·Q4 모두 만들 수 없다
    d = _d([_r("OCF", "2025-01-01", "2025-06-30", 250), _r("OCF", "2025-01-01", "2025-12-31", 600)])
    assert _q(d, "OCF") == []


def test_ytd_difference_follows_52_53_week_fiscal_calendar():
    # ON CAPEX(원문): 93일 147.6 · 184일 225.8 · 275일 272.1 · 연간 341.2 (단위 백만)
    # Q2 = 225.8−147.6 = 78.2 · Q3 = 272.1−225.8 = 46.3 · Q4 = 341.2−272.1 = 69.1
    d = _d([_r("CAPEX", "2025-01-01", "2025-04-04", 147.6), _r("CAPEX", "2025-01-01", "2025-07-04", 225.8),
            _r("CAPEX", "2025-01-01", "2025-10-03", 272.1), _r("CAPEX", "2025-01-01", "2025-12-31", 341.2)])
    assert _q(d, "CAPEX") == [("2025-12-31", 69.1, True), ("2025-10-03", 46.3, True),
                              ("2025-07-04", 78.2, True), ("2025-04-04", 147.6, False)]


def test_fcf_uses_ytd_derived_quarters():
    # OCF 누계 100·250 − CAPEX 누계 40·130 → Q2 FCF = (250−100) − (130−40) = 150 − 90 = 60
    rows = [_r("OCF", "2025-01-01", "2025-03-31", 100), _r("OCF", "2025-01-01", "2025-06-30", 250),
            _r("CAPEX", "2025-01-01", "2025-03-31", 40), _r("CAPEX", "2025-01-01", "2025-06-30", 130)]
    got = [(en, round(v, 6)) for en, v, _ in kc.METRICS["fcf_q"][1](_d(rows))]
    assert got == [("2025-06-30", 60.0), ("2025-03-31", 60.0)]


# ── 결측 조사 도구 ─────────────────────────────────────────────────────────────
def _rows_with_balance(ends):
    return [_r("ASSETS", "", en, 1) for en in ends]


def test_gap_table_counts_before_and_after_ytd():
    ends = ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"]
    rows = _rows_with_balance(ends) + [_r("OCF", "2025-01-01", en, v) for en, v in
                                       (("2025-03-31", 100), ("2025-06-30", 250), ("2025-09-30", 420), ("2025-12-31", 600))]
    out = {r["concept"]: r for r in qg.analyse(rows, {"X"})}
    # 최근 4분기: D(Q1, 89일) + Y·Y·Y. 앞 4분기는 개념 시작 이전
    assert out["OCF"]["pattern"] == "----DYYY"
    assert (out["OCF"]["direct"], out["OCF"]["ytd_only"]) == (1, 3)
    assert (out["OCF"]["gaps_before_fix"], out["OCF"]["gaps_after_ytd"]) == (7, 4)
    assert out["OCF"]["cause"].startswith("개념 시작 이전")


def test_gap_table_classifies_foreign_and_empty_concepts():
    ends = ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"]
    rows = [dict(r, form="20-F") for r in _rows_with_balance(ends)]
    out = {r["concept"]: r for r in qg.analyse(rows, {"X"})}
    assert out["REV"]["cause"].startswith("외국 발행사")
    dom = {r["concept"]: r for r in qg.analyse(_rows_with_balance(ends), {"X"})}
    assert dom["GP"]["cause"].startswith("개념 행 0")
    assert qg.analyse([], {"Z"})[0]["cause"] == "수집 0행:8"


def test_gap_table_follows_52_53_week_quarter_ends():
    # 월말이 아닌 기간말(금요일 기준)도 칸이 어긋나지 않는다 — LHX 꼴
    ends = ["2025-04-04", "2025-07-04", "2025-10-03", "2025-12-31", "2026-04-03", "2026-07-03"]
    rows = _rows_with_balance(ends) + [_r("REV", st, en, 5) for st, en in
                                       (("2025-01-01", "2025-04-04"), ("2025-04-05", "2025-07-04"),
                                        ("2025-07-05", "2025-10-03"), ("2025-10-04", "2025-12-31"),
                                        ("2026-01-01", "2026-04-03"), ("2026-04-04", "2026-07-03"))]
    out = {r["concept"]: r for r in qg.analyse(rows, {"X"})}
    assert out["REV"]["pattern"].endswith("DDDDDD")
