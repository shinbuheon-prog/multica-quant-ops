"""모든 워크플로의 upload-artifact 단계가 보관 기간(retention-days ≤ 14)을 적는지 (2026-10-12).

Actions 아티팩트 저장 할당량이 차서 run_summary 업로드가 실패했다(Run pipeline #17 · Verify #768).
기본 보관 90일로 올라가는 단계가 하나라도 생기면 할당량이 다시 찬다. YAML 파서 없이 줄로 읽는다.
"""
from __future__ import annotations

import re
from pathlib import Path

WF = Path(__file__).resolve().parents[1] / ".github/workflows"


def _upload_steps() -> list[tuple[str, int, list[str]]]:
    out = []
    for f in sorted(WF.glob("*.y*ml")):
        lines = f.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if re.search(r"uses:\s*actions/upload-artifact@", line):
                ind = len(line) - len(line.lstrip(" -"))
                body = []
                for nxt in lines[i + 1:]:
                    if nxt.strip() and len(nxt) - len(nxt.lstrip(" ")) < ind:
                        break
                    if nxt.lstrip().startswith("- "):
                        break
                    body.append(nxt)
                out.append((f.name, i + 1, body))
    return out


def test_upload_artifact_단계가_있다() -> None:
    assert {n for n, _, _ in _upload_steps()} >= {"run-pipeline.yml", "verify-pipeline.yml"}


def test_모든_upload_artifact가_14일_이하_보관을_적는다() -> None:
    bad = []
    for name, ln, body in _upload_steps():
        days = [int(m.group(1)) for b in body if (m := re.search(r"retention-days:\s*(\d+)", b))]
        if not days or days[0] > 14:
            bad.append(f"{name}:{ln} {days}")
    assert bad == []
