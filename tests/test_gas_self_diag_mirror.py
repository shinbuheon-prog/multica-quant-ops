"""GAS v5.22 자기진단 Drive 복사 — 순수 함수를 node로 검사한다(2026-10-09)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GS = REPO / "gas" / "Code_v5.22_붙여넣기용.gs.txt"


def test_v522_pure_functions(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    names = tmp_path / "names.txt"
    names.write_text("\n".join(p.name for p in (REPO / "ops" / "analysis").iterdir()), encoding="utf-8")
    r = subprocess.run([node, str(REPO / "tests" / "gas_self_diag_mirror_check.js"), str(GS), str(names)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_v522_runall_keeps_every_v521_step() -> None:
    """runAll 재정의가 v5.21의 단계를 하나도 빼지 않고 mirror 한 줄만 더한다."""
    def steps(path: Path) -> list[str]:
        t = path.read_text(encoding="utf-8")
        body = t[t.rindex("function runAll()"):]
        return [ln.strip() for ln in body.splitlines()[1:] if ln.strip() and ln.strip() != "}"]
    old = steps(REPO / "gas" / "Code_v5.21_붙여넣기용.gs.txt")
    new = steps(GS)
    assert [s for s in new if "mirrorSelfDiagnosis_" not in s] == old
    assert sum("mirrorSelfDiagnosis_" in s for s in new) == 1
