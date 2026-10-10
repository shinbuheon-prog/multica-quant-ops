"""킬 지표 4종 — op_margin_q_chg · fcf_yoy_q · dio_q · cash_runway_q (2026-10-09).

합성 분기 시계열의 기대값은 손계산이다(각 시험 위 주석). 기간말 날짜는 시험 입력일 뿐이다.
"""
import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("kill_check", REPO / "tools" / "kill_check.py")
kc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kc)

# 분기 여섯 개 (start, end) — 80~100일짜리
QS = [("2025-01-01", "2025-03-31"), ("2025-04-01", "2025-06-30"), ("2025-07-01", "2025-09-30"),
      ("2025-10-01", "2025-12-31"), ("2026-01-01", "2026-03-31"), ("2026-04-01", "2026-06-30")]
ENDS = [e for _, e in QS]


def _r(con, st, en, val):
    return {"ticker": "X", "concept": con, "start": st, "end": en, "val": str(val), "filed": "2026-08-01", "accn": "a"}


def _dur(con, vals, qs=QS):
    return [_r(con, st, en, v) for (st, en), v in zip(qs, vals)]


def _inst(con, vals, ends=ENDS):
    return [_r(con, "", en, v) for en, v in zip(ends, vals)]


def _load(rows):
    return kc.load_facts(rows)["X"]


def _vals(series):
    return [(en, round(v, 6)) for en, v, _ in series]


# ── op_margin_q_chg ────────────────────────────────────────────────────────────
def test_op_margin_chg_is_difference_from_prior_quarter():
    # OI/REV = 20/200 · 12/100 · 9/100 · 16/200 · 7/100 · 6/100 = 0.10 · 0.12 · 0.09 · 0.08 · 0.07 · 0.06
    # 차이(최신순): 0.06−0.07=−0.01 · 0.07−0.08=−0.01 · 0.08−0.09=−0.01 · 0.09−0.12=−0.03 · 0.12−0.10=+0.02
    d = _load(_dur("OI", [20, 12, 9, 16, 7, 6]) + _dur("REV", [200, 100, 100, 200, 100, 100]))
    got = kc.METRICS["op_margin_q_chg"][1](d)
    assert [en for en, _, _ in got] == ENDS[:0:-1]
    assert [v for _, v, _ in got] == pytest.approx([-0.01, -0.01, -0.01, -0.03, 0.02])


def test_op_margin_chg_skips_a_missing_quarter_instead_of_bridging():
    # 2025-09-30 분기가 없으면 12-31의 「직전 분기」가 없다 — 06-30과 이어 붙이지 않는다
    qs = [QS[0], QS[1], QS[3], QS[4]]
    d = _load(_dur("OI", [10, 12, 8, 7], qs) + _dur("REV", [100, 100, 100, 100], qs))
    got = kc.METRICS["op_margin_q_chg"][1](d)
    assert _vals(got) == [("2026-03-31", -0.01), ("2025-06-30", 0.02)]


def test_op_margin_chg_rule_fires_after_two_consecutive_declines():
    d = _load(_dur("OI", [20, 12, 9, 16, 7, 6]) + _dur("REV", [200, 100, 100, 200, 100, 100]))
    rule = {"ticker": "X", "id": "K3", "kind": "quant", "metric": "op_margin_q_chg", "op": "<", "threshold": 0.0,
            "consecutive": 2, "near": 0.005}
    st, detail = kc.evaluate(rule, d)
    assert st == "발동"
    assert "-1.00%p" in detail


def test_op_margin_chg_rule_not_fired_when_latest_quarter_improves():
    # 마지막 분기 영업이익 7→9: 0.09−0.07=+0.02 → 최근 2회 중 하나가 개선
    d = _load(_dur("OI", [20, 12, 9, 16, 7, 9]) + _dur("REV", [200, 100, 100, 200, 100, 100]))
    rule = {"ticker": "X", "id": "K3", "kind": "quant", "metric": "op_margin_q_chg", "op": "<", "threshold": 0.0,
            "consecutive": 2, "near": 0.005}
    assert kc.evaluate(rule, d)[0] == "미발동"


