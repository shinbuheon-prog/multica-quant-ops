"""공시일 as-of 검사 — 일부러 미래 값을 넣은 가짜 입력이 실패해야 한다 (2026-10-12 P-3)."""
from __future__ import annotations

from multica_quant_ops.backtest.lookahead import check_asof


def _q(pe: str, kd: str, rev: float, ni: float, eq: float | None = None) -> dict[str, str]:
    return {"ticker": "AAA", "period_end": pe, "period_type": "Q", "known_date": kd,
            "revenue": str(rev), "net_income": str(ni), "equity": "" if eq is None else str(eq)}


# 분기 5개 — 마지막 분기(2026-06-30)는 2026-08-05에야 공시됐다
PIT = [
    _q("2025-06-30", "2025-08-01", 100, 10, 500),
    _q("2025-09-30", "2025-11-01", 110, 11, 510),
    _q("2025-12-31", "2026-02-10", 120, 12, 520),
    _q("2026-03-31", "2026-05-01", 130, 13, 530),
    _q("2026-06-30", "2026-08-05", 140, 14, 540),
]
ASOF = "2026-07-15"   # 기간말은 지났지만 공시 전


def _panel(n: int, rev: float, ni: float, eq: float) -> dict[str, str]:
    return {"ticker": "AAA", "asof": ASOF, "n_visible_q": str(n), "ttm_rev": f"{rev:.6f}",
            "ttm_ni": f"{ni:.6f}", "equity": f"{eq:.6f}"}


def test_공시된_값만_쓴_패널은_통과한다() -> None:
    assert check_asof([_panel(4, 460, 46, 530)], PIT) == []


def test_공시_전_분기를_쓴_가짜_입력은_룩어헤드로_걸린다() -> None:
    v = check_asof([_panel(5, 500, 50, 540)], PIT)
    assert {x.field for x in v} == {"n_visible_q", "ttm_rev", "ttm_ni", "equity"}
    assert {x.reason for x in v} == {"룩어헤드"}
    rev = next(x for x in v if x.field == "ttm_rev")
    assert (rev.used, rev.expected) == (500.0, 460.0)


def test_값_하나만_미래여도_걸린다() -> None:
    v = check_asof([_panel(4, 460, 46, 540)], PIT)      # 자본만 2026-06-30 분기 값
    assert [(x.field, x.reason) for x in v] == [("equity", "룩어헤드")]


def test_원천과_다른_값은_불일치로_따로_센다() -> None:
    v = check_asof([_panel(4, 999, 46, 530)], PIT)
    assert [(x.field, x.reason) for x in v] == [("ttm_rev", "불일치")]


def test_공시일_없는_행은_어느_기준일에도_안_보인다() -> None:
    pit = PIT[:4] + [dict(PIT[4], known_date="")]
    assert check_asof([dict(_panel(4, 460, 46, 530), asof="2026-12-31")], pit) == []
    assert check_asof([dict(_panel(5, 500, 50, 540), asof="2026-12-31")], pit) != []


def test_분기가_4개_안_되면_TTM은_빈칸이어야_한다() -> None:
    row = {"ticker": "AAA", "asof": "2026-01-15", "n_visible_q": "2",
           "ttm_rev": "", "ttm_ni": "", "equity": "510.000000"}
    assert check_asof([row], PIT) == []
    assert check_asof([dict(row, ttm_rev="210.000000")], PIT)[0].field == "ttm_rev"   # 2분기로 메운 값
