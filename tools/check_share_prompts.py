#!/usr/bin/env python3
"""공유 정본 페이지에 실린 프롬프트가 레포의 원본과 갈라지지 않았는지 센다.

## 왜 필요한가 (2026-09-23 신설)

`share/팀공유_도메인날리지/튜닝프롬프트/`의 프롬프트 넷은 **동료가 볼 수 없다** —
이 레포에는 개인 투자 자료가 섞여 있어 통째로 공유할 수 없고, 그래서 공유용 정본
페이지를 따로 둔다. 값은 있는데 닿지 않으니 페이지로 끌어올렸고, **그 순간 사본이 둘이 됐다.**

이 레포가 반복해 온 실패 모양이 바로 그것이다 — 선언과 실물이 갈라지고, 갈라진 줄
아무도 모른다. `share/.../02_검사를_붙인다.md`가 남에게 시키는 말이 그대로 여기 적용된다:
「문서가 손으로 적어 둔 목록은 실물과 맞대라. 갈라지면 실패다.」

## 무엇을 대조하나

    원본   share/팀공유_도메인날리지/튜닝프롬프트/0*.md 의 `## 프롬프트` 인용문 블록
    사본   share/개인데이터태깅_정본.html 의 <pre class="cmd ask" data-원본="…"> 블록

`data-원본`이 없는 <pre class="cmd ask">는 **페이지가 원본인 것**이다(0·1단계).
그쪽은 대조할 짝이 없으므로 세어서 보여 주기만 한다.

## 왜 먼저 세나

스캐너가 아무것도 못 찾고 성공하면 모든 검사가 통과하고 NG는 0이 된다 — 가장 나쁜
실패 모양이다. 그래서 「최소 몇 개는 나와야 한다」를 먼저 건다.
"""

from __future__ import annotations

import html
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
PROMPTS = REPO / "share" / "팀공유_도메인날리지" / "튜닝프롬프트"
PAGE = REPO / "share" / "개인데이터태깅_정본.html"

# 바닥 — 이보다 적으면 뽑기가 망가진 것이다
최소_원본 = 4
최소_페이지 = 6


def 원본을_읽는다() -> dict[str, str]:
    """md의 `## 프롬프트` 인용문에서 `> `를 떼어 본문만 낸다."""
    out: dict[str, str] = {}
    for path in sorted(PROMPTS.glob("0*.md")):
        s = path.read_text(encoding="utf-8")
        m = re.search(r"^## 프롬프트[^\n]*\n([\s\S]*?)(?=\n---|\n## )", s, re.M)
        if not m:
            raise SystemExit(f"{path.name}: `## 프롬프트` 블록이 없습니다")
        줄 = []
        for ln in m.group(1).strip().splitlines():
            if ln.startswith("> "):
                줄.append(ln[2:].rstrip())
            elif ln.strip() in ("", ">"):
                줄.append("")
            else:
                raise SystemExit(f"{path.name}: 인용문이 아닌 줄이 섞였습니다 — {ln[:60]!r}")
        out[path.name] = "\n".join(줄).strip()
    return out


def 페이지를_읽는다() -> tuple[dict[str, str], int]:
    """<pre class="cmd ask"> 블록을 낸다. 짝이 있는 것과 페이지가 원본인 것을 가른다."""
    s = PAGE.read_text(encoding="utf-8")
    묶음: dict[str, str] = {}
    제것 = 0
    for m in re.finditer(r'<pre class="cmd ask"([^>]*)>([\s\S]*?)</pre>', s):
        속성, 본문 = m.group(1), html.unescape(m.group(2)).strip()
        원본 = re.search(r'data-원본="([^"]+)"', 속성)
        if 원본:
            키 = 원본.group(1)
            if 키 in 묶음:
                raise SystemExit(f"페이지에 {키} 블록이 두 번 있습니다")
            묶음[키] = 본문
        else:
            제것 += 1
    return 묶음, 제것


def 고른다(t: str) -> str:
    """줄 끝 공백과 빈 줄 연속만 고른다 — 글자는 하나도 안 바꾼다."""
    줄 = [ln.rstrip() for ln in t.strip().splitlines()]
    나온다: list[str] = []
    for ln in 줄:
        if ln == "" and 나온다 and 나온다[-1] == "":
            continue
        나온다.append(ln)
    return "\n".join(나온다)


def main() -> int:
    원본 = 원본을_읽는다()
    사본, 제것 = 페이지를_읽는다()
    ng: list[str] = []

    if len(원본) < 최소_원본:
        ng.append(f"원본 프롬프트가 {len(원본)}개뿐입니다 (최소 {최소_원본}) — 뽑기가 망가졌습니다")
    if len(사본) + 제것 < 최소_페이지:
        ng.append(f"페이지 프롬프트가 {len(사본) + 제것}개뿐입니다 (최소 {최소_페이지})")

    빠짐 = sorted(set(원본) - set(사본))
    헛것 = sorted(set(사본) - set(원본))
    for k in 빠짐:
        ng.append(f"[빠짐] {k} 가 페이지에 없습니다 — 끌어올리거나 이 검사의 최소치를 내리십시오")
    for k in 헛것:
        ng.append(f"[헛것] 페이지가 {k} 를 가리키는데 그런 원본이 없습니다")

    for k in sorted(set(원본) & set(사본)):
        a, b = 고른다(원본[k]), 고른다(사본[k])
        if a == b:
            continue
        ㄱ = a.splitlines()
        ㄴ = b.splitlines()
        for i in range(max(len(ㄱ), len(ㄴ))):
            x = ㄱ[i] if i < len(ㄱ) else "(없음)"
            y = ㄴ[i] if i < len(ㄴ) else "(없음)"
            if x != y:
                ng.append(f"[갈라짐] {k} {i + 1}번째 줄\n          원본: {x[:70]}\n          페이지: {y[:70]}")
                break

    print(f"공유 프롬프트 — 원본 {len(원본)} · 페이지가 옮긴 것 {len(사본)} · 페이지가 원본인 것 {제것}")
    for k in sorted(사본):
        print(f"  [같음] {k}" if k in 원본 and 고른다(원본[k]) == 고른다(사본[k]) else f"  [다름] {k}")
    for m in ng:
        print(f"  NG {m}")
    print("OK" if not ng else f"NG {len(ng)}건")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
