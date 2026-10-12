#!/usr/bin/env python3
"""GAS v7.0 전체 교체판을 만든다 — v6.0 위에 덧붙여 온 v6.1 ~ v6.8을 한 파일로(2026-10-12).

규칙은 v6.0(#129) 때와 같다.

- 구획 순서는 시트 편집기에 붙어 있는 순서 그대로다: v6.0 → v6.1 → … → v6.5 → v6.6b → v6.6 → v6.7 → v6.8.
  v6.7의 맨 바깥 `typeof` 안전장치가 v6.3 `VP_FIX` · v6.6 `VP_JOBS` 뒤에 오는 순서에 기대므로 순서를 바꾸지 않는다.
- 같은 이름의 맨 앞 칸 `function` 선언이 여러 구획에 있으면 **마지막 정의만** 남기고, 앞의 것은
  「v7.0: 옛 정의 뺌」 주석 한 줄로 바꾼다. 한 스크립트 안에서 함수 선언은 끌어올려지고 마지막 것이 이기므로
  (Apps Script V8도 같다) 동작은 바뀌지 않는다.
- 함수가 아닌 줄(설정값 · `METRIC_TIER_MAP_[...] =` · 안전장치 · 주석)은 한 글자도 바꾸지 않는다.

    python3 tools/build_gas_v70.py            # gas/Code_v7.0_전체교체용.gs.txt를 쓴다
    python3 tools/build_gas_v70.py --check    # 레포 파일이 지금 만든 것과 같은지만 본다(다르면 종료코드 1)
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GAS = REPO / "gas"
OUT = GAS / "Code_v7.0_전체교체용.gs.txt"
# 시트 편집기에 붙어 있는 순서(2026-10-12 대표 확인: v6.5 → v6.6b → v6.6 → v6.7 → v6.8)
ORDER: list[tuple[str, str]] = [
    ("6.0", "Code_v6.0_전체교체용.gs.txt"),
    ("6.1", "Code_v6.1_붙여넣기용.gs.txt"),
    ("6.2", "Code_v6.2_붙여넣기용.gs.txt"),
    ("6.3", "Code_v6.3_붙여넣기용.gs.txt"),
    ("6.4", "Code_v6.4_붙여넣기용.gs.txt"),
    ("6.5", "Code_v6.5_붙여넣기용.gs.txt"),
    ("6.6b", "Code_v6.6b_붙여넣기용.gs.txt"),
    ("6.6", "Code_v6.6_붙여넣기용.gs.txt"),
    ("6.7", "Code_v6.7_붙여넣기용.gs.txt"),
    ("6.8", "Code_v6.8_붙여넣기용.gs.txt"),
]
HEAD = re.compile(r"^function ([A-Za-z0-9_$]+)\(")
DROP = "// ── v7.0: 옛 정의 뺌 — {name}()는 아래 v{winner} 구획의 정의가 이긴다(전에도 이 정의는 쓰이지 않았다) ──"
DROP_RE = re.compile(r"^// ── v7\.0: 옛 정의 뺌 — ([A-Za-z0-9_$]+)\(\)는 아래 v([0-9.b]+) 구획의 정의가 이긴다")


def spans(text: str) -> list[tuple[str, int, int]]:
    """맨 앞 칸의 function 선언을 (이름, 시작 줄, 끝 줄+1)로. tests/test_gas_v6.py `_blocks`와 같은 규칙이다."""
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        m = HEAD.match(lines[i])
        if not m:
            i += 1
            continue
        if lines[i].count("{") and lines[i].count("{") == lines[i].count("}"):
            out.append((m.group(1), i, i + 1))
            i += 1
            continue
        j = i + 1
        while j < len(lines) and lines[j] != "}":
            j += 1
        out.append((m.group(1), i, j + 1))
        i = j + 1
    return out


def sources() -> list[tuple[str, str]]:
    return [(v, (GAS / f).read_text(encoding="utf-8")) for v, f in ORDER]


def last_owner(segs: list[tuple[str, str]]) -> dict[str, int]:
    """함수 이름 → 마지막으로 정의한 구획 번호."""
    owner: dict[str, int] = {}
    for k, (_, text) in enumerate(segs):
        for name, _a, _b in spans(text):
            owner[name] = k
    return owner


def dropped(segs: list[tuple[str, str]]) -> list[tuple[str, str, str]]:
    """(이름, 뺀 구획, 이기는 구획) — 구획 순서대로."""
    owner = last_owner(segs)
    out = []
    for k, (v, text) in enumerate(segs):
        for name, _a, _b in spans(text):
            if owner[name] != k:
                out.append((name, v, segs[owner[name]][0]))
    return out


def header(drops: list[tuple[str, str, str]]) -> str:
    by: dict[str, list[str]] = {}
    for name, v, _w in drops:
        by.setdefault(name, []).append("v" + v)
    listing = " · ".join(f"{n}({' · '.join(vs)})" for n, vs in by.items())
    seq = " → ".join("v" + v for v, _ in ORDER)
    rows = [
        "/* ══════════════════════════════════════════════════════════════════════════",
        "   v7.0 — **전체 교체판** (2026-10-12) · v6.0 위에 덧붙여 온 v6.1 ~ v6.8 아홉 판을 한 파일로 합쳤다",
        "   ★ 무엇이 들어 있나",
        f"     시트 편집기에 붙어 있던 순서 그대로 {seq} 를",
        "     이어 붙인 것과 **같은 동작**이다. 이 판에서 새로 바뀐 동작은 없다.",
        f"     뺀 것은 나중 판에 같은 이름으로 다시 정의돼 이미 죽어 있던 옛 정의 {len(drops)}개뿐이다(자리에 「v7.0: 옛 정의 뺌」 한 줄):",
        f"       {listing}",
        "     함수가 아닌 줄(설정값 · METRIC_TIER_MAP_ 줄 · v6.7의 typeof 안전장치)은 순서까지 그대로다 —",
        "     v6.7 안전장치가 v6.3 VP_FIX · v6.6 VP_JOBS 뒤에 오는 순서에 기대므로 구획 순서를 바꾸지 않았다.",
        "     아래 각 구획의 머리 주석(「v6.x — 파일 맨 끝에 붙이는 판 … 붙이는 자리」)은 그때의 기록이다 — 이제 따로 붙이지 않는다.",
        "   ★ 확인 — tools/build_gas_v70.py가 이 파일을 만들고, tests/test_gas_v70.py가 ① 함수 이름 · 본문을 마지막 판과 글자 대조",
        "     ② node vm으로 두 경우(순서대로 실은 것 · v7.0)의 전역 이름 · 값 대조 ③ 기존 node GAS 시험 전부를 두 경우로 돌려 출력 대조.",
        "   ★ 바꿔 넣는 법 — docs/GAS_v7.0_전체교체_안내_20261012.md. 줄이면: 트리거 목록 적어 두기 → 편집기 내용 전체를 기기에 백업 →",
        "     Code.gs 내용을 **전부 지우고** 이 파일 하나만 붙여 저장 → 트리거 목록이 그대로인지 확인 → runChecks ▶ · shannonReview ▶.",
        "     (스크립트 속성 GITHUB_PAT · VP_JOB:* 기록 · 트리거는 파일 내용과 따로 저장돼 그대로 남는다.) 앞으로의 패치는 이 파일 맨 끝에 붙인다.",
        "   ══════════════════════════════════════════════════════════════════════════ */",
    ]
    return "\n".join(rows) + "\n"


def build() -> str:
    segs = sources()
    owner = last_owner(segs)
    parts = []
    for k, (_v, text) in enumerate(segs):
        lines = text.split("\n")
        for name, a, b in reversed(spans(text)):
            if owner[name] != k:
                lines[a:b] = [DROP.format(name=name, winner=segs[owner[name]][0])]
        parts.append("\n".join(lines).rstrip("\n") + "\n")
    return header(dropped(segs)) + "\n" + "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="쓰지 않고 레포 파일과 같은지만 본다")
    args = ap.parse_args(argv)
    text = build()
    if args.check:
        same = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print("같다" if same else f"다르다 — python3 tools/build_gas_v70.py 로 다시 만든다: {OUT.relative_to(REPO)}")
        return 0 if same else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    drops = dropped(sources())
    print(f"썼다 {OUT.relative_to(REPO)} — {len(text.splitlines())}줄 · 뺀 옛 정의 {len(drops)}개")
    for name, v, w in drops:
        print(f"  {name}: v{v} 뺌 → v{w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
