"""이식본이 원본과 같은 답을 내는지 대조한다.

`tools/ledger_backup.py`의 `classify()`를 `tagging/derive.py`로 옮겼으므로, 두 벌이
어긋나지 않는다는 것을 시험이 증명해야 한다. 두 가지로 확인한다:

1. 원본 `self_test()`가 쓰는 **바로 그 고정자료**로 같은 판정이 나오는가
2. 실물 `ops/ledgers/MANIFEST.csv` 91행과 판정이 **실제로 일치**하는가

2번이 통과하는 한 두 벌은 같은 답을 낸다. v2에서 `ledger_backup.py`가 이 함수를 import
하면 대조는 동어반복이 되고, 그때 이 시험을 지운다.
"""

import csv
import json
from pathlib import Path

from multica_quant_ops.tagging.derive import (
    OFF_GRAPH,
    ORPHAN,
    PRODUCER_LOST,
    REGENERABLE,
    alive_scripts,
    classify,
    irreplaceable_class,
    load_layer_graph,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

# tools/ledger_backup.py: self_test()가 쓰는 고정자료를 글자 그대로 옮겼다.
FIXTURE_GRAPH = {
    "s1.py": {"reads": ["raw.csv"], "writes": ["mid.csv"]},
    "s2.py": {"reads": ["mid.csv", "hand.csv"], "writes": ["out.csv"]},
    "gone.py": {"reads": ["out.csv"], "writes": ["lost.csv"]},
    "s3.py": {"reads": ["lost.csv", "run.log"], "writes": []},
}
FIXTURE_ALIVE = frozenset({"s1.py", "s2.py", "s3.py"})  # gone.py 는 없다


def test_the_ported_classifier_agrees_with_the_original_self_test() -> None:
    table = classify(FIXTURE_GRAPH, FIXTURE_ALIVE)

    assert table["raw.csv"].cls == ORPHAN, "아무도 만들지 않는 입력은 고아입력"
    assert table["hand.csv"].cls == ORPHAN, "사람이 넣는 파일도 고아입력"
    assert table["mid.csv"].cls == REGENERABLE, "만드는 층이 살아 있으면 재생성가능"
    assert table["lost.csv"].cls == PRODUCER_LOST, "만드는 층이 사라졌으면 생산자유실"
    assert table["lost.csv"].producers == ("gone.py",), "사라진 층 이름이 남는다"
    assert "run.log" not in table, "돌 때마다 새로 생기는 기록물은 대상이 아니다"


def test_restoring_a_layer_demotes_its_output_on_its_own() -> None:
    """손으로 적은 목록이 아니라 계산이라서 스스로 낡지 않는다 — 그 성질을 직접 잰다."""
    before = classify(FIXTURE_GRAPH, FIXTURE_ALIVE)
    after = classify(FIXTURE_GRAPH, FIXTURE_ALIVE | {"gone.py"})

    assert before["lost.csv"].cls == PRODUCER_LOST
    assert after["lost.csv"].cls == REGENERABLE


def test_always_files_carry_the_반드시_marker() -> None:
    graph = {"s1.py": {"reads": [], "writes": ["layer_graph.json", "other.json"]}}
    table = classify(graph, frozenset({"s1.py"}))

    assert irreplaceable_class("layer_graph.json", table["layer_graph.json"]) == "재생성가능·반드시"
    assert irreplaceable_class("other.json", table["other.json"]) == REGENERABLE


def test_a_layer_with_no_edges_contributes_nothing() -> None:
    assert classify({"s1.py": {"reads": [], "writes": []}}, frozenset()) == {}


def test_a_malformed_layer_body_is_skipped_not_crashed() -> None:
    table = classify({"s1.py": {"reads": "raw.csv", "writes": ["mid.csv"]}}, frozenset({"s1.py"}))

    assert "raw.csv" not in table
    assert table["mid.csv"].cls == REGENERABLE


def test_load_layer_graph_of_a_missing_file_is_empty(tmp_path: Path) -> None:
    assert load_layer_graph(tmp_path / "nope.json") == {}


def test_load_layer_graph_ignores_a_file_without_the_graph_key(tmp_path: Path) -> None:
    path = tmp_path / "g.json"
    path.write_text(json.dumps({"단계": 94}), encoding="utf-8")

    assert load_layer_graph(path) == {}


def test_the_port_matches_the_real_manifest_on_every_row() -> None:
    """실물 대조. MANIFEST는 `irreplaceable()`을 거친 뒤라 91행 전부 대체불가한 것이다."""
    manifest_path = REPO_ROOT / "ops" / "ledgers" / "MANIFEST.csv"
    graph_path = REPO_ROOT / "ops" / "ledgers" / "layer_graph.json"
    if not manifest_path.exists() or not graph_path.exists():
        return  # 원장 없이 받은 사본에서는 대조할 것이 없다

    table = classify(load_layer_graph(graph_path), alive_scripts(REPO_ROOT))

    with manifest_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows, "MANIFEST가 비어 있으면 대조가 무의미하다"

    mismatches: list[str] = []
    compared = 0
    for row in rows:
        name, expected = row["file"], row["class"]
        verdict = table.get(name)
        if verdict is None:
            # 그래프밖 — 층 지도가 이름조차 모르는 것. 계산이 아니라 폴더 훑기에서 왔다.
            assert expected == OFF_GRAPH, f"{name}: 그래프가 모르는데 {expected}로 적혀 있다"
            continue
        compared += 1
        if irreplaceable_class(name, verdict) != expected:
            mismatches.append(f"{name}: 이식본 {irreplaceable_class(name, verdict)} vs 대장 {expected}")

    assert not mismatches, "\n".join(mismatches)
    assert compared > 50, f"대조한 행이 {compared}개뿐이면 시험이 약하다"
