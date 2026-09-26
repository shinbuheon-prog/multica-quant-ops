#!/usr/bin/env python3
"""씨앗 표를 자산 원장에 적용한다 — 대체불가 91개에 의미를 붙이는 도구.

## 무엇을 하는가

`ops/ledgers/asset_meanings.seed.json`을 읽어 `ops/ledgers/assets.jsonl`의 자산에
사람 라벨(H) 또는 가이드 라벨(G)을 적용한다. 씨앗 표는 홑이름 키이고, 원장은 경로 키다 —
홑이름 하나가 경로 여럿에 걸리면 **아무 데도 적용하지 않고 그 사실을 보고한다.**
잘못된 파일에 의미를 붙이는 것이 안 붙이는 것보다 나쁘기 때문이다.
씨앗 행에 `경로`가 있으면 그것만 본다 — `MANIFEST.csv`의 `in_repo_as`에서 온 값이다.

## 무엇을 하지 않는가

**이미 사람이 적은 H를 덮지 않는다.** `--force` 없이는 건너뛰고 몇 건을 왜 건너뛰었는지
출력한다. 이 레포에서 되살릴 수 없는 값을 기계가 덮는 것은 가장 나쁜 실패다 —
`judgment_scores.csv`가 사라져 층 검사가 452에서 170으로 떨어진 일이 그 증거다.

## 세 블록

| 씨앗의 「블록」 | 원장에 | 뜻 |
|---|---|---|
| `H` | `human.meaning`·`not`·`owner`·`evidence` | 레포가 「무엇이 들었는가」를 말한다. 옮겨 적기다 |
| `G` | `guide.summary`·`not`·`by="추론"` | 닿는 층만 안다. 사람이 `promote`로 올린다 |
| `설명없음` | `guide.topics=["설명없음"]`·`by="조사"` | 조사했으나 레포 어디에도 없다 |

행이 `H`로 바뀌면 이 도구가 전에 남긴 가이드(`by`가 「추론」·「조사」)는 **비운다.**
안 비우면 한 자산이 「이건 이것이다」와 「레포 어디에도 설명이 없다」를 동시에 말하게 된다.

셋째가 중요하다. 그냥 비워 두면 무명 자산 수백 개 속에 묻혀 **다음 사람이 같은 조사를
다시 한다.** 「안 봤다」와 「보았는데 없더라」는 다르다.

## 적은 날 · 적은이 (2026-09-26)

행마다 `적은날`·`적은이`를 둔다. 전에는 파일 전체의 `_잰날` 하나를 모든 행에 찍어서,
09-21~26에 적은 의미 수백 건이 전부 09-18로 기록됐다. `적은날`이 없는 행만 `_잰날`로 떨어진다.

`적은이`는 **「세션」만 쓸 수 있다.** 이 표는 세션이 근거를 달아 옮겨 적는 통로다(`_규칙` ①).
「사람」은 사람이 확인했다는 뜻이라 `tag confirm`만 쓴다 — 여기서 「사람」을 적은 행은 적용하지
않고 「적은이 거부」로 보고한다. 기계가 사람 판단을 자칭하는 길을 막는 것이다(검사 ④).

## 경로 패턴 행 (2026-09-27)

`경로패턴` 칸이 있는 행은 홑이름 대신 **경로 모양**으로 자산을 고른다 — `ops/ir/*/*.txt.gz`처럼.
`/`로 나눈 칸 수가 같고 칸마다 `fnmatch`가 맞아야 한다(`*`는 `/`를 넘지 않는다).
이름이 매주 바뀌는 **수집 폴더에만** 쓴다. IR 원문은 화요일마다 종류별 최신으로 갈려
한 줄씩 적은 의미가 다음 주면 빈칸이 된다 — 한 줄씩 적으면 매주 같은 일을 다시 한다.
- 개별 행(`파일`·`경로`)이 먼저 돌고, 그 실행에서 개별 행이 적은 자산은 패턴이 건드리지 않는다
- 이미 사람이 적은 H를 덮지 않는 것은 같다(`--force` 없이는)
- 맞는 자산이 하나도 없으면 「패턴 안 맞음」으로 보고한다

## 쓰는 법

    python tools/seed_asset_meanings.py                # 점검만 (기본)
    python tools/seed_asset_meanings.py --write        # 반영
    python tools/seed_asset_meanings.py --write --force  # 기존 H도 덮는다
"""