# ── fcf_yoy_q ──────────────────────────────────────────────────────────────────
def test_fcf_yoy_matches_hand_calc():
    # FCF = OCF − CAPEX = 80 · 60 · 40 · 20 · 10 · 5  (OCF 100·80·60·50·40·35, CAPEX 20·20·20·30·30·30)
    # 전년동기 대비: 2026-03 (10−80)/80 = −0.875 · 2026-06 (5−60)/60 = −0.916667
    d = _load(_dur("OCF", [100, 80, 60, 50, 40, 35]) + _dur("CAPEX", [20, 20, 20, 30, 30, 30]))
    got = kc.METRICS["fcf_yoy_q"][1](d)
    assert _vals(got) == [("2026-06-30", -0.916667), ("2026-03-31", -0.875)]


def test_fcf_yoy_direction_is_right_when_prior_fcf_negative():
    # 전년 FCF −100 → 올해 −50: 개선이므로 +0.5 (v/|전년|−1 식이면 −1.5로 뒤집힌다)
    qs = [QS[0], QS[4]]
    d = _load(_dur("OCF", [0, 50], qs) + _dur("CAPEX", [100, 100], qs))
    assert _vals(kc.METRICS["fcf_yoy_q"][1](d)) == [("2026-03-31", 0.5)]


def test_fcf_yoy_rule_fires_after_two_quarters_of_minus_20_percent():
    d = _load(_dur("OCF", [100, 80, 60, 50, 40, 35]) + _dur("CAPEX", [20, 20, 20, 30, 30, 30]))
    rule = {"ticker": "X", "id": "K1", "kind": "quant", "metric": "fcf_yoy_q", "op": "<=", "threshold": -0.2,
            "consecutive": 2, "near": 0.05}
    assert kc.evaluate(rule, d)[0] == "발동"


def test_fcf_yoy_without_capex_is_unjudgeable_not_zero_filled():
    d = _load(_dur("OCF", [100, 80, 60, 50, 40, 35]))
    rule = {"ticker": "X", "id": "K1", "kind": "quant", "metric": "fcf_yoy_q", "op": "<=", "threshold": -0.2,
            "consecutive": 1}
    assert kc.evaluate(rule, d)[0] == "판정불가"


# ── dio_q ──────────────────────────────────────────────────────────────────────
def test_dio_is_inventory_over_quarter_cogs_times_91():
    # 재고 50·60·70·80·90·200, 매출원가 100·120·140·160·180·200
    # DIO = 재고÷매출원가×91: 45.5 · 45.5 · 45.5 · 45.5 · 45.5 · 91.0
    d = _load(_inst("INV", [50, 60, 70, 80, 90, 200]) + _dur("COGS", [100, 120, 140, 160, 180, 200]))
    got = kc.METRICS["dio_q"][1](d)
    assert [v for _, v, _ in got] == pytest.approx([91.0, 45.5, 45.5, 45.5, 45.5, 45.5])
    assert got[0][0] == "2026-06-30"


def test_dio_uses_derived_q4_cogs_and_marks_it():
    # COGS 1~3분기 100·110·120, 연간 460 → Q4 = 460−330 = 130. 재고 65 → 65÷130×91 = 45.5 (파생 표시)
    qs = QS[:3]
    rows = _dur("COGS", [100, 110, 120], qs) + [_r("COGS", "2025-01-01", "2025-12-31", 460)] + _inst("INV", [65], ["2025-12-31"])
    got = kc.METRICS["dio_q"][1](_load(rows))
    assert [(en, round(v, 6), dv) for en, v, dv in got] == [("2025-12-31", 45.5, True)]


