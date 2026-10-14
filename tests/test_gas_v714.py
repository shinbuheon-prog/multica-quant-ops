"""GAS v7.1.4 — 「투자대기」 목표주가(보수) · 내재가치여력% 열을 기본 접기 (2026-10-14 대표 지시). refreshCandidates_를 대입으로 한 번 더 감싼다."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PATCH = REPO / "gas" / "Code_v7.1.4_붙여넣기용.gs.txt"
CHECK = REPO / "tests" / "gas_v714_fold.js"


def test_fold_behaviour_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    r = subprocess.run([node, str(CHECK), str(PATCH)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_patch_is_append_only_wrap_with_rollback_switch():
    text = PATCH.read_text(encoding="utf-8")
    assert "\nfunction " not in text, "함수 선언 없음 — refreshCandidates_는 대입으로 감싼다"
    assert "var cdRefreshOrig_v713_ = refreshCandidates_;" in text
    assert "refreshCandidates_ = function () {" in text
    assert "var CANDIDATES_FOLD_VALUATION = true;" in text
    assert "되돌리기" in text and "값을 지우지 않는다" in text.replace("값은 지우지 않는다", "값을 지우지 않는다")


def test_does_not_touch_values_or_other_files():
    text = PATCH.read_text(encoding="utf-8")
    for api in (".clear(", ".setValues(", ".deleteColumn", ".deleteColumns"):
        assert api not in text, f"{api} — 값을 건드리지 않는다(접기만)"
    assert "hideColumns" not in text, "숨김이 아니라 열 그룹 접기([+]로 펼침)"
