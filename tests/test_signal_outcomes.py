"""피드백 루프 ② 신호 결과 대조 — tools/signal_outcomes.py (야간 N7 · 2026-10-19)."""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import signal_outcomes as so  # noqa: E402

EVENTS = REPO / "ops" / "signals" / "local_change_events.csv"
PRICES = REPO / "ops" / "prices" / "prices_long_history.csv"


def test_self_test_passes() -> None:
    assert so.self_test()


def test_parse_event_uses_same_vocabulary_as_notify_signals() -> None:
    """이벤트 문장은 notify_signals와 같은 정규식 어휘로만 읽는다 — 자유 문장을 그대로 싣지 않는다."""
    assert so.parse_event("50일선 하향돌파 · 200일선 하향돌파 (2026-10-01→2026-10-08)") == ["50일선 하향돌파", "200일선 하향돌파"]
    assert so.parse_event("급변 -18.5% (2026-10-01→2026-10-08)") == ["급변 하락"]
    assert so.parse_event("급변 +17.5%") == ["급변 상승"]
    assert so.parse_event("알 수 없는 문장") == [so.UNKNOWN]


def test_repo_events_all_parse_and_signal_count_matches_pieces() -> None:
    """레포의 변화 64건은 전부 정규식으로 읽힌다(미분류 0) · 신호 수 = 「 · 」 조각 수."""
    with open(EVENTS, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 64, "설계 문서 §1-2의 「변화 64건」 — 바뀌면 문서와 같이 맞춘다"
    kinds = [k for r in rows for k in so.parse_event(r["event"])]
    assert so.UNKNOWN not in kinds
    pieces = sum(len(re.sub(so._WINDOW, "", r["event"]).split("·")) for r in rows)
    assert len(kinds) == pieces == 79


def test_insufficient_history_is_unreached_not_invented() -> None:
    bars = [(f"2026-01-{i:02d}", 100.0 + i) for i in range(1, 31)]
    assert so.outcome(bars, "2026-01-05", 20) == (125 / 105 - 1) * 100
    assert so.outcome(bars, "2026-01-11", 20) is None, "봉이 19개뿐 → 미도달"
    assert so.outcome(bars, "2025-12-31", 20) is None, "이력 시작 전"
    rows = so.build([{"run_date": "2026-01-11", "ticker": "X", "event": "50일선 상향돌파"}], {"X": bars})
    r = {(x["신호"], x["지평"]): x for x in rows}[("50일선 상향돌파", 20)]
    assert (r["신호수"], r["측정"], r["미도달"], r["수익률중앙값"], r["양수비율"], r["상태"]) == (1, 0, 1, "", "", so.STATE_NOT)


def test_main_writes_csv_from_repo_inputs_without_trade_words(tmp_path: Path) -> None:
    out = tmp_path / "signal_outcomes.csv"
    assert so.main(["--out", str(out)]) == 0
    with open(out, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        assert rd.fieldnames == so.COLS
        rows = list(rd)
    assert len(rows) == len(so.KINDS) * len(so.HORIZONS)
    assert {r["상태"] for r in rows} <= {so.STATE_REF, so.STATE_NOT}
    for r in rows:
        assert int(r["측정"]) + int(r["미도달"]) == int(r["신호수"])
        if r["상태"] == so.STATE_NOT:
            assert r["수익률중앙값"] == "" and r["양수비율"] == "", "미도달은 빈칸 — 지어내지 않는다"
        else:
            assert 0.0 <= float(r["양수비율"]) <= 100.0
    # 신호 수 합(지평 하나) = 레포 이벤트의 조각 수
    assert sum(int(r["신호수"]) for r in rows if r["지평"] == "20") == 79
    text = out.read_text(encoding="utf-8")
    for w in ("매수", "매도", "추천", "목표가", "진입", "청산", "보유", "평단"):
        assert w not in text


def test_run_pipeline_workflow_runs_self_test_then_tool() -> None:
    wf = (REPO / ".github" / "workflows" / "run-pipeline.yml").read_text(encoding="utf-8")
    assert "python3 tools/signal_outcomes.py --self-test" in wf
    assert "python3 tools/signal_outcomes.py --events ops/signals/local_change_events.csv" in wf
    assert "--out ops/quant/signal_outcomes.csv" in wf
