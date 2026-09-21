#!/usr/bin/env python3
"""루틴이 부르는 스킬이 **실재하는지** 센다.

## 왜 필요한가

2026-09-21에 「영업활동 운영」 프로젝트 지침을 받아 손으로 대조해 보니, 지침이 선언한
세 갈래 중 **두 갈래의 스킬이 계정에 없었습니다** (`cmkr-quick-log`·`cmkr-followup-radar`).
지침은 있는데 그것을 실행할 것이 없는 상태였고, 아무도 세지 않아 드러나지 않았습니다.

「손으로 적은 목록은 낡는다」가 지침에도 그대로 적용됩니다. 그래서 손으로 한 그 대조를
도구로 옮깁니다.

## 무엇을 보고 무엇을 안 보나

- **이름과 실재만** 봅니다. 스킬 **내용은 열지 않습니다** — 영업 스킬에는 고객사 이름과
  실제 메일이 들어 있고, 그것을 이 세션의 문맥이나 레포로 끌어올 이유가 없습니다
- 스킬 폴더를 못 찾으면 **건너뜁니다.** CI 러너에는 계정 스킬이 없습니다 —
  없는 것을 실패로 만들면 그 검사는 곧 꺼집니다
"""

import argparse
import json
from pathlib import Path

ROUTINES = Path("ops/ledgers/routines.json")
PROPOSAL = Path("ops/ledgers/routines.백오피스제안.json")


def skill_roots(root: Path) -> list[tuple[str, Path]]:
    """스킬이 있을 수 있는 자리들. **어디서 찾았는지를 같이 낸다.**

    ★ 2026-09-21 — 갈라 두지 않으면 거짓 안심을 준다
      뼈대를 레포 `skills/`에 쓰자마자 「없는 스킬 0」이 됐는데, 정작 그것이 필요한
      Cowork 프로젝트에는 아직 없었다. 「뼈대가 있다」와 「쓸 수 있다」는 다른 말이다.
    """
    found: list[tuple[str, Path]] = []
    repo_skills = root / "skills"
    if repo_skills.is_dir():
        found.append(("레포 뼈대", repo_skills))
    synced = Path.home() / ".claude" / "skills" / "synced"
    if synced.is_dir():
        found.extend(("계정 설치본", child) for child in sorted(synced.iterdir()) if child.is_dir())
    return found


def installed(roots: list[tuple[str, Path]]) -> dict[str, str]:
    """스킬 이름 → 어디서 찾았나. `SKILL.md`가 있어야 스킬로 친다.

    계정 설치본이 레포 뼈대를 이긴다 — 실제로 도는 것은 설치본이기 때문이다.
    """
    where: dict[str, str] = {}
    for kind, base in roots:
        for child in base.iterdir():
            if not (child.is_dir() and (child / "SKILL.md").is_file()):
                continue
            if child.name not in where or kind == "계정 설치본":
                where[child.name] = kind
    return where


def wanted(root: Path) -> list[tuple[str, str]]:
    """(루틴 id, 스킬 이름) — 원장과 제안 양쪽에서 모은다."""
    out: list[tuple[str, str]] = []
    for rel in (ROUTINES, PROPOSAL):
        path = root / rel
        if not path.exists():
            continue
        for r in json.loads(path.read_text(encoding="utf-8"))["루틴"]:
            for name in r.get("스킬") or []:
                out.append((r["id"], str(name)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="루틴이 부르는 스킬이 실재하는지 셉니다.")
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--skills-dir", type=Path, default=None, help="스킬 폴더를 직접 지정합니다")
    ap.add_argument("--strict", action="store_true", help="없는 스킬이 있으면 종료코드 1")
    args = ap.parse_args()

    roots = (
        [("지정한 폴더", args.skills_dir)] if args.skills_dir else skill_roots(args.root)
    )
    roots = [(kind, p) for kind, p in roots if p and p.is_dir()]
    pairs = wanted(args.root)

    if not roots:
        print("스킬 폴더를 못 찾아 건너뜁니다 — CI 러너에는 계정 스킬이 없습니다.")
        print(f"(루틴이 부르는 스킬 {len({n for _, n in pairs})}종은 확인하지 못했습니다)")
        return 0

    have = installed(roots)
    print(f"스킬 폴더 {len(roots)}곳 · 실재하는 스킬 {len(have)}종")
    print(f"루틴이 부르는 스킬 {len({n for _, n in pairs})}종")

    missing = sorted({(rid, name) for rid, name in pairs if name not in have})
    ok = sorted({name for _, name in pairs if name in have})
    only_skeleton = [name for name in ok if have[name] == "레포 뼈대"]

    if ok:
        print(f"\n  있음 {len(ok)}")
        for name in ok:
            print(f"    · {name:26s} ({have[name]})")
    if only_skeleton:
        print(f"\n  ⚠ 뼈대만 있는 것 {len(only_skeleton)} — 아직 **쓸 수 없습니다**")
        for name in only_skeleton:
            print(f"    · {name}")
        print("     Cowork 프로젝트에 넣고 내용을 채워야 비로소 돕니다.")
    if missing:
        print(f"\n  ★ 없음 {len(missing)} — 지침은 부르는데 실행할 것이 없습니다")
        for rid, name in missing:
            print(f"    · {name:26s} ← {rid}")
    if not missing and not only_skeleton:
        print("\n  전부 설치돼 있습니다.")

    return 1 if (missing and args.strict) else 0


if __name__ == "__main__":
    raise SystemExit(main())
