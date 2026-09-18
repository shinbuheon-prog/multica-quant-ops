"""MANIFEST 입력원 — 원본이 이미 사라진 것도 원장에 남긴다.

## 왜 이 입력원이 따로 있는가

`scanners/repo.py`는 **git이 추적하는 파일만** 훑는다. 그런데 대체불가 91개 중 56개는
추적 파일이 아니다 — `MANIFEST.csv`의 `note`가 전부 「원본을 찾지 못했다 — 이미 잃었거나
아직 만들어진 적이 없다」로 찍혀 있는 그 56개다. 밸류에이션 종목 detail 19 ·
대시보드 섹션 조각 13 · 채점 벌 3 · 그 외 21.

그것들을 원장에서 빼면 원장은 「지금 있는 것」의 목록이 된다. 그러면 층을 다시 지을 때
「이게 무엇이었나」를 물을 자리가 없다. `ops/ledgers/README.md`가 MANIFEST에 대해
「**원본을 찾지 못한 행도 지우지 않고 남긴다 — 무엇을 잃었는지가 기록이다**」라고 적은
원칙을 원장에도 적용한다.

## 여기서는 분류를 계산하지 않고 인용한다

`derive.classify()`는 「만드는 층이 지금 살아 있는가」로 판정한다. 그런데 이 56개는
**실물이 없다.** 판정할 대상 자체가 없으므로 계산이 맞지 않는다. 그래서 `MANIFEST.csv`의
`class` 열을 그대로 인용한다. `scanners/repo.py`가 계산하는 것과 규칙이 다른 이유가 이것이고,
두 스캐너의 머리글에 각각 적어 둔다.

## 자리를 container로 두는 것의 한계

56개를 전부 `locus=container`로 둔다. 층 지도가 서술하는 것이 컨테이너 작업 공간이고,
`container`의 어휘 정의가 「계산이 일어나는 자리 / 보관하는 자리가 아니다. 언제든 사라진다」
이기 때문이다 — 이 56개가 바로 그 문장을 증명한 파일들이다.

다만 `judgment_scores.csv`처럼 **사람이 기기에서 적었을 수도 있는 것**이 섞여 있다.
어느 쪽이었는지 레포는 모른다. 모르는 것을 아는 척하지 않고, 사람이 고칠 수 있게 둔다.
"""

import csv
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from multica_quant_ops.tagging.derive import UNKNOWN_CLASS, load_layer_graph
from multica_quant_ops.tagging.models import (
    Asset,
    GuideLabels,
    HumanLabels,
    Locus,
    RuleLabels,
    Scope,
)
from multica_quant_ops.tagging.scanners.repo import kind_of


def _names(body: Mapping[str, object], key: str) -> list[str]:
    """층 하나의 reads/writes. 목록이 아니면 조용히 건너뛴다 — derive._names와 같은 규칙."""
    value = body.get(key)
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def load_manifest_rows(manifest_path: Path) -> list[dict[str, str]]:
    """MANIFEST.csv를 읽는다. 파일이 없으면 빈 목록 — 스캔을 막지 않는다."""
    if not manifest_path.exists():
        return []
    with manifest_path.open(encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def scan_manifest(
    repo_root: Path,
    *,
    manifest_path: Path | None = None,
    layer_graph_path: Path | None = None,
    known_basenames: Iterable[str] = (),
    rows: Sequence[dict[str, str]] | None = None,
    measured_on: str | None = None,
) -> list[Asset]:
    """레포 스캐너가 만들지 못한 MANIFEST 이름만 자산으로 만든다.

    `known_basenames`는 레포 스캐너가 이미 낸 홑이름이다. 같은 파일이 두 자산이 되면
    한쪽에 적은 의미가 다른 쪽에서 안 보이므로, 겹치는 이름은 여기서 내지 않는다.
    """
    ledgers = repo_root / "ops" / "ledgers"
    manifest_path = manifest_path or ledgers / "MANIFEST.csv"
    layer_graph_path = layer_graph_path or ledgers / "layer_graph.json"
    stamp = measured_on or datetime.now(UTC).date().isoformat()

    known = set(known_basenames)
    graph = load_layer_graph(layer_graph_path)
    producers: dict[str, list[str]] = defaultdict(list)
    consumers: dict[str, list[str]] = defaultdict(list)
    for layer, body in sorted(graph.items()):
        for name in _names(body, "writes"):
            producers[name].append(str(layer))
        for name in _names(body, "reads"):
            consumers[name].append(str(layer))

    manifest_rows = rows if rows is not None else load_manifest_rows(manifest_path)

    assets: list[Asset] = []
    seen: set[str] = set()
    for row in manifest_rows:
        name = (row.get("file") or "").strip()
        if not name or name in known or name in seen:
            continue
        seen.add(name)
        assets.append(
            Asset(
                asset_id=f"{Locus.CONTAINER.value}:{name}",
                scope=Scope.QUANT,
                locus=Locus.CONTAINER,
                kind=kind_of(name),
                rule=RuleLabels(
                    cls=(row.get("class") or "").strip() or UNKNOWN_CLASS,
                    producers=tuple(producers.get(name, ())),
                    consumers=tuple(consumers.get(name, ())),
                    size=0,
                    sha256="",
                    tracked=False,
                    basename_ambiguous=False,
                    measured_on=stamp,
                ),
                human=HumanLabels(),
                guide=GuideLabels(),
            )
        )
    return sorted(assets, key=lambda item: item.asset_id)
