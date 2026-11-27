"""derive_metrics.ttm_ex — 연간 폴백이 기본값이던 TTM을 올바른 TTM으로 바로잡은 계약 (2026-10-01 조사).

값은 XOM facts.csv 실값(단위 USD)을 그대로 쓴다 — 손계산 59.727 / 368.757 과 대조한다.
"""
import csv
import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


dm = _load("derive_metrics")
hm = _load("hist_multiples")

PERIOD_END = "2026-06-30"  # 시험 자료의 재무제표일 — 값은 시험 입력일 뿐이다


def _row(con, st, en, val, filed="2026-08-01"):
    return dict(ticker="X", concept=con, start=st, end=en, val=str(val), filed=filed, accn="a",
                tag="T", form="10-K", unit="USD")


def _xom_like():
    return dm.load([
        _row("OCF", "2025-01-01", "2025-06-30", 24503), _row("OCF", "2025-01-01", "2025-12-31", 51970),
        _row("OCF", "2026-01-01", PERIOD_END, 32260),
        _row("REV", "2025-01-01", "2025-06-30", 164636), _row("REV", "2025-01-01", "2025-12-31", 332238),
        _row("REV", "2026-01-01", PERIOD_END, 201155),
    ])["X"]


def test_fy_plus_ytd_minus_prior_ytd():
    v, basis, fen = dm.ttm_ex(_xom_like(), "OCF", PERIOD_END)
    assert (v, basis, fen) == (51970 + 32260 - 24503, dm.TTM_BASIS_FY_YTD, "2025-12-31")
    assert dm.ttm_ex(_xom_like(), "REV", PERIOD_END)[0] == 332238 + 201155 - 164636


def test_ocf_margin_uses_true_ttm_not_prior_fy():
    out = dm.derive({"X": _xom_like() | {"inst": {("ASSETS", PERIOD_END): 1}}})[0]
    assert out["ocf_margin"] == f"{59727 / 368757:.4f}"
    assert out["ocf_margin"] != f"{51970 / 332238:.4f}"          # 예전 폴백 값이 아니다
    assert "OCF=FY+YTD" in out["ttm_basis"]


def test_four_adjacent_quarters_come_first():
    rows = [_row("REV", s, e, 10) for s, e in (("2025-07-01", "2025-09-30"), ("2025-10-01", "2025-12-31"),
                                               ("2026-01-01", "2026-03-31"), ("2026-04-01", PERIOD_END))]
    rows.append(_row("REV", "2025-01-01", "2025-12-31", 999))
    assert dm.ttm_ex(dm.load(rows)["X"], "REV", PERIOD_END) == (40, dm.TTM_BASIS_4Q, None)


def test_fy_ending_on_asof_is_the_ttm():
    d = dm.load([_row("REV", "2025-07-01", PERIOD_END, 500)])["X"]
    assert dm.ttm_ex(d, "REV", PERIOD_END) == (500, dm.TTM_BASIS_FY_ASOF, PERIOD_END)


def test_missing_ytd_falls_back_to_annual_and_says_so():
    d = dm.load([_row("INT", "2025-01-01", "2025-12-31", 7)])["X"]
    assert dm.ttm_ex(d, "INT", PERIOD_END) == (7, dm.TTM_BASIS_FY_FALLBACK, "2025-12-31")
    assert "INT=FY폴백(2025-12-31)" in dm.ttm_basis_text(d, PERIOD_END)


def test_missing_prior_year_ytd_also_falls_back():
    d = dm.load([_row("REV", "2025-01-01", "2025-12-31", 100), _row("REV", "2026-01-01", PERIOD_END, 60)])["X"]
    assert dm.ttm_ex(d, "REV", PERIOD_END)[1] == dm.TTM_BASIS_FY_FALLBACK


def test_no_annual_means_none():
    assert dm.ttm_ex(dm.load([_row("REV", "2026-01-01", PERIOD_END, 60)])["X"], "REV", PERIOD_END) == (None, dm.TTM_BASIS_NONE, None)


def test_facts_without_filed_date_are_ignored():
    d = dm.load([_row("REV", "2025-01-01", "2025-12-31", 100, filed="")]).get("X")
    assert d is None


FACTS = REPO / "ops" / "facts" / "facts.csv"


