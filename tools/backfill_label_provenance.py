#!/usr/bin/env python3
"""사람 라벨(H)의 「적은 날」·「적은이」를 git 이력에서 되채운다 (2026-09-26, 한 번 쓰는 이관 도구).

## 왜 필요한가

H 블록에 누가·언제 적었는지가 부정확했다.

- **적은 날** — 씨앗 도구가 행마다 날짜를 두지 않고 파일의 `_잰날`(2026-09-18) 하나를 찍어서,
  09-21~26에 적은 의미 수백 건이 전부 09-18로 기록됐다
- **적은이** — 칸 자체가 없었다. 그래서 「사람 판단」과 「세션이 근거를 달아 옮겨 적은 것」이
  한 칸에 섞였다(원칙 ①)

## 무엇을 사실로 삼나 — 지어내지 않는다

`ops/ledgers/assets.jsonl`을 바꾼 커밋을 오래된 것부터 훑어, 자산마다 **지금의 의미 문장이
처음 나타난 커밋**을 찾는다.

- 적은 날 = 그 커밋의 작성 시각을 서울 날짜로 (9ae 루틴 캘린더와 같은 시간대)
- 적은이 = 그 커밋이 세션의 것이면(작성자 `noreply@anthropic.com` 또는 메시지에
  `Claude-Session:`·`Co-Authored-By: Claude`) 「세션」, 아니면 「사람」

이미 적은이가 있는 자산은 건드리지 않는다(`tag confirm`으로 사람이 확인한 것을 덮지 않는다).
이력에서 못 찾은 자산은 비워 두고 보고한다 — 검사 ④가 계속 잡는다.

씨앗 표(`asset_meanings.seed.json`)의 같은 행에도 `적은날`·`적은이`를 적어, 씨앗을 다시 적용해도
날짜가 09-18로 되돌아가지 않게 한다.

## 쓰는 법

    python3 tools/backfill_label_provenance.py            # 점검만
    python3 tools/backfill_label_provenance.py --write    # 원장과 씨앗에 쓴다
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from multica_quant_ops.tagging.registry import load_registry, save_registry  # noqa: E402

REGISTRY = "ops/ledgers/assets.jsonl"
SEED = Path("ops/ledgers/asset_meanings.seed.json")
LOCAL_TZ = ZoneInfo("Asia/Seoul")
SESSION_MARKS = ("Claude-Session:", "Co-Authored-By: Claude")
SESSION_EMAIL = "noreply@anthropic.com"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace"
    ).stdout


def is_session_commit(email: str, message: str) -> bool:
    return email.strip() == SESSION_EMAIL or any(mark in message for mark in SESSION_MARKS)


def local_date(iso: str) -> str:
    return dt.datetime.fromisoformat(iso).astimezone(LOCAL_TZ).date().isoformat()


def first_seen(root: Path) -> dict[str, tuple[str, str, str]]:
    """자산 id → (의미, 서울 날짜, 적은이). 그 의미 문장이 처음 나타난 커밋 기준."""
    commits = _git(root, "log", "--reverse", "--format=%H", "--", REGISTRY).split()
    seen: dict[str, tuple[str, str, str]] = {}
    for sha in commits:
        email = _git(root, "log", "-1", "--format=%ae", sha).strip()
        message = _git(root, "log", "-1", "--format=%B", sha)
        when = local_date(_git(root, "log", "-1", "--format=%aI", sha).strip())
        author = "세션" if is_session_commit(email, message) else "사람"
        try:
            text = _git(root, "show", f"{sha}:{REGISTRY}")
        except subprocess.CalledProcessError:
            continue
        for line in text.splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            meaning = ((row.get("human") or {}).get("meaning") or "").strip()
            if not meaning:
                continue
            asset_id = row["asset_id"]
            if seen.get(asset_id, ("",))[0] != meaning:
                seen[asset_id] = (meaning, when, author)
    return seen


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)

    root = args.root
    assets = load_registry(root / REGISTRY)
    seen = first_seen(root)

    changed, missing, kept = [], [], 0
    out = []
    for asset in assets:
        meaning = asset.human.meaning.strip()
        if not meaning or asset.human.authored_by.strip():
            kept += bool(meaning)
            out.append(asset)
            continue
        hit = seen.get(asset.asset_id)
        if not hit or hit[0] != meaning:
            missing.append(asset.asset_id)
            out.append(asset)
            continue
        _, when, author = hit
        out.append(replace(asset, human=replace(asset.human, authored_on=when, authored_by=author)))
        changed.append((asset.asset_id, when, author))

    tally = Counter(author for _, _, author in changed)
    dates = Counter(when for _, when, _ in changed)
    print(f"되채움 {len(changed)}건 — 적은이 {dict(tally)} · 이미 적힘 {kept} · 이력에서 못 찾음 {len(missing)}")
    print("  적은 날 분포: " + " · ".join(f"{d} {n}" for d, n in sorted(dates.items())))
    for asset_id in missing[:10]:
        print(f"  못 찾음 {asset_id}")

    if not args.write:
        print("쓰지 않았습니다. 반영하려면 --write")
        return 0

    save_registry(root / REGISTRY, out)
    # 씨앗은 원장 전체를 기준으로 맞춘다 — 이번에 채운 것만이 아니라, 이미 적은이가 있는 것까지.
    # 옛 행은 `경로` 없이 홑이름(`파일`)만 가진다. 홑이름이 원장에서 한 곳일 때만 잇는다
    # (씨앗 도구가 홑이름이 모호하면 아무 데도 안 붙이는 것과 같은 규칙).
    by_path: dict[str, tuple[str, str]] = {}
    by_name: dict[str, list[tuple[str, str]]] = {}
    for asset in out:
        if asset.human.meaning.strip() and asset.human.authored_by.strip():
            path = asset.asset_id.split(":", 1)[1]
            value = (asset.human.authored_on, asset.human.authored_by)
            by_path[path] = value
            by_name.setdefault(path.rsplit("/", 1)[-1], []).append(value)
    seed_path = root / SEED
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    touched = 0
    for row in seed["항목"]:
        if row.get("블록") != "H" or row.get("적은날"):
            continue
        path = (row.get("경로") or "").strip()
        names = by_name.get((row.get("파일") or "").strip(), [])
        hit = by_path.get(path) if path else (names[0] if len(names) == 1 else None)
        if hit:
            row["적은날"], row["적은이"] = hit
            touched += 1
    seed_path.write_text(json.dumps(seed, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"원장에 썼습니다 · 씨앗 {touched}행에 적은날·적은이를 적었습니다. ※ 커밋은 사람이 합니다")
    return 0


if __name__ == "__main__":
    sys.exit(main())