import argparse
import json
import sys
from fnmatch import fnmatchcase
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from multica_quant_ops.tagging.models import Asset, GuideLabels, HumanLabels
from multica_quant_ops.tagging.registry import load_registry, save_registry

REGISTRY = Path("ops/ledgers/assets.jsonl")
SEED = Path("ops/ledgers/asset_meanings.seed.json")

NO_DESCRIPTION = "설명없음"
NO_DESCRIPTION_SUMMARY = "레포 어디에도 설명이 없다. 원문을 아는 사람이 적어야 한다"
# 씨앗 표가 쓸 수 있는 유일한 적은이 — 머리글 「적은 날 · 적은이」
SEED_AUTHOR = "세션"


def load_seed(path: Path) -> list[dict[str, str]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("항목")
    if not isinstance(items, list):
        raise SystemExit(f"{path}: 「항목」이 목록이 아닙니다")
    return [dict(item) for item in items]


# 이 도구가 붙이는 가이드의 「제안자」. 이 값일 때만 우리 것으로 보고 비운다.
OWN_GUIDE_AUTHORS = frozenset({"추론", "조사"})


def _is_own_guide(asset: Asset) -> bool:
    """이 도구가 전에 남긴 제안인가. 남이 붙인 가이드는 지우지 않는다."""
    return asset.guide.by in OWN_GUIDE_AUTHORS


def index_by_basename(assets: list[Asset]) -> dict[str, list[Asset]]:
    index: dict[str, list[Asset]] = defaultdict(list)
    for asset in assets:
        index[Path(asset.path).name].append(asset)
    return index


def path_matches(path: str, pattern: str) -> bool:
    """`/`로 나눈 칸마다 fnmatch — `*`가 폴더 경계를 넘지 않게 한다."""
    parts, wanted = path.split("/"), pattern.split("/")
    return len(parts) == len(wanted) and all(fnmatchcase(p, w) for p, w in zip(parts, wanted))


def _human_from(row: dict[str, str], asset: Asset, stamp: str, author: str) -> Asset:
    return replace(
        asset,
        human=HumanLabels(
            meaning=row.get("의미", ""),
            not_=row.get("아닌것", ""),
            owner=row.get("소유자", ""),
            sensitivity=asset.human.sensitivity or "비공개",
            terms=asset.human.terms,
            evidence=row.get("근거", ""),
            authored_on=stamp,
            authored_by=author,
        ),
        # 이 도구가 전에 남긴 제안은 비운다. 안 비우면 한 자산이 「이건 이것이다」와
        # 「레포 어디에도 설명이 없다」를 **동시에** 말하게 된다 — 실제로 그렇게 났다.
        # 남이 붙인 가이드는 건드리지 않는다.
        guide=GuideLabels() if _is_own_guide(asset) else asset.guide,
    )


def apply_seed(
    assets: list[Asset],
    seed: list[dict[str, str]],
    *,
    stamp: str,
    force: bool = False,
) -> tuple[list[Asset], dict[str, list[str]]]:
    """씨앗을 겹친다. 반환: (새 자산 목록, 무슨 일이 있었는지)."""
    index = index_by_basename(assets)
    changes: dict[str, Asset] = {}
    log: dict[str, list[str]] = defaultdict(list)

    patterns = [row for row in seed if (row.get("경로패턴") or "").strip()]
    for row in seed:
        if row in patterns:
            continue
        name = (row.get("파일") or "").strip()
        block = (row.get("블록") or "").strip()
        wanted = (row.get("경로") or "").strip()
        hits = index.get(name, [])

        if wanted:
            # 씨앗이 경로를 못 박았으면 그것만 본다 (MANIFEST의 in_repo_as에서 온 값이다).
            hits = [asset for asset in hits if asset.path == wanted]
            if not hits:
                log["경로 안 맞음"].append(f"{name} → {wanted}")
                continue

        if not hits:
            log["원장에 없음"].append(name)
            continue
        if len(hits) > 1:
            # 홑이름이 여러 경로에 걸린다 — 어디에 붙일지 모르면 아무 데도 안 붙인다.
            # 잘못된 파일에 의미를 붙이는 것이 안 붙이는 것보다 나쁘다.
            log["홑이름 모호"].append(f"{name} ({len(hits)}곳)")
            continue

        asset = hits[0]
        row_stamp = (row.get("적은날") or "").strip() or stamp
        if block == "H":
            if asset.human.meaning.strip() and not force:
                log["이미 사람이 적음"].append(name)
                continue
            author = (row.get("적은이") or "").strip() or SEED_AUTHOR
            if author != SEED_AUTHOR:
                # 「사람」은 `tag confirm`만 쓴다 — 위 머리글 「적은 날 · 적은이」.
                log["적은이 거부"].append(f"{name} ({author!r} — 씨앗은 {SEED_AUTHOR!r}만)")
                continue
            changes[asset.asset_id] = _human_from(row, asset, row_stamp, author)
            log["H로 적용"].append(name)
        elif block == "G":
            if asset.human.meaning.strip() and not force:
                log["이미 사람이 적음"].append(name)
                continue
            changes[asset.asset_id] = replace(
                asset,
                guide=GuideLabels(
                    topics=("추론",),
                    summary=row.get("의미", ""),
                    not_=row.get("아닌것", ""),
                    by="추론",
                    suggested_on=row_stamp,
                ),
            )
            log["G로 제안"].append(name)
        elif block == NO_DESCRIPTION:
            if asset.human.meaning.strip() and not force:
                log["이미 사람이 적음"].append(name)
                continue
            changes[asset.asset_id] = replace(
                asset,
                guide=GuideLabels(
                    topics=(NO_DESCRIPTION,),
                    summary=NO_DESCRIPTION_SUMMARY,
                    not_=row.get("근거", ""),
                    by="조사",
                    suggested_on=row_stamp,
                ),
            )
            log["설명없음 표시"].append(name)
        else:
            log["모르는 블록"].append(f"{name} ({block!r})")

    # 경로 패턴 — 개별 행이 이 실행에서 적은 자산은 건드리지 않는다(개별 행이 이긴다).
    for row in patterns:
        pattern = row["경로패턴"].strip()
        label = f"패턴 {pattern}"
        if (row.get("블록") or "").strip() != "H":
            log["모르는 블록"].append(f"{label} (패턴 행은 H만)")
            continue
        author = (row.get("적은이") or "").strip() or SEED_AUTHOR
        if author != SEED_AUTHOR:
            log["적은이 거부"].append(f"{label} ({author!r} — 씨앗은 {SEED_AUTHOR!r}만)")
            continue
        row_stamp = (row.get("적은날") or "").strip() or stamp
        hits = [a for a in assets if path_matches(a.path, pattern)]
        if not hits:
            log["패턴 안 맞음"].append(pattern)
            continue
        for asset in hits:
            if asset.asset_id in changes:
                continue
            if asset.human.meaning.strip() and not force:
                log["이미 사람이 적음"].append(asset.path)
                continue
            changes[asset.asset_id] = _human_from(row, asset, row_stamp, author)
            log["H로 적용"].append(asset.path)

    merged = [changes.get(asset.asset_id, asset) for asset in assets]
    return merged, dict(log)


def render(log: dict[str, list[str]]) -> str:
    order = ["H로 적용", "G로 제안", "설명없음 표시", "이미 사람이 적음",
             "홑이름 모호", "경로 안 맞음", "패턴 안 맞음", "원장에 없음", "적은이 거부",
             "모르는 블록"]
    lines = []
    for key in order:
        names = log.get(key)
        if not names:
            continue
        lines.append(f"  {key:<14}{len(names):>4}")
        if key in ("홑이름 모호", "경로 안 맞음", "패턴 안 맞음", "원장에 없음", "적은이 거부",
                   "모르는 블록"):
            for name in names:
                lines.append(f"      · {name}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--seed", type=Path, default=SEED)
    parser.add_argument("--write", action="store_true", help="원장에 실제로 씁니다")
    parser.add_argument("--force", action="store_true", help="이미 적힌 사람 라벨도 덮습니다")
    parser.add_argument("--on", default="", help="적은 날짜를 고정합니다 (시험용)")
    args = parser.parse_args(argv)

    registry_path = args.root / args.registry
    assets = load_registry(registry_path)
    seed = load_seed(args.root / args.seed)
    stamp = args.on or json.loads((args.root / args.seed).read_text(encoding="utf-8")).get(
        "_잰날", ""
    )

    merged, log = apply_seed(assets, seed, stamp=stamp, force=args.force)
    print(f"씨앗 {len(seed)}행 · 자산 {len(assets)}개")
    print(render(log))

    if not args.write:
        print("\n쓰지 않았습니다. 반영하려면 --write")
        return 0

    save_registry(registry_path, merged)
    filled = sum(1 for a in merged if a.human.meaning.strip())
    print(f"\n{registry_path}에 썼습니다 — 의미 적힌 자산 {filled}개. ※ 커밋은 사람이 합니다")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