@pytest.mark.skipif(not FACTS.exists(), reason="facts.csv 없음")
def test_matches_hist_multiples_quarter_sum_on_real_facts():
    """정답지 대조 — hist_multiples.quarters()가 Q4를 연간−3분기로 만든 4분기 합과 FY+YTD 값이 같다."""
    rows = list(csv.DictReader(open(FACTS, encoding="utf-8-sig")))
    D = dm.load(rows)
    H = hm.load_facts(rows)
    checked = 0
    for t, d in D.items():
        asof, _ = dm.latest_inst(d, "ASSETS")
        if not asof:
            continue
        for con in ("REV", "NI"):
            v, basis, _ = dm.ttm_ex(d, con, asof)
            if basis != dm.TTM_BASIS_FY_YTD:
                continue
            q = hm.quarters(H[t][con])
            ends = sorted(e for e in q if e <= asof)[-4:]
            if len(ends) < 4 or ends[-1] != asof:
                continue
            # 허용 0.1%: 회사가 공시한 분기·누계 값 자체가 반올림으로 어긋난다(ETN 매출 2025 H1 13,404 + Q3 6,988 = 20,392 ≠ 9개월 20,393 → 100만 달러)
            assert abs(sum(q[e][0] for e in ends) - v) <= 1e-3 * max(1.0, abs(v)), (t, con)
            checked += 1
    assert checked >= 20            # 대조가 실제로 일어났다(빈 통과 방지)


def test_weighted_average_shares_are_compared_not_summed():
    """가중평균 주식수는 비가산 — FY+YTD−전년YTD를 쓰면 증가가 감소로 뒤집힌다(Codex 리뷰, ALAB 실측)."""
    d = dm.load([_row("SH", "2025-01-01", "2025-06-30", 178281), _row("SH", "2025-01-01", "2025-12-31", 179551),
                 _row("SH", "2026-01-01", PERIOD_END, 182254)])["X"]
    assert dm.avg_pair(d, "SH", PERIOD_END) == (182254, 178281)        # 올해 누계 평균 vs 전년 동기 누계 평균
    assert dm.ttm_ex(d, "SH", PERIOD_END)[0] != 182254                  # 합산식은 여전히 쓸 수 없는 값을 낸다 — 주식수에 쓰지 않는다


def test_avg_pair_uses_annual_when_fy_ends_on_asof_and_falls_back_to_annual_pair():
    d = dm.load([_row("SH", "2024-07-01", "2025-06-30", 100), _row("SH", "2025-07-01", PERIOD_END, 110)])["X"]
    assert dm.avg_pair(d, "SH", PERIOD_END) == (110, 100)
    d2 = dm.load([_row("SH", "2024-01-01", "2024-12-31", 90), _row("SH", "2025-01-01", "2025-12-31", 95)])["X"]
    assert dm.avg_pair(d2, "SH", PERIOD_END) == (95, 90)                # 누계가 없으면 직전 연간 대 그 전 연간
    assert dm.avg_pair(dm.load([_row("REV", "2025-01-01", "2025-12-31", 1)])["X"], "SH", PERIOD_END) == (None, None)


@pytest.mark.skipif(not FACTS.exists(), reason="facts.csv 없음")
def test_alab_piotroski_item7_shares_increased_on_real_facts():
    """실제 facts로 본다: avg_pair는 **회사가 보고한** 올해 누계 평균과 전년 동기 누계 평균을 그대로 고른다.

    facts.csv는 분기마다 새 값으로 넘어간다. 값을 박아 두면 그때마다 깨지므로(2026-06-30 기준 182,254 · 178,281천 주 →
    2026-09-30 기준 182,871 · 178,961천 주) 「합산으로 만든 값이 아니라 보고된 두 누계 값」이라는 성질을 본다(2026-11-27).
    """
    rows = list(csv.DictReader(open(FACTS, encoding="utf-8-sig")))
    D = dm.load(rows)
    asof = dm.latest_inst(D["ALAB"], "ASSETS")[0]
    cur, prior = dm.avg_pair(D["ALAB"], "SH", asof)
    assert cur is not None and prior is not None
    sh = [r for r in rows if r["ticker"] == "ALAB" and r["concept"] == "SH"]
    ytd_start = min(r["start"] for r in sh if r["end"] == asof)         # 같은 끝날의 가장 긴 기간 = 올해 누계

    def reported(start: str, end: str) -> set[float]:
        return {float(r["val"]) for r in sh if r["start"] == start and r["end"] == end}

    def year_before(d: str) -> str:
        return f"{int(d[:4]) - 1}{d[4:]}"

    assert cur in reported(ytd_start, asof)
    assert prior in reported(year_before(ytd_start), year_before(asof))  # 전년 **동기** 누계 — 직전 분기나 연간이 아니다
    assert dm.ttm_ex(D["ALAB"], "SH", asof)[0] != cur                    # 합산식은 다른 값을 낸다 — 주식수에 쓰지 않는다
