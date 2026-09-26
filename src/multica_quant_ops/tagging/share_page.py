"""공유 정본 페이지의 숫자 표식을 원장 값과 맞대는 핵심 — 도구와 아침 알림이 같이 쓴다.

`tools/check_share_numbers.py`(사람이 부르는 자리)와 `tagging.cli stats --digest`
(아침 알림이 부르는 자리)가 **같은 판정**을 내야 한다. 둘에 따로 적으면 반드시 어긋나고,
어긋난 쪽이 알림이면 사람은 틀린 것을 믿는다. 그래서 판정은 여기 한 곳에 둔다.
규칙의 설명은 도구 머리글에 있다 — 낡음은 NG가 아니고, 모르는 키와 표식 부족만 NG다.
"""

from __future__ import annotations

import re

최소_표식 = 40
# 분포 — 한 건도 없으면 키가 안 생기므로 0으로 본다
DISTRIBUTIONS = ("assets.scope.", "assets.locus.", "assets.kind.", "assets.sensitivity.",
                 "assets.affiliation.", "assets.authored_by.", "routines.domain.", "routines.invocation.",
                 "ledgers.constraints.")
MARK = re.compile(r'(<(span|tspan) data-measure="([^"]+)">)([^<]*)(</\2>)')


def lookup(flat: dict[str, object], key: str) -> object | None:
    if key in flat:
        return flat[key]
    if key.startswith(DISTRIBUTIONS):
        return 0
    return None


def fmt(value: object) -> str:
    if isinstance(value, float):
        return f"{value:.1f}"
    return str(value)


def check(page: str, flat: dict[str, object]) -> tuple[list[str], list[str], int]:
    """(구조 NG, 낡은 값, 표식 수)를 낸다."""
    ng: list[str] = []
    stale: list[str] = []
    marks = list(MARK.finditer(page))
    for m in marks:
        key, shown = m.group(3), m.group(4).strip()
        want = lookup(flat, key)
        if want is None:
            ng.append(f"[모르는 키] {key} — 원장에 그런 값이 없습니다")
        elif shown != fmt(want):
            stale.append(f"{key} — 페이지 {shown} · 원장 {fmt(want)}")
    if len(marks) < 최소_표식:
        ng.insert(0, f"표식이 {len(marks)}자리뿐입니다 (최소 {최소_표식}) — 뽑기가 망가졌거나 표식이 지워졌습니다")
    return ng, stale, len(marks)


def rewrite(page: str, flat: dict[str, object]) -> tuple[str, int]:
    changed = 0

    def put(m: re.Match[str]) -> str:
        nonlocal changed
        want = lookup(flat, m.group(3))
        if want is None or m.group(4).strip() == fmt(want):
            return m.group(0)
        changed += 1
        return f"{m.group(1)}{fmt(want)}{m.group(5)}"

    return MARK.sub(put, page), changed
