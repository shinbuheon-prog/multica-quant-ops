"""run_summary 추세 파일 — tools/run_summary_history.py (2026-10-15, 피드백 루프 ③)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import run_summary_history as rh


def test_self_test_passes():
    assert rh.self_test()


def test_committed_history_matches_run_summary_values():
    """추세 파일의 마지막 줄 중 현재 run_summary.json과 같은 측정일 줄은 값이 같아야 한다(원천과 대조)."""
    summ = json.loads((REPO / "ops" / "quant" / "run_summary.json").read_text(encoding="utf-8"))
    with open(REPO / "ops" / "quant" / "run_summary_history.csv", encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        assert rd.fieldnames == rh.COLS
        rows = list(rd)
    assert rows
    assert [r["measured_on"] for r in rows] == sorted({r["measured_on"] for r in rows}), "날짜 오름차순 · 중복 없음"
    same = [r for r in rows if r["measured_on"] == summ["measured_on"]]
    if same:
        assert {c: same[0][c] for c in rh.NUM_COLS} == {c: str(summ[c]) for c in rh.NUM_COLS}


def test_main_writes_one_line_per_measured_on_and_overwrites_same_day(tmp_path, capsys):
    summ = tmp_path / "s.json"
    out = tmp_path / "h.csv"
    base = {"measured_on": "2026-10-13", "ok": 774, "ng": 5, "died": 12, "ran": 77}
    summ.write_text(json.dumps(base), encoding="utf-8")
    assert rh.main(["--summary", str(summ), "--out", str(out)]) == 0
    summ.write_text(json.dumps(dict(base, ng=3)), encoding="utf-8")
    assert rh.main(["--summary", str(summ), "--out", str(out)]) == 0
    summ.write_text(json.dumps(dict(base, measured_on="2026-10-20", ng=1)), encoding="utf-8")
    assert rh.main(["--summary", str(summ), "--out", str(out)]) == 0
    rows = list(csv.DictReader(out.open(encoding="utf-8", newline="")))
    assert [(r["measured_on"], r["ng"]) for r in rows] == [("2026-10-13", "3"), ("2026-10-20", "1")]


@pytest.mark.parametrize("content", [None, "{}", "not json", json.dumps({"measured_on": "x", "ok": 1, "ng": 1, "died": 1, "ran": 1})])
def test_unreadable_summary_writes_nothing_and_exits_1(tmp_path, content):
    summ = tmp_path / "s.json"
    if content is not None:
        summ.write_text(content, encoding="utf-8")
    out = tmp_path / "h.csv"
    assert rh.main(["--summary", str(summ), "--out", str(out)]) == 1
    assert not out.exists(), "못 읽었으면 지어내서 쓰지 않는다"


def test_workflow_runs_history_before_commit_and_in_the_floor_failure_path():
    wf = (REPO / ".github" / "workflows" / "run-pipeline.yml").read_text(encoding="utf-8")
    assert "python3 tools/run_summary_history.py --self-test" in wf
    assert wf.count("tools/run_summary_history.py --summary ops/quant/run_summary.json") == 2
    assert wf.index("run_summary 추세 파일 (run_summary_history)") < wf.index("- name: 레포에 커밋")
    assert "git add ops/quant/run_summary_history.csv" in wf, "미달 회차에도 추세 줄은 커밋한다"


def test_no_interpretation_words():
    src = (REPO / "tools" / "run_summary_history.py").read_text(encoding="utf-8")
    assert "해석하지 않는다" in src
