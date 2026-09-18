"""레지스트리 — `ops/ledgers/assets.jsonl`의 입출력과 병합.

## 왜 JSONL인가

자산 하나가 한 줄이라 `git diff`가 「무엇이 바뀌었나」를 그대로 보여 준다. 단일 JSON 배열은
한 줄만 바뀌어도 들여쓰기 diff가 번지고, CSV는 세 블록의 중첩을 못 담는다.

## 병합이 지키는 것 세 가지

1. `rule`은 **통째로 대체한다.** 부분 병합을 하면 낡은 필드가 남는다.
2. `human`은 **스캔이 절대 수정하지 않는다.** 되살릴 수 없는 값이기 때문이다.
3. 자산이 사라져도 **행을 지우지 않는다.** `rule.tracked=false`로 남긴다 —
   `ops/ledgers/README.md`가 「원본을 찾지 못한 행도 지우지 않고 남긴다, 무엇을 잃었는지가
   기록이다」라고 적어 둔 것과 같은 이유다.
"""

import json
from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path

from multica_quant_ops.tagging.models import Asset, AssetFormatError


class RegistryFormatError(ValueError):
    """레지스트리 파일을 읽을 수 없을 때."""


def load_registry(path: Path) -> list[Asset]:
    """레지스트리를 읽는다. 파일이 없으면 빈 목록 — 첫 스캔을 막지 않는다."""
    if not path.exists():
        return []
    assets: list[Asset] = []
    seen: set[str] = set()
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise RegistryFormatError(f"{path}:{lineno} JSON이 아닙니다: {exc}") from exc
        if not isinstance(payload, dict):
            raise RegistryFormatError(f"{path}:{lineno} 한 줄이 객체가 아닙니다")
        try:
            asset = Asset.from_json(payload)
        except AssetFormatError as exc:
            raise RegistryFormatError(f"{path}:{lineno} {exc}") from exc
        if asset.asset_id in seen:
            raise RegistryFormatError(f"{path}:{lineno} asset_id가 중복입니다: {asset.asset_id}")
        seen.add(asset.asset_id)
        assets.append(asset)
    return assets


def dumps_registry(assets: Iterable[Asset]) -> str:
    """직렬화만 한다 — 두 번 돌려 같은 바이트가 나오는지 시험하기 위해 분리해 둔다."""
    lines = [
        json.dumps(asset.to_json(), ensure_ascii=False)
        for asset in sorted(assets, key=lambda item: item.asset_id)
    ]
    return "".join(line + "\n" for line in lines)


def save_registry(path: Path, assets: Iterable[Asset]) -> None:
    """asset_id 오름차순 고정, LF, 비ASCII 그대로. 재현성은 이 세 가지에서 온다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_registry(assets), encoding="utf-8", newline="\n")


def merge(
    existing: Sequence[Asset],
    scanned: Sequence[Asset],
    *,
    with_guide: bool = False,
) -> list[Asset]:
    """스캔 결과를 기존 레지스트리에 겹친다.

    `with_guide=False`(기본)이면 `guide` 블록은 기존 값을 그대로 둔다. 가이드는 명시적으로
    요청할 때만 움직인다 — 스캔이 조용히 제안을 갈아 끼우면 사람이 읽은 근거가 사라진다.
    """
    by_id = {asset.asset_id: asset for asset in existing}
    merged: dict[str, Asset] = {}

    for fresh in scanned:
        old = by_id.get(fresh.asset_id)
        if old is None:
            merged[fresh.asset_id] = fresh
            continue
        merged[fresh.asset_id] = replace(
            fresh,
            human=old.human,
            guide=fresh.guide if with_guide else old.guide,
        )

    for asset_id, old in by_id.items():
        if asset_id in merged:
            continue
        # 사라진 자산 — 지우지 않고 「지금은 없다」로 표시만 한다.
        merged[asset_id] = old.with_rule(replace(old.rule, tracked=False))

    return sorted(merged.values(), key=lambda item: item.asset_id)


def human_blocks(assets: Iterable[Asset]) -> dict[str, str]:
    """자산별 사람 라벨을 비교 가능한 문자열로. 검사 ④(G→H 오염)가 이걸 대조한다."""
    return {
        asset.asset_id: json.dumps(asset.human.to_json(), ensure_ascii=False, sort_keys=True)
        for asset in assets
    }


def carry_forward(scanned: Sequence[Asset], previous: Sequence[Asset]) -> list[Asset]:
    """달라진 게 없으면 이전 `measured_on`을 그대로 물려준다.

    `MANIFEST.csv`는 돌 때마다 91행 전부에 `captured_at`을 다시 찍는다. 그래서 그 파일의
    diff에는 신호가 없고, 신호가 없는 diff는 아무도 읽지 않는다. 주 1회 Actions가 이
    레지스트리를 301줄씩 갱신하면 한 달 안에 같은 운명이 된다.

    그래서 **무변화 재실행은 0줄 diff**가 되게 한다. 날짜 말고 다른 것이 하나라도 달라졌을
    때만 새 날짜가 찍히고, 그때 그 날짜는 「이때 달라졌다」는 뜻을 갖는다.
    """
    by_id = {asset.asset_id: asset for asset in previous}
    carried: list[Asset] = []
    for asset in scanned:
        old = by_id.get(asset.asset_id)
        if old is not None and replace(asset.rule, measured_on="") == replace(
            old.rule, measured_on=""
        ):
            carried.append(asset.with_rule(replace(asset.rule, measured_on=old.rule.measured_on)))
        else:
            carried.append(asset)
    return carried