def test_dio_rule_fires_above_185_days():
    # 재고 400 ÷ 매출원가 200 × 91 = 182 → 미발동(근접대 185±10 안) ; 재고 420 → 191.1 → 발동
    rule = {"ticker": "X", "id": "K1", "kind": "quant", "metric": "dio_q", "op": ">", "threshold": 185, "consecutive": 1,
            "near": 10}
    d1 = _load(_inst("INV", [400], ["2026-06-30"]) + _dur("COGS", [200], [QS[5]]))
    d2 = _load(_inst("INV", [420], ["2026-06-30"]) + _dur("COGS", [200], [QS[5]]))
    assert kc.evaluate(rule, d1)[0] == "근접"
    assert kc.evaluate(rule, d2)[0] == "발동"


def test_dio_without_inventory_or_cogs_is_unjudgeable():
    rule = {"ticker": "X", "id": "K1", "kind": "quant", "metric": "dio_q", "op": ">", "threshold": 185, "consecutive": 1}
    assert kc.evaluate(rule, _load(_dur("OI", [1])))[0] == "판정불가"
    assert kc.evaluate(rule, _load(_inst("INV", [400], ["2026-06-30"])))[0] == "판정불가"


# ── cash_runway_q ──────────────────────────────────────────────────────────────
def test_runway_is_cash_over_burn_times_three_months():
    # 최신 분기 FCF = 30−90 = −60, 현금 120 → 120÷60×3 = 6.0개월
    # 직전 분기 FCF = 40−70 = −30, 현금 150 → 150÷30×3 = 15.0개월
    qs = QS[4:]
    d = _load(_dur("OCF", [40, 30], qs) + _dur("CAPEX", [70, 90], qs) + _inst("CASH", [150, 120], ENDS[4:]))
    assert _vals(kc.METRICS["cash_runway_q"][1](d)) == [("2026-06-30", 6.0), ("2026-03-31", 15.0)]


def test_runway_is_blank_when_latest_fcf_is_not_negative():
    # 최신 FCF = 100−90 = +10 → 소진 없음(해당 없음). 직전 분기의 옛 소진값으로 지금을 판정하지 않는다
    qs = QS[4:]
    d = _load(_dur("OCF", [40, 100], qs) + _dur("CAPEX", [70, 90], qs) + _inst("CASH", [150, 120], ENDS[4:]))
    assert kc.METRICS["cash_runway_q"][1](d) == []
    rule = {"ticker": "X", "id": "K5", "kind": "quant", "metric": "cash_runway_q", "op": "<", "threshold": 12, "consecutive": 1}
    assert kc.evaluate(rule, d)[0] == "판정불가"


def test_runway_zero_fcf_is_not_applicable():
    qs = QS[5:]
    d = _load(_dur("OCF", [90], qs) + _dur("CAPEX", [90], qs) + _inst("CASH", [120], ENDS[5:]))
    assert kc.METRICS["cash_runway_q"][1](d) == []


def test_runway_stops_at_first_non_burn_quarter_going_back():
    # 최신 −60(6.0) · 직전 +10 · 그 전 −30 → 최신 하나만 (이어진 소진 분기)
    qs = QS[3:]
    d = _load(_dur("OCF", [60, 100, 30], qs) + _dur("CAPEX", [90, 90, 90], qs) + _inst("CASH", [150, 130, 120], ENDS[3:]))
    # 분기별 FCF: 12-31 = −30 · 03-31 = +10 · 06-30 = −60
    assert _vals(kc.METRICS["cash_runway_q"][1](d)) == [("2026-06-30", 6.0)]


def test_runway_rule_fires_under_12_months_and_needs_cash():
    qs = QS[5:]
    rule = {"ticker": "X", "id": "K5", "kind": "quant", "metric": "cash_runway_q", "op": "<", "threshold": 12, "consecutive": 1,
            "near": 3}
    d = _load(_dur("OCF", [30], qs) + _dur("CAPEX", [90], qs) + _inst("CASH", [120], ENDS[5:]))
    assert kc.evaluate(rule, d)[0] == "발동"            # 6.0개월 < 12
    d_nocash = _load(_dur("OCF", [30], qs) + _dur("CAPEX", [90], qs))
    assert kc.evaluate(rule, d_nocash)[0] == "판정불가"


