#!/usr/bin/env python3
"""GAS v7.1 전체 교체판을 만든다 — v7.0 전체 교체판 + v7.1 패치(킬상태 머리 정확 일치)를 한 파일로(2026-10-12).

규칙은 tools/build_gas_v70.py와 같다(그 모듈의 spans · DROP을 그대로 쓴다).

- 구획 순서: v7.0 → v7.1. 시트 편집기에 v7.0을 붙이고 그 아래 v7.1 패치를 붙인 것과 같은 순서다.
- 같은 이름의 맨 앞 칸 `function` 선언이 두 구획에 있으면 **v7.1 것만** 남기고, v7.0 쪽은 「v7.0: 옛 정의 뺌」 한 줄로 바꾼다.
- 함수가 아닌 줄은 한 글자도 바꾸지 않는다. 머리 주석은 v7.0 머리 위에 v7.1 머리를 한 장 더 얹는다.

    python3 tools/build_gas_v71.py            # gas/Code_v7.1_전체교체용.gs.txt를 쓴다
    python3 tools/build_gas_v71.py --check    # 레포 파일이 지금 만든 것과 같은지만 본다(다르면 종료코드 1)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_gas_v70 as b70

REPO = b70.REPO
GAS = b70.GAS
OUT = GAS / "Code_v7.1_전체교체용.gs.txt"
ORDER: list[tuple[str, str]] = [
    ("7.0", "Code_v7.0_전체교체용.gs.txt"),
    ("7.1", "Code_v7.1_붙여넣기용.gs.txt"),
]


def sources() -> list[tuple[str, str]]:
    return [(v, (GAS / f).read_text(encoding="utf-8")) for v, f in ORDER]


def header(drops: list[tuple[str, str, str]]) -> str:
    names = " · ".join(n for n, _v, _w in drops)
    rows = [
        "/* ══════════════════════════════════════════════════════════════════════════",
        "   v7.1 — **전체 교체판** (2026-10-12) · v7.0 전체 교체판 + v7.1 패치(킬상태 「발동」 머리 정확 일치)",
        "   ★ 무엇이 들어 있나",
        "     v7.0 아래에 gas/Code_v7.1_붙여넣기용.gs.txt를 붙인 것과 **같은 동작**이다.",
        f"     v7.0 쪽에서 뺀 것은 v7.1이 다시 정의한 {len(drops)}개뿐이다(자리에 「v7.0: 옛 정의 뺌」 한 줄): {names}",
        "     바뀐 동작은 하나 — 킬은 킬상태 칸 머리(첫 「 —」 앞)가 정확히 「발동」일 때만 센다(아래 v7.1 구획 머리 주석).",
        "   ★ 확인 — tools/build_gas_v71.py가 이 파일을 만들고, tests/test_gas_v71.py가 ① 바뀐 함수가 판정 한 줄만 다른지",
        "     ② node로 v7.0(재현: 미발동 · 근접 · 「발동 아님」을 킬로 셈) · v7.1(정확) 두 경우를 돌려 본다.",
        "   ★ 바꿔 넣는 법 — v7.0과 같다(docs/GAS_v7.0_전체교체_안내_20261012.md). v7.0을 이미 붙였으면 패치만 맨 끝에 붙여도 된다.",
        "   ══════════════════════════════════════════════════════════════════════════ */",
    ]
    return "\n".join(rows) + "\n"


def build() -> str:
    segs = sources()
    owner = b70.last_owner(segs)
    parts = []
    for k, (_v, text) in enumerate(segs):
        lines = text.split("\n")
        for name, a, b in reversed(b70.spans(text)):
            if owner[name] != k:
                lines[a:b] = [b70.DROP.format(name=name, winner=segs[owner[name]][0])]
        parts.append("\n".join(lines).rstrip("\n") + "\n")
    return header(b70.dropped(segs)) + "\n" + "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--check", action="store_true", help="쓰지 않고 레포 파일과 같은지만 본다")
    args = ap.parse_args(argv)
    text = build()
    if args.check:
        same = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print("같다" if same else f"다르다 — python3 tools/build_gas_v71.py 로 다시 만든다: {OUT.relative_to(REPO)}")
        return 0 if same else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    drops = b70.dropped(sources())
    print(f"썼다 {OUT.relative_to(REPO)} — {len(text.splitlines())}줄 · 뺀 옛 정의 {len(drops)}개")
    for name, v, w in drops:
        print(f"  {name}: v{v} 뺌 → v{w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
