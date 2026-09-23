#!/usr/bin/env python3
"""공유 정본 페이지의 숫자가 원장과 같은지 맞댄다 — `--write`면 원장 값으로 고쳐 쓴다.

## 왜 필요한가 (2026-09-23 신설)

페이지 숫자는 사람이 손으로 옮겨 적었다. 원장이 바뀔 때마다 한두 자리가 낡았고,
2026-09-23 하루에만 자산 503→508, 주당 2.1→2.9시간, 포인터 24→12를 손으로 고치면서
표의 「GitHub 레포 446」은 사흘째 그대로였다. 프롬프트 사본은 `check_share_prompts.py`가
보는데, **숫자는 아무 검사도 보지 않았다.**

## 무엇을 맞대나

    페이지   share/개인데이터태깅_정본.html 의 data-measure="키" 요소 안 숫자
    원장     tagging.stats.compute()를 flatten()한 값 — 「assets.total」 같은 키

- 키가 원장에 없으면 NG다. 다만 분포(`assets.scope.biz` 같은 것)는 **없으면 0**으로 본다 —
  한 건도 없는 갈래는 분포에 키가 안 생기기 때문이다
- 표식이 `최소_표식`보다 적으면 NG다 — 0건을 세고 통과하는 것이 가장 나쁜 실패 모양이다

## 낡음은 NG가 아니다 — 발행 직전에만 막는다

자산이 느는 것은 정상적인 진전이다. 파일을 하나 더할 때마다 이 검사가 CI를 빨갛게 만들면
**성공하면 깨지는 시험**이 된다(이 레포가 금지하는 모양 — `check_constraints_ledger.py`가
같은 이유로 「좋아진 쪽은 일감」으로 가른다). 그래서:

| 무엇 | 기본 | `--strict` |
|---|---|---|
| 모르는 키 · 표식이 `최소_표식`보다 적음 | **NG** (구조가 깨졌다) | NG |
| 값이 원장과 다름 | **낡음** — 알리기만 한다 | **NG** |

`--strict`는 **발행 직전**에 쓴다. 낡은 숫자를 동료에게 내보내는 것만 막으면 된다.

## 표식이 안 달린 숫자

`시험 N 통과`는 pytest를 돌려야 나오는 값이라 원장에 없다. 사람이 고친다.
「7군데」는 원장이 아니라 어휘(자리 갈래)의 크기라 여기서 안 본다.

## 쓰는 법

    python3 tools/check_share_numbers.py            # 맞대기만
    python3 tools/check_share_numbers.py --write    # 원장 값으로 페이지를 고쳐 쓴다
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from multica_quant_ops.tagging import stats  # noqa: E402
from multica_quant_ops.tagging.registry import load_registry  # noqa: E402

PAGE = REPO / "share" / "개인데이터태깅_정본.html"
REGISTRY = REPO / "ops" / "ledgers" / "assets.jsonl"
최소_표식 = 40
# 분포 — 한 건도 없으면 키가 안 생기므로 0으로 본다
DISTRIBUTIONS = ("assets.scope.", "assets.locus.", "assets.kind.", "assets.sensitivity.", "assets.affiliation.",
                 "routines.domain.", "routines.invocation.", "ledgers.constraints.")
MARK = re.compile(r'(<(span|tspan) data-measure="([^"]+)">)([^<]*)(</\2>)')


def expected() -> dict[str, object]:
    return stats.flatten(stats.compute(REPO, load_registry(REGISTRY)))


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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="공유 정본 페이지의 숫자를 원장과 맞댄다")
    ap.add_argument("--page", type=Path, default=PAGE)
    ap.add_argument("--write", action="store_true", help="원장 값으로 페이지를 고쳐 쓴다")
    ap.add_argument("--strict", action="store_true", help="낡은 값도 NG로 본다 — 발행 직전에 쓴다")
    args = ap.parse_args(argv)

    flat = expected()
    page = args.page.read_text(encoding="utf-8")

    if args.write:
        page, changed = rewrite(page, flat)
        args.page.write_text(page, encoding="utf-8")
        print(f"고쳐 썼습니다 — {changed}자리")

    ng, stale, count = check(page, flat)
    print(f"페이지 숫자 표식 {count}자리 · 낡은 값 {len(stale)}자리")
    if args.strict:
        ng += [f"[낡음] {line}" for line in stale]
    for line in ng:
        print(f"  NG {line}")
    if stale and not args.strict:
        for line in stale[:8]:
            print(f"  낡음 {line}")
        print(f"    ※ 낡음 {len(stale)}자리는 NG가 아닙니다 — 발행 전에 `--write` 후 `--strict`로 확인하십시오")
    print("OK" if not ng else f"NG {len(ng)}건")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