def test_new_metrics_registered_and_collect_facts_has_candidate_tags():
    for m in ("op_margin_q_chg", "fcf_yoy_q", "dio_q", "cash_runway_q"):
        assert m in kc.METRICS
    spec = importlib.util.spec_from_file_location("collect_facts", REPO / "tools" / "collect_facts.py")
    cf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cf)
    assert cf.CONCEPTS["INV"] and cf.CONCEPTS["COGS"]


# ── 「n분기 연속」은 이웃한 분기여야 한다 ─────────────────────────────────────────
def test_consecutive_requires_adjacent_quarters():
    # 3월 분기만 있는 열: 2026-03(−46.6% 꼴)과 2025-03은 이웃이 아니다 → 2분기 연속으로 세지 않는다
    qs = [QS[0], QS[4]]
    d = _load(_dur("OCF", [100, 40], qs) + _dur("CAPEX", [20, 30], qs) + _dur("OI", [1, 1], qs))
    rule = {"ticker": "X", "id": "K1", "kind": "quant", "metric": "ocf_q", "op": "<", "threshold": 1e9, "consecutive": 2}
    st, detail = kc.evaluate(rule, d)
    assert st == "판정불가" and "이웃하지 않음" in detail
    assert kc.evaluate(dict(rule, consecutive=1), d)[0] == "발동"      # 한 분기짜리 규칙은 영향이 없다


def test_consecutive_adjacent_quarters_still_judged():
    d = _load(_dur("OCF", [100, 90], QS[4:]))
    rule = {"ticker": "X", "id": "K3", "kind": "quant", "metric": "ocf_q", "op": "<", "threshold": 1e9, "consecutive": 2}
    assert kc.evaluate(rule, d)[0] == "발동"


# ── 이상값 가드 (2026-10-09) ────────────────────────────────────────────────────
def test_outlier_ratio_is_pinned():
    # 기준값을 시험으로 고정 — 바꾸려면 이 시험도 같이 바꿔 이유를 남긴다
    assert kc.OUTLIER_RATIO == 50
    assert kc.OUTLIER_NEIGHBORS == 4
    assert kc.OUTLIER_MIN_NEIGHBORS == 2
    assert kc.OUTLIER_ASSET_MULT == 1.0


def _glw_like(first):
    # GLW CAPEX 2011-03-31 val=1000억 달러 사례를 줄인 것 — 이웃 분기는 2억 안팎
    qs = [("2011-01-01", "2011-03-31"), ("2011-04-01", "2011-06-30"), ("2011-07-01", "2011-09-30"), ("2011-10-01", "2011-12-31")]
    return _load(_dur("CAPEX", [first, 200, 210, 190], qs) + _inst("ASSETS", [5_000], ["2011-12-31"]))   # 최대 총자산 5,000


def test_outlier_quarter_is_excluded_from_series_and_noted():
    del kc.EXCLUDED[:]
    got = kc.q_series(_glw_like(100_000_000_000), "CAPEX")
    assert [en for en, _, _ in got] == ["2011-12-31", "2011-09-30", "2011-06-30"]
    assert [(c, en, v) for c, en, v, _ in kc.EXCLUDED] == [("CAPEX", "2011-03-31", 100_000_000_000)]


def test_value_just_under_ratio_is_kept():
    # 이웃 4개 중 가까운 셋만 쓰이지 않는다 — 가장 가까운 4개(200·210·190 뿐이므로 3개)의 중앙값 200 → 50배 = 10,000
    del kc.EXCLUDED[:]
    got = kc.q_series(_glw_like(9_999), "CAPEX")
    assert len(got) == 4 and not kc.EXCLUDED
    got = kc.q_series(_glw_like(10_000), "CAPEX")
    assert len(got) == 3 and kc.EXCLUDED


def test_too_few_neighbors_is_not_judged():
    d = _load(_dur("CAPEX", [100_000_000_000, 200], QS[:2]) + _inst("ASSETS", [5_000], ["2025-06-30"]))
    assert len(kc.q_series(d, "CAPEX")) == 2


