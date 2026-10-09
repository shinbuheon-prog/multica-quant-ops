"""순부채 · EBITDA (건전성 v2.1 레버리지 재료) — derive_metrics.net_debt_at · ebitda_ttm · derive 열 계약 (2026-10-09).

시험 자료의 숫자는 손계산 값이다. 기간말 날짜는 시험 입력일 뿐이다.
"""
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("derive_metrics", REPO / "tools" / "derive_metrics.py")
dm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dm)

END = "2026-06-30"


def _row(con, st, en, val, tag="T"):
    return {"ticker": "X", "concept": con, "start": st, "end": en, "val": str(val), "filed": "2026-08-01", "accn": "a",
            "tag": tag, "form": "10-K", "unit": "USD"}


def _bs(**pieces):
    """시점형 조각 {개념: (값, 태그)} + ASSETS → 로드된 한 종목."""
    rows = [_row("ASSETS", "", END, 1), _row("DA", "2026-01-01", END, 1)]   # DA 한 행 = 새 재료를 수집한 facts
    rows += [_row(c, "", END, v, tag) for c, (v, tag) in pieces.items()]
    return dm.load(rows)["X"]


def test_net_debt_sums_ltd_std_cp_minus_cash_and_securities():
    d = _bs(LTD=(900, "LongTermDebtNoncurrent"), DEBT_CUR=(100, "LongTermDebtCurrent"),
            CP=(50, "CommercialPaper"), CASH=(300, "Cash"), MKT=(200, "MarketableSecuritiesCurrent"))
    assert dm.net_debt_at(d, END) == (550.0, "ND=LTD+STD+CP-CASH-MKT", "")


def test_net_cash_is_negative_net_debt():
    d = _bs(LTD=(100, "LongTermDebtNoncurrent"), CASH=(300, "Cash"), MKT=(200, "MarketableSecuritiesCurrent"))
    assert dm.net_debt_at(d, END)[0] == -400.0


def test_debt_current_tag_already_contains_commercial_paper():
    d = _bs(LTD=(900, "LongTermDebtNoncurrent"), DEBT_CUR=(150, "DebtCurrent"),
            CP=(50, "CommercialPaper"), CASH=(300, "Cash"))
    nd, basis, _ = dm.net_debt_at(d, END)
    assert (nd, basis) == (750.0, "ND=LTD+STD-CASH")        # CP 50을 또 더하지 않는다


def test_ltd_total_tag_already_contains_current_portion():
    d = _bs(LTD=(1000, "LongTermDebt"), DEBT_CUR=(100, "LongTermDebtCurrent"), CASH=(300, "Cash"))
    nd, basis, _ = dm.net_debt_at(d, END)
    assert (nd, basis) == (700.0, "ND=LTD-CASH")            # 유동분 100은 LTD 총액에 이미 있다
    d2 = _bs(LTD=(1000, "LongTermDebt"), DEBT_CUR=(80, "ShortTermBorrowings"), CASH=(300, "Cash"))
    assert dm.net_debt_at(d2, END)[0] == 780.0               # 단기차입은 별개 항목이라 더한다


def test_missing_cash_or_ltd_is_blank_with_reason_not_zero():
    nd, basis, why = dm.net_debt_at(_bs(LTD=(1, "LongTermDebtNoncurrent")), END)
    assert (nd, basis) == (None, "") and "현금" in why
    nd, basis, why = dm.net_debt_at(_bs(CASH=(1, "Cash"), DEBT_CUR=(5, "DebtCurrent")), END)
    assert nd is None and "장기차입금" in why                 # 무차입인지 태그 누락인지 구분 못 하면 0으로 채우지 않는다


def _ttm_rows(oi, da):
    rows = []
    for st, en in (("2025-07-01", "2025-09-30"), ("2025-10-01", "2025-12-31"),
                   ("2026-01-01", "2026-03-31"), ("2026-04-01", END)):
        rows += [_row("OI", st, en, oi), _row("DA", st, en, da)]
    return rows


def test_ebitda_is_operating_income_plus_depreciation_ttm():
    d = dm.load(_ttm_rows(100, 50))["X"]
    assert dm.ebitda_ttm(d, END) == (600.0, "")
    d = dm.load([r for r in _ttm_rows(100, 50) if r["concept"] == "OI"])["X"]
    v, why = dm.ebitda_ttm(d, END)
    assert v is None and "감가상각" in why


def test_derive_writes_columns_and_ttm_basis():
    rows = _ttm_rows(100, 50) + [_row("ASSETS", "", END, 1), _row("LTD", "", END, 900, "LongTermDebtNoncurrent"),
                                 _row("CASH", "", END, 300)]
    out = dm.derive(dm.load(rows))[0]
    assert (out["net_debt"], out["ebitda_ttm"], out["net_debt_to_ebitda"]) == ("600", "600", "1.0000")
    assert "ND=LTD-CASH" in out["ttm_basis"] and "DA=4Q" in out["ttm_basis"]


def test_ebitda_nonpositive_leaves_ratio_blank_with_reason():
    rows = _ttm_rows(-100, 50) + [_row("ASSETS", "", END, 1), _row("LTD", "", END, 900, "LongTermDebtNoncurrent"),
                                  _row("CASH", "", END, 300)]
    out = dm.derive(dm.load(rows))[0]
    assert out["ebitda_ttm"] == "-200" and out["net_debt_to_ebitda"] == "" and "EBITDA가 0 이하" in out["note"]


def test_kill_series_skips_annual_fallback_periods():
    # 연간 값만 있고 asof가 연간 기간말과 다르면 FY폴백 → 킬 판정에 쓰지 않는다
    rows = [_row("OI", "2025-01-01", "2025-12-31", 100), _row("DA", "2025-01-01", "2025-12-31", 50),
            _row("ASSETS", "", END, 1), _row("LTD", "", END, 900, "LongTermDebtNoncurrent"), _row("CASH", "", END, 300)]
    assert dm.net_debt_to_ebitda_series(dm.load(rows)["X"]) == []


def test_facts_collected_before_new_concepts_give_blank_not_partial_sum():
    # DA 태그가 없으면 단기차입·CP·단기투자도 아직 안 받은 facts다 — LTD−CASH만의 부분 합을 값으로 내지 않는다
    rows = [_row("ASSETS", "", END, 1), _row("LTD", "", END, 900, "LongTermDebtNoncurrent"), _row("CASH", "", END, 300)]
    nd, basis, why = dm.net_debt_at(dm.load(rows)["X"], END)
    assert (nd, basis) == (None, "") and "collect-facts 재실행" in why


def test_company_with_unlisted_da_tag_still_gets_net_debt_when_other_new_concepts_collected():
    # DA 태그가 후보 밖인 회사(감가상각 행 없음)도 단기투자가 수집됐으면 재수집된 종목이다 — 순부채는 낸다, EBITDA만 빈다
    rows = [_row("ASSETS", "", END, 1), _row("LTD", "", END, 900, "LongTermDebtNoncurrent"),
            _row("CASH", "", END, 300), _row("MKT", "", END, 100, "ShortTermInvestments")]
    d = dm.load(rows)["X"]
    assert dm.net_debt_at(d, END) == (500.0, "ND=LTD-CASH-MKT", "")
    assert dm.ebitda_ttm(d, END)[0] is None
