"""GAS v7.1.3 — 「투자대기」 가격 축(목표주가(보수) · 현재가 · 내재가치여력% · 컨센서스목표주가 · 컨센서스여력% · 태그)을 한 묶음으로 (2026-10-14 대표 지시).
v7.1.1을 포함·대체하는 판 — cdGrid_ 재정의 + refreshCandidates_ 감싸기(대입, 선언 아님)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PATCH = REPO / "gas" / "Code_v7.1.3_붙여넣기용.gs.txt"
CHECK = REPO / "tests" / "gas_v713_layout.js"


def test_cdgrid_filters_us_and_groups_price_axis():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    r = subprocess.run([node, str(CHECK), str(PATCH)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_patch_wraps_refresh_by_assignment_not_declaration():
    text = PATCH.read_text(encoding="utf-8")
    assert text.count("\nfunction ") == 1, "선언으로 다시 정의하는 함수는 cdGrid_ 하나 — refreshCandidates_는 대입으로 감싼다(호이스팅 회피)"
    assert "var cdRefreshOrig_v71_ = refreshCandidates_;" in text
    assert "refreshCandidates_ = function () {" in text
    assert "function refreshCandidates_" not in text
    assert "typeof CANDIDATES_ONLY_SEC === 'undefined'" in text, "v7.1.1 없이 붙여도 돌아야 한다"
    assert "되돌리기" in text


def test_consensus_upside_formula_is_blank_safe_and_not_a_recommendation():
    text = PATCH.read_text(encoding="utf-8")
    assert 'RC[' in text and '-1)*100,1))' in text
    assert '="",' in text and ']=0)' in text, "컨센서스·현재가가 비거나 0이면 공란 — 지어내지 않는다"
    for banned in ("매수 추천", "매도", "사세요", "팔"):
        assert banned not in text.replace("매수 지시가 아니다", "")


def test_v71_full_file_untouched():
    full = (REPO / "gas" / "Code_v7.1_전체교체용.gs.txt").read_text(encoding="utf-8")
    assert "CD_FRONT_COLS" not in full and "컨센서스여력%" not in full, "전체교체판은 빌더 산출물 — v7.2에서 반영"
