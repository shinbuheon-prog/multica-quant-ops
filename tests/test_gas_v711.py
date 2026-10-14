"""GAS v7.1.1 — 「투자대기」 탭에 SEC 채점(구분 'US')만 (2026-10-14 대표 결정 B안). 패치는 파일 맨 끝에 붙여 cdGrid_를 다시 정의한다."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PATCH = REPO / "gas" / "Code_v7.1.1_붙여넣기용.gs.txt"
CHECK = REPO / "tests" / "gas_v711_only_sec.js"


def test_patch_redefines_cdgrid_and_keeps_only_us_rows():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    r = subprocess.run([node, str(CHECK), str(PATCH)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_patch_is_append_only_and_has_rollback_switch():
    text = PATCH.read_text(encoding="utf-8")
    assert "var CANDIDATES_ONLY_SEC = true;" in text
    assert "function cdGrid_(header, rows)" in text
    assert text.count("\nfunction ") == 1, "최상위 함수는 cdGrid_ 하나만 다시 정의한다 — 다른 함수를 건드리지 않는다"
    assert "되돌리기" in text


def test_v71_full_file_still_has_the_original_cdgrid_so_patch_appends_cleanly():
    full = (REPO / "gas" / "Code_v7.1_전체교체용.gs.txt").read_text(encoding="utf-8")
    assert full.count("function cdGrid_(header, rows)") == 1
    assert "CANDIDATES_ONLY_SEC" not in full, "전체교체판은 빌더 산출물 — v7.2 빌더에 패치를 넣을 때 바꾼다"
