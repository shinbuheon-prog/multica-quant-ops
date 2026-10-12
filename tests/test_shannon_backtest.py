"""tools/shannon_backtest.py 계산 검사 (2026-10-12)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("shannon_backtest", Path(__file__).resolve().parents[1] / "tools/shannon_backtest.py")
sb = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sb)  # type: ignore[union-attr]


def test_주식_100퍼센트면_그냥_보유와_같다() -> None:
    v, _, trades = sb.rebalance([10, 20, 5, 15], 1.0, 0.05, 0.0, 0.0)
    assert abs(v - 1.5) < 1e-9 and trades == 0


def test_오르내리다_제자리면_도깨비가_이긴다() -> None:
    s = [10, 20, 10, 20, 10, 20, 10]
    v, _, trades = sb.rebalance(s, 0.5, 0.05, 0.0, 0.0)
    assert v > 1.0 and trades == 6   # 그냥 보유는 1.0 그대로


def test_월말_종가만_남긴다() -> None:
    rows = [("2026-09-01", 1.0), ("2026-09-30", 2.0), ("2026-10-01", 3.0), ("2026-10-09", 4.0)]
    assert sb.month_ends(rows) == [("2026-09-30", 2.0), ("2026-10-09", 4.0)]
