"""GAS v7.1.2 — 지역 장기 목표 60/20/10/10 (대표 결정 #177). 패치는 파일 맨 끝에서 CFG.REGION_TARGETS 한 칸만 덮는다.
키는 「전략」 시트 지역 태그와 글자가 같아야 한다(2026-10-14 태깅값: 미국 · 일본 · 한국 · 중국)."""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PATCH = REPO / "gas" / "Code_v7.1.2_붙여넣기용.gs.txt"
SHEET_REGION_TAGS = {"미국", "일본", "한국", "중국"}   # 대표가 「전략」 지역 열에 쓴 값(2026-10-14 화면)


def _targets(text: str) -> dict[str, int]:
    m = re.search(r"CFG\.REGION_TARGETS\s*=\s*\{([^}]*)\};", text)
    assert m, "CFG.REGION_TARGETS = {...}; 한 줄이 있어야 한다"
    return {k: int(v) for k, v in re.findall(r"'([^']+)'\s*:\s*(\d+)", m.group(1))}


def test_patch_sets_60_20_10_10_with_keys_equal_to_sheet_tags():
    text = PATCH.read_text(encoding="utf-8")
    t = _targets(text)
    assert t == {"미국": 60, "일본": 20, "한국": 10, "중국": 10}
    assert set(t) == SHEET_REGION_TAGS, "키가 시트 태그와 한 글자라도 다르면 「(목표 미설정)」이 된다"
    assert sum(t.values()) == 100


def test_patch_is_append_only_one_statement():
    text = PATCH.read_text(encoding="utf-8")
    assert "\nfunction " not in text, "함수를 다시 정의하지 않는다 — CFG 한 칸만"
    assert text.count("CFG.REGION_TARGETS") == 2, "주석 1회 + 대입 1회"
    assert "되돌리기" in text


def test_v71_full_file_still_has_old_value_so_patch_overrides_it():
    full = (REPO / "gas" / "Code_v7.1_전체교체용.gs.txt").read_text(encoding="utf-8")
    assert "REGION_TARGETS: { '미국': 60, '일본': 30, '한국': 10 }," in full, "전체교체판은 빌더 산출물 — v7.2에서 바꾼다"
