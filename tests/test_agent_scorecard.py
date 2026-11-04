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


# 재작업 사유 코드 (2026-10-15, 피드백 루프 ④) ───────────────────────────────────────────────
def test_rework_reasons_read_the_last_reason_line_even_with_trailing_robot_line():
    body = "## 왜\n...\n\n재작업: 리뷰반영\n\n🤖 야간 작업자"
    assert sc.rework_reasons(body) == ["rework_review"]


def test_rework_reasons_missing_line_is_unstated_not_invented():
    assert sc.rework_reasons(None) == ["rework_unstated"]
    assert sc.rework_reasons("재작업 이야기는 없다") == ["rework_unstated"]
    assert sc.rework_reasons("재작업:") == ["rework_unstated"]


def test_rework_words_map_to_columns_and_unknown_goes_to_other():
    for word, col in sc.REWORK_WORDS.items():
        assert sc.rework_reasons(f"재작업: {word}") == [col]
    assert sc.rework_reasons("재작업: 새낱말") == ["rework_other"]
    assert set(sc.REWORK_WORDS.values()) | {"rework_unstated"} == set(sc.REWORK_COLS)


def test_score_counts_reason_columns_per_pr():
    today = sc.dt.date(2026, 10, 15)
    base = {"branch": "claude/x", "created_at": "2026-10-14T00:00:00Z", "merged_at": None, "state": "open",
            "commits": 1, "comments": 0}
    prs = [dict(base, number=1, body="재작업: 없음"), dict(base, number=2, body="재작업: CI빨강 · 원장재스캔"),
           dict(base, number=3, body="재작업: 충돌"), dict(base, number=4, body="")]
    s = sc.score(prs, today - sc.dt.timedelta(days=7), today)
    assert {c: s[c] for c in sc.REWORK_COLS} == {
        "rework_none": 1, "rework_ci": 1, "rework_review": 0, "rework_ledger": 1,
        "rework_conflict": 1, "rework_other": 0, "rework_unstated": 1}


def test_old_row_without_reason_columns_is_kept_blank_on_upsert(tmp_path):
    p = tmp_path / "s.csv"
    old_cols = sc.COLS[:13]
    p.write_text(",".join(old_cols) + "\n" + ",".join(["2026-W41"] + ["1"] * 12) + "\n", encoding="utf-8")
    today = sc.dt.date(2026, 10, 15)
    sc.upsert(sc.score([], today - sc.dt.timedelta(days=7), today), str(p))
    rows = list(csv.DictReader(p.open(encoding="utf-8", newline="")))
    assert [r["week"] for r in rows] == ["2026-W41", "2026-W42"]
    assert rows[0]["rework_ci"] == "" and rows[0]["rework_unstated"] == "", "옛 주를 다시 센 척하지 않는다"
