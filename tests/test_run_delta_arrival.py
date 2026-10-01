"""9u층(`s9u_run_delta.py`)이 축소 사유의 **「도착값」**을 읽는지 검사한다.

★ 왜 이 파일이 생겼나 (2026-10-01)
  `run_shrink_reasons.json`의 설명과 9u층 자신의 안내문은 「이유와 **도착값**을 적으라」고 한다.
  그런데 코드는 `r.get('to')`만 읽어서, 시킨 대로 적은 이유가 영영 설명으로 안 쳐졌다.

★ 지키는 것
  · 「도착값」이 실제 줄어든 값과 같으면 통과한다
  · 「도착값」이 틀리면 계속 NG다 — 백지수표가 대장에 눌러앉지 않는다
  · 예전 모양(`to`)도 호환으로 읽는다

층은 모듈 최상위에서 바로 도는 스크립트라, BASE만 임시 폴더로 바꾼 사본을 실제로 돌려 본다.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
LAYER = REPO / "fundamentals_pipeline" / "s9u_run_delta.py"
CHECK = "줄어든 지표마다 이유가 적혀 있다"


def _run(tmp: Path, reason: dict | None) -> str:
    """유니버스 3종목(지난 회차 4종목)인 작업 공간에서 9u층을 돌리고, 사유 검사 한 줄을 돌려준다."""
    base = tmp / "ws"
    out = base / "pipeline" / "out"
    out.mkdir(parents=True)
    (out / "universe.csv").write_text("ticker\nAAA\nBBB\nCCC\n", encoding="utf-8")
    (base / "run_baseline.json").write_text(
        json.dumps({"generated": "2026-09-30", "metrics": {"유니버스_종목": 4}}), encoding="utf-8"
    )
    reasons = {"_설명": "시험용"}
    if reason is not None:
        reasons["유니버스_종목"] = reason
    (base / "run_shrink_reasons.json").write_text(json.dumps(reasons, ensure_ascii=False), encoding="utf-8")
    src = LAYER.read_text(encoding="utf-8").replace("BASE = '/home/claude'", f"BASE = {str(base)!r}", 1)
    assert f"BASE = {str(base)!r}" in src, "층의 BASE 줄 모양이 바뀌었다 — 이 시험의 바꿔치기를 고친다"
    layer = tmp / "s9u_run_delta.py"
    layer.write_text(src, encoding="utf-8")
    res = subprocess.run([sys.executable, str(layer)], cwd=base, capture_output=True, text=True, encoding="utf-8")
    lines = [ln for ln in res.stdout.splitlines() if CHECK in ln]
    assert len(lines) == 1, res.stdout + res.stderr
    return lines[0]


@pytest.mark.parametrize(
    ("reason", "ok"),
    [
        ({"이유": "종목 하나 편출", "도착값": 3, "적은날": "2026-10-01"}, True),   # 대장이 시키는 모양
        ({"이유": "종목 하나 편출", "도착값": 2, "적은날": "2026-10-01"}, False),  # 도착값이 틀리면 계속 NG
        ({"이유": "예전 모양", "to": 3}, True),                                     # 호환
        (None, False),                                                               # 이유 없음
    ],
)
def test_축소_사유는_도착값으로_판정한다(tmp_path: Path, reason: dict | None, ok: bool) -> None:
    line = _run(tmp_path, reason)
    assert line.lstrip().startswith("OK " if ok else "NG "), line
