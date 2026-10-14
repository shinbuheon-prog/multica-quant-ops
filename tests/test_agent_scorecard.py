"""AI 에이전트 성과표 — tools/agent_scorecard.py (2026-10-14, 피드백 루프 설계 ①). 네트워크 없이 순수 계산만 시험한다."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import agent_scorecard as sc


def test_self_test_passes():
    assert sc.self_test()


def test_committed_scorecard_is_well_formed_and_rates_are_consistent():
    p = REPO / "ops" / "quant" / "agent_scorecard.csv"
    with open(p, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        assert rd.fieldnames == sc.COLS
        rows = list(rd)
    assert rows
    for r in rows:
        n = int(r["prs"])
        if n:
            assert abs(float(r["merge_rate"]) - int(r["merged"]) / n) < 0.01
            assert int(r["night_merged"]) <= int(r["night_prs"]) <= n
        else:
            assert r["merge_rate"] == "" and r["median_hours_to_merge"] == ""


def test_no_interpretation_words_in_tool():
    src = (REPO / "tools" / "agent_scorecard.py").read_text(encoding="utf-8")
    assert "해석하지 않는다" in src
    for w in ("우수", "불량", "잘함", "못함"):
        assert w not in src, f"성과표는 숫자만 적는다 — 「{w}」 같은 판정어 금지"
