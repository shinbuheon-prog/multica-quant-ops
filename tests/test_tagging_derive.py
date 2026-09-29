"""이식본이 원본과 같은 답을 내는지 대조한다.

`tools/ledger_backup.py`의 `classify()`를 `tagging/derive.py`로 옮겼으므로, 두 벌이
어긋나지 않는다는 것을 시험이 증명해야 한다. 두 가지로 확인한다:

1. 원본 `self_test()`가 쓰는 **바로 그 고정자료**로 같은 판정이 나오는가
2. 실물 `ops/ledgers/MANIFEST.csv`와 판정이 **실제로 일치**하는가

2번이 통과하는 한 두 벌은 같은 답을 낸다. v2에서 `ledger_backup.py`가 이 함수를 import
하면 대조는 동어반복이 되고, 그때 이 시험을 지운다.

## 2번에 예외가 하나 있다 — 스냅샷과 계산을 맞대고 있기 때문이다 (2026-09-21)

`MANIFEST.csv`는 `captured_at`이 박힌 **스냅샷**이고 이식본은 **지금** 계산한다.
그 사이에 레포가 달라지면 둘은 정당하게 갈라진다. 실제로 갈라졌다 —
2026-09-18에 MANIFEST를 찍을 때 `producers_alive`가 비어 있던 채점 드라이버 8벌이
2026-09-19에 복구되면서, 그것이 만드는 파일 5개가 생산자유실에서 재생성가능으로
내려왔다.

이건 이식본의 버그가 아니라 **MANIFEST가 낡았다는 사실**이고, 기기에서
`ops\backup-ledgers.ps1`을 다음에 돌리면 저절로 사라진다(재생성가능이 되면
`irreplaceable()`이 아예 빼 버린다). 그래서 그 방향만, 그리고 **되살아난 층을 파일로
직접 확인한 뒤에만** 예외로 둔다. 반대 방향(재생성가능 → 생산자유실)과 그 밖의 모든
어긋남은 그대로 실패다 — 예외를 넓히면 이 시험이 아무것도 안 잡게 된다.
"""

import csv
import json
from pathlib import Path

from multica_quant_ops.tagging.derive import (
    ALWAYS,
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


def _producer_came_back(row: dict[str, str], verdict: object) -> bool:
    """「대장을 찍은 뒤에 만들던 층이 되살아났다」가 어긋남을 설명하는가.

    말로 넘기지 않고 **파일이 실제로 있는지** 확인한다. 셋 다 맞아야 예외다:
      ① 대장은 그때 「살아 있는 층 없음」이라고 적었다
      ② 이식본이 지금 살아 있다고 본 층이 레포에 파일로 있다
      ③ 방향이 생산자유실 → 재생성가능이다 (반대는 손실이므로 예외가 아니다)
    """
    if row["class"] != PRODUCER_LOST or getattr(verdict, "cls", "") != REGENERABLE:
        return False
    if row["producers_alive"].strip():
        return False  # 그때도 살아 있었다면 낡음으로 설명되지 않는다
    revived = getattr(verdict, "producers_alive", ())
    if not revived:
        return False
    return all(
        any(
            found.is_file() and "__pycache__" not in found.parts
            for found in REPO_ROOT.rglob(Path(layer).name)
        )
        for layer in revived
    )


def test_the_port_matches_the_real_manifest_on_every_row() -> None:
    """실물 대조. MANIFEST는 `irreplaceable()`을 거친 뒤라 전 행이 대체불가한 것이다."""
    manifest_path = REPO_ROOT / "ops" / "ledgers" / "MANIFEST.csv"
    graph_path = REPO_ROOT / "ops" / "ledgers" / "layer_graph.json"
    if not manifest_path.exists() or not graph_path.exists():
        return  # 원장 없이 받은 사본에서는 대조할 것이 없다

    table = classify(load_layer_graph(graph_path), alive_scripts(REPO_ROOT))

    with manifest_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows, "MANIFEST가 비어 있으면 대조가 무의미하다"

    mismatches: list[str] = []
    stale: list[str] = []
    compared = 0
    for row in rows:
        name, expected = row["file"], row["class"]
        verdict = table.get(name)
        if verdict is None:
            # 그래프밖 — 층 지도가 이름조차 모르는 것. 계산이 아니라 폴더 훑기에서 왔다.
            # ALWAYS(사람 소유)는 그래프밖이어도 「·반드시」가 붙는다 — deep_analysis_index.csv가 2026-09-29 백업에서 처음 들어왔다
            want = f"{OFF_GRAPH}·반드시" if name in ALWAYS else OFF_GRAPH
            assert expected == want, f"{name}: 그래프가 모르는데 {expected}로 적혀 있다(기대 {want})"
            continue
        compared += 1
        got = irreplaceable_class(name, verdict)
        if got == expected:
            continue
        if _producer_came_back(row, verdict):
            stale.append(f"{name} (만들던 층 복구됨: {' '.join(verdict.producers_alive)})")
            continue
        mismatches.append(f"{name}: 이식본 {got} vs 대장 {expected}")

    assert not mismatches, "\n".join(mismatches)
    assert compared > 50, f"대조한 행이 {compared}개뿐이면 시험이 약하다"
    # 예외가 전 행을 삼키면 이 시험은 아무것도 안 잡는다.
    assert len(stale) < compared // 2, (
        f"낡음 예외가 {len(stale)}/{compared}행을 덮고 있다 — 대장을 다시 찍어야 한다:\n"
        + "\n".join(stale)
    )


