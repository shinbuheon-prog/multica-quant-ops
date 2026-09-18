"""대체가능성 계산 — `tools/ledger_backup.py:classify()`의 타입 붙인 이식본.

## 왜 이식인가 (계획을 고친 자리)

처음 계획은 「계산하지 말고 `MANIFEST.csv`의 `class` 열을 읽자」였다. 실물을 세어 보니
그 전제가 틀렸다 — MANIFEST는 91행이고 전부 **되살릴 수 없는 것만** 담는다:

    고아입력 42 · 생산자유실 33 · 그래프밖 14 · 재생성가능·반드시 2

평범한 `재생성가능`은 한 행도 없다. `irreplaceable()`이 쓰기 전에 걸러 내기 때문이다.
그러니 MANIFEST를 입력으로 쓰면 추적 파일 301개 중 280개가 「미분류」로 남는다.

그래서 계산을 이쪽에도 둔다. 대신 **두 벌이 어긋나지 않는다는 것을 시험이 증명한다** —
`tests/test_tagging_derive.py`가 ① `ledger_backup.py`의 자체검사와 같은 고정자료로 같은
답이 나오는지, ② 실물 `MANIFEST.csv` 91행과 판정이 일치하는지를 대조한다.
v2에서 이 함수를 `tools/ledger_backup.py`가 거꾸로 import 하면 두 벌이 한 벌이 된다.

## 판정 규칙 (원본과 같다)

| 만드는 층이 | 그 층이 지금 | 분류 |
|---|---|---|
| 없다 | — | 고아입력 — 사람이 넣었거나 밖에서 받아 왔다 |
| 있다 | 없다 | 생산자유실 — 지우면 끝이다 |
| 있다 | 있다 | 재생성가능 — 다시 돌리면 나온다 |

층 지도가 이름조차 모르는 파일은 `그래프밖`이다. `src/`·`tests/`·`docs/`처럼 파이프라인
바깥의 파일이 대부분 여기 들어온다 — 「층 지도가 모른다」는 사실 그대로의 뜻이다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from multica_quant_ops.tagging.models import UNCLASSIFIED

ORPHAN = "고아입력"
PRODUCER_LOST = "생산자유실"
REGENERABLE = "재생성가능"
OFF_GRAPH = "그래프밖"

# 판정 자체를 안 한 것. 「그래프밖」(지도가 모른다는 판정)과 다르다.
UNKNOWN_CLASS = UNCLASSIFIED

# 돌 때마다 새로 생기는 기록물 — ledger_backup.TRANSIENT와 같은 목록이다.
TRANSIENT: frozenset[str] = frozenset({"run.log"})

# 「재생성가능」이라도 반드시 지키는 것. ledger_backup.ALWAYS의 이유를 그대로 옮겼다.
ALWAYS: Mapping[str, str] = {
    "layer_graph.json": "복구의 근거가 되는 지도 — 이게 없으면 무엇을 잃었는지도 못 센다",
    "run_baseline.json": "사고 이전 기준선 — 다시 돌리면 오늘 값으로 덮여 영영 사라진다",
}

# 층이 살아 있는지 판정할 때 훑는 곳 — ledger_backup.alive_scripts와 같다.
SCRIPT_ROOTS = ("fundamentals_pipeline", "tools", "src", "gas")


@dataclass(frozen=True)
class GraphVerdict:
    """층 지도가 아는 이름 하나에 대한 판정."""

    cls: str
    reads: tuple[str, ...]
    producers: tuple[str, ...]
    producers_alive: tuple[str, ...]


def alive_scripts(repo_root: Path) -> frozenset[str]:
    """레포에 실제로 있는 스크립트 이름(홑이름). 층이 살아 있는지의 근거다."""
    names: set[str] = set()
    for sub in SCRIPT_ROOTS:
        directory = repo_root / sub
        if not directory.is_dir():
            continue
        for path in directory.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                names.add(path.name)
    return frozenset(names)


def classify(
    graph: Mapping[str, Mapping[str, object]],
    alive: frozenset[str] | set[str],
    *,
    transient: frozenset[str] = TRANSIENT,
) -> dict[str, GraphVerdict]:
    """층 지도와 「그 층이 지금 있는가」를 겹쳐 이름마다 판정을 낸다.

    손으로 적은 목록이 아니라 계산이라서 **스스로 낡지 않는다** — 층을 하나 복원하면 그
    파일은 다음 실행에서 저절로 생산자유실에서 재생성가능으로 내려간다.
    """
    reads: dict[str, list[str]] = {}
    writes: dict[str, list[str]] = {}
    for layer, body in graph.items():
        for name in _names(body, "reads"):
            reads.setdefault(name, []).append(layer)
        for name in _names(body, "writes"):
            writes.setdefault(name, []).append(layer)

    verdicts: dict[str, GraphVerdict] = {}
    for name in sorted(set(reads) | set(writes)):
        if name in transient:
            continue
        producers = sorted(writes.get(name, []))
        live = [layer for layer in producers if Path(layer).name in alive]
        if not producers:
            cls = ORPHAN
        elif not live:
            cls = PRODUCER_LOST
        else:
            cls = REGENERABLE
        verdicts[name] = GraphVerdict(
            cls=cls,
            reads=tuple(sorted(reads.get(name, []))),
            producers=tuple(producers),
            producers_alive=tuple(live),
        )
    return verdicts


def _names(body: Mapping[str, object], key: str) -> Sequence[str]:
    value = body.get(key)
    if not isinstance(value, list):
        return ()
    return [str(item) for item in value]


def irreplaceable_class(name: str, verdict: GraphVerdict) -> str:
    """ALWAYS 예외를 붙인 분류. `MANIFEST.csv`가 쓰는 표기(`…·반드시`)와 같다."""
    return f"{verdict.cls}·반드시" if name in ALWAYS else verdict.cls


def load_layer_graph(path: Path) -> dict[str, Mapping[str, object]]:
    """`layer_graph.json`의 「그래프」만 꺼낸다. 파일이 없으면 빈 지도 — 스캔을 막지 않는다."""
    import json

    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    graph = raw.get("그래프") if isinstance(raw, dict) else None
    if not isinstance(graph, dict):
        return {}
    return {str(layer): body for layer, body in graph.items() if isinstance(body, dict)}