def test_evaluate_leaves_exclusion_reason_in_detail():
    d = _glw_like(100_000_000_000)
    rule = {"ticker": "X", "id": "K1", "kind": "quant", "metric": "ocf_q", "op": "<", "threshold": 0, "consecutive": 1}
    d2 = _load(_dur("OCF", [100_000_000_000, 200, 210, 190], [("2011-01-01", "2011-03-31"), ("2011-04-01", "2011-06-30"),
                                                                ("2011-07-01", "2011-09-30"), ("2011-10-01", "2011-12-31")])
               + _inst("ASSETS", [5_000], ["2011-12-31"]))
    st, detail = kc.evaluate(rule, d2)
    assert st == "미발동" and "이상값 제외: OCF 2011-03" in detail
    st, detail = kc.evaluate(rule, d)       # OCF 없음 — 사유 꼬리표가 남지 않는다
    assert st == "판정불가" and "이상값 제외" not in detail


def test_facts_csv_glw_2011_is_dropped_but_file_untouched():
    import csv
    with open(REPO / "ops/facts/facts.csv", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    d = kc.load_facts(rows)["GLW"]
    got = kc.q_series(d, "CAPEX")
    assert "2011-03-31" not in [en for en, _, _ in got]
    assert any(r["ticker"] == "GLW" and r["concept"] == "CAPEX" and r["end"] == "2011-03-31" and r["val"] == "100000000000" for r in rows)


def _series(vals):
    ends = [("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"), ("2024-07-01", "2024-09-30"), ("2024-10-01", "2024-12-31"),
            ("2025-01-01", "2025-03-31"), ("2025-04-01", "2025-06-30"), ("2025-07-01", "2025-09-30"), ("2025-10-01", "2025-12-31")]
    return _load(_dur("CAPEX", vals, ends[:len(vals)]) + _inst("ASSETS", [5_000], ["2025-12-31"]))


def test_outlier_guard_keeps_normal_values_when_neighbors_are_near_zero_or_mixed_sign():
    # 이웃 중앙값이 우연히 0 근처(1)여도 — 종목 분기값 중앙값(1000)의 20% = 200이 하한이라 50배(10,000) 문턱이 서고 1,000은 남는다
    del kc.EXCLUDED[:]
    d = _series([1000, 1000, 1000, 1000, 1, 1, 1, 1000])
    assert len(kc.q_series(d, "CAPEX")) == 8 and not kc.EXCLUDED
    # 부호가 섞여도 절댓값으로 본다 — 정상 음수·양수 혼합은 남는다
    d = _series([-200, 210, -190, 205, -210, 195])
    assert len(kc.q_series(d, "CAPEX")) == 6 and not kc.EXCLUDED
    # 하한이 있어도 진짜 극단은 빠진다 — 음수 극단 −1,000억도
    d = _series([-200, 210, -190, 205, -100_000_000_000, 195])
    got = kc.q_series(d, "CAPEX")
    assert len(got) == 5 and [x[2] for x in kc.EXCLUDED] == [-100_000_000_000]
    assert kc.OUTLIER_FLOOR_RATIO == 0.2   # 기준값 고정


# ── gross_margin_q: GP 미공시 회사는 REV − COGS (2026-10-10) ────────────────────
def test_gross_margin_falls_back_to_rev_minus_cogs_when_gp_missing():
    # 매출 100·200, 매출원가 60·150, GP 없음 → 매출총이익 40·50 → 이익률 0.40·0.25 (파생 표시)
    qs = QS[:2]
    d = _load(_dur("REV", [100, 200], qs) + _dur("COGS", [60, 150], qs))
    got = kc.METRICS["gross_margin_q"][1](d)
    assert [(en, round(v, 6), dv) for en, v, dv in got] == [("2025-06-30", 0.25, True), ("2025-03-31", 0.4, True)]


def test_gross_margin_keeps_reported_gp_and_fills_only_missing_quarters():
    # 1분기는 원문 GP 45(REV−COGS면 40이지만 원문이 먼저), 2분기는 GP 없음 → 200−150 = 50
    qs = QS[:2]
    d = _load(_dur("REV", [100, 200], qs) + _dur("COGS", [60, 150], qs) + _dur("GP", [45], qs[:1]))
    got = {en: (round(v, 6), dv) for en, v, dv in kc.METRICS["gross_margin_q"][1](d)}
    assert got["2025-03-31"] == (0.45, False)
    assert got["2025-06-30"] == (0.25, True)


def test_gross_margin_without_gp_or_cogs_stays_empty():
    d = _load(_dur("REV", [100, 200], QS[:2]))
    assert kc.METRICS["gross_margin_q"][1](d) == []


def test_gross_margin_does_not_derive_when_cogs_exceeds_revenue():
    # 금융사처럼 「매출원가」가 매출보다 큰 분기(130 > 100)는 만들지 않는다 — 음의 이익률을 지어내지 않는다
    qs = QS[:2]
    d = _load(_dur("REV", [100, 200], qs) + _dur("COGS", [130, 150], qs))
    got = kc.METRICS["gross_margin_q"][1](d)
    assert [(en, round(v, 6)) for en, v, _ in got] == [("2025-06-30", 0.25)]


# ── 이상값 가드 ②: 규모 개연성 + 결측 조사 분리 (2026-10-09 후속) ───────────────────
def test_ratio_alone_does_not_exclude_a_real_jump():
    # OKLO CAPEX형: 이웃의 100배가 넘게 뛰었어도 총자산(3,357백만) 안의 값이면 정상이다
    qs = [("2024-01-01", "2024-03-31"), ("2025-01-01", "2025-03-31"), ("2026-01-01", "2026-03-31")]
    d = _load(_dur("CAPEX", [97_000, 332_000, 32_810_000], qs) + _inst("ASSETS", [3_357_882_000], ["2026-03-31"]))
    del kc.EXCLUDED[:]
    assert len(kc.q_series(d, "CAPEX")) == 3 and not kc.EXCLUDED


def test_asset_scale_alone_does_not_exclude_when_neighbors_are_similar():
    # 값이 총자산보다 커도 이웃이 비슷하면(비율 < 50) 뺄 근거가 없다
    d = _series([6_000, 7_000, 6_500, 6_200, 6_800, 7_100])
    del kc.EXCLUDED[:]
    assert len(kc.q_series(d, "CAPEX")) == 6 and not kc.EXCLUDED


def test_no_assets_means_no_judgment():
    d = _load(_dur("CAPEX", [100_000_000_000, 200, 210, 190], [("2011-01-01", "2011-03-31"), ("2011-04-01", "2011-06-30"),
                                                                ("2011-07-01", "2011-09-30"), ("2011-10-01", "2011-12-31")]))
    del kc.EXCLUDED[:]
    assert len(kc.q_series(d, "CAPEX")) == 4 and not kc.EXCLUDED


def test_guard_off_keeps_the_outlier_for_gap_measurement():
    del kc.EXCLUDED[:]
    got = kc.q_series(_glw_like(100_000_000_000), "CAPEX", guard=False)
    assert len(got) == 4 and not kc.EXCLUDED


def test_real_facts_only_the_impossible_value_is_excluded():
    import csv
    with open(REPO / "ops/facts/facts.csv", encoding="utf-8-sig") as fh:
        D = kc.load_facts(list(csv.DictReader(fh)))
    kept = {("BKR", "OI", "2020-03-31"), ("BKR", "NI", "2020-03-31"), ("CRSP", "REV", "2021-06-30"), ("OKLO", "CAPEX", "2026-03-31")}
    for t, c, en in kept:      # 2026-10-09 전수 측정에서 중앙값 배수만으로 잘못 빠졌던 실제 값
        assert en in [x[0] for x in kc.q_series(D[t], c)], (t, c, en)
    assert "2011-03-31" not in [x[0] for x in kc.q_series(D["GLW"], "CAPEX")]


def test_quarterly_gaps_does_not_use_the_guard():
    import re
    src = (REPO / "tools" / "quarterly_gaps.py").read_text(encoding="utf-8")
    calls = re.findall(r"kc\.q_series\([^)]*\)", src)
    assert calls and all("guard=False" in c for c in calls), calls