def test_the_manifest_is_only_stale_in_the_one_direction_we_allow() -> None:
    """낡음 예외가 덮는 행이 **늘지** 않는지 본다.

    예외를 둔 채 목록을 안 적으면, 다음에 다른 행이 조용히 그 예외로 들어가도 아무도
    모른다. 그래서 이름을 적어 둔다.

    ## 왜 `==`가 아니라 `⊆`인가 (2026-09-21 고침)

    기기에서 `ops\backup-ledgers.ps1`을 돌려 대장을 다시 찍으면 이 5행은 대장에서
    아예 빠진다(재생성가능이 되면 `irreplaceable()`이 뺀다). 그건 **좋아진 것**인데
    `==`로 두면 그때 CI가 빨개진다 — 잘한 일에 벌을 주는 꼴이다.

    `ops/verify_floor.json`이 「나빠지면 막고 좋아지면 통과」인 것과 자세를 맞춘다.
    늘거나 모르는 이름이 들어오면 그대로 실패한다.
    """
    manifest_path = REPO_ROOT / "ops" / "ledgers" / "MANIFEST.csv"
    graph_path = REPO_ROOT / "ops" / "ledgers" / "layer_graph.json"
    if not manifest_path.exists() or not graph_path.exists():
        return

    table = classify(load_layer_graph(graph_path), alive_scripts(REPO_ROOT))
    with manifest_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    stale = {
        row["file"]
        for row in rows
        if (verdict := table.get(row["file"])) is not None
        and irreplaceable_class(row["file"], verdict) != row["class"]
        and _producer_came_back(row, verdict)
    }
    expected = {
        # 2026-09-19 「채점 드라이버 8벌 복구」 뒤로 대장(2026-09-18)이 못 따라온 것들.
        "drive_manifest.json",
        "judgment_scores.csv",
        "score5_full.json",
        "score5b_full.json",
        "score6_full.json",
    }
    assert stale <= expected, (
        "낡음 예외에 적어 두지 않은 행이 들어왔습니다: "
        + ", ".join(sorted(stale - expected))
        + "\n  적어 둔 것: "
        + ", ".join(sorted(expected))
        + "\n왜 늘었는지 먼저 확인하십시오 — 예외를 넓히는 것이 답인 경우는 드뭅니다."
    )


def test_the_port_of_ALWAYS_is_the_same_as_the_backup_tools() -> None:
    """이식본이 도구 원본과 갈라지면 깨진다 — 2026-09-29에 이식본이 여섯 줄 뒤처져 있었다(사람 소유 파일)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("ledger_backup_tool", REPO_ROOT / "tools" / "ledger_backup.py")
    assert spec and spec.loader
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)

    assert dict(ALWAYS) == dict(tool.ALWAYS)
