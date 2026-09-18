import json
from pathlib import Path

from multica_quant_ops.tagging.models import Kind, Locus, Scope
from multica_quant_ops.tagging.scanners.repo import SELF_REFERENTIAL, kind_of, scan_repo

GRAPH = {
    "단계": 2,
    "그래프": {
        "s1.py": {"reads": ["raw.csv"], "writes": ["mid.csv"]},
        "gone.py": {"reads": ["mid.csv"], "writes": ["lost.csv"]},
    },
}


def _mini_repo(tmp_path: Path, files: dict[str, str]) -> Path:
    for relative, body in files.items():
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    graph_path = tmp_path / "ops" / "ledgers" / "layer_graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(json.dumps(GRAPH, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def _scan(tmp_path: Path, files: dict[str, str], **kwargs: object) -> dict[str, object]:
    root = _mini_repo(tmp_path, files)
    assets = scan_repo(
        root,
        files=list(files),
        alive=frozenset({"s1.py"}),
        measured_on="2026-09-18",
        **kwargs,  # type: ignore[arg-type]
    )
    return {asset.asset_id: asset for asset in assets}


def test_every_tracked_file_becomes_exactly_one_asset(tmp_path: Path) -> None:
    found = _scan(tmp_path, {"raw.csv": "a", "mid.csv": "b", "docs/x.md": "c"})

    assert set(found) == {"repo:raw.csv", "repo:mid.csv", "repo:docs/x.md"}


def test_the_class_comes_from_the_layer_graph(tmp_path: Path) -> None:
    found = _scan(tmp_path, {"raw.csv": "a", "mid.csv": "b", "lost.csv": "c", "other.md": "d"})

    assert found["repo:raw.csv"].rule.cls == "고아입력"  # type: ignore[union-attr]
    assert found["repo:mid.csv"].rule.cls == "재생성가능"  # type: ignore[union-attr]
    assert found["repo:lost.csv"].rule.cls == "생산자유실"  # type: ignore[union-attr]
    assert found["repo:other.md"].rule.cls == "그래프밖"  # type: ignore[union-attr]


def test_producers_and_consumers_come_from_the_graph_edges(tmp_path: Path) -> None:
    found = _scan(tmp_path, {"mid.csv": "b"})

    rule = found["repo:mid.csv"].rule  # type: ignore[union-attr]
    assert rule.producers == ("s1.py",)
    assert rule.consumers == ("gone.py",)


def test_two_files_with_the_same_basename_stay_two_assets_and_are_flagged(tmp_path: Path) -> None:
    """2026-09-18 결함 ③의 재발 감시 — 홑이름으로 찾으면 낡은 사본을 집는다."""
    found = _scan(tmp_path, {"pipeline/s1.py": "x", "s1.py": "y"})

    assert set(found) == {"repo:pipeline/s1.py", "repo:s1.py"}
    assert all(asset.rule.basename_ambiguous for asset in found.values())  # type: ignore[union-attr]


def test_a_unique_basename_is_not_flagged(tmp_path: Path) -> None:
    found = _scan(tmp_path, {"only.py": "x"})

    assert found["repo:only.py"].rule.basename_ambiguous is False  # type: ignore[union-attr]


def test_the_registry_itself_is_recorded_without_a_fingerprint(tmp_path: Path) -> None:
    """자기 지문을 적으면 쓰는 순간 틀려진다 — 다시 돌려도 안 멎는다."""
    relative = min(SELF_REFERENTIAL)
    found = _scan(tmp_path, {relative: "긴 내용이 들어 있다"})

    rule = found[f"repo:{relative}"].rule  # type: ignore[union-attr]
    assert rule.sha256 == ""
    assert rule.size == 0


def test_other_files_do_get_a_fingerprint(tmp_path: Path) -> None:
    found = _scan(tmp_path, {"raw.csv": "abc"})

    rule = found["repo:raw.csv"].rule  # type: ignore[union-attr]
    assert len(rule.sha256) == 64
    assert rule.size == 3


def test_a_non_ascii_path_survives_intact(tmp_path: Path) -> None:
    found = _scan(tmp_path, {"ops/ledgers/온톨로지.md": "사전"})

    assert "repo:ops/ledgers/온톨로지.md" in found


def test_a_file_git_knows_but_the_tree_lacks_is_skipped(tmp_path: Path) -> None:
    root = _mini_repo(tmp_path, {"raw.csv": "a"})

    assets = scan_repo(
        root,
        files=["raw.csv", "vanished.csv"],
        alive=frozenset({"s1.py"}),
        measured_on="2026-09-18",
    )

    assert [asset.asset_id for asset in assets] == ["repo:raw.csv"]


def test_scanners_never_emit_human_or_guide_labels(tmp_path: Path) -> None:
    """H/R/G 경계의 실행 지점 — 스캐너는 R만 만든다."""
    found = _scan(tmp_path, {"raw.csv": "a", "docs/x.md": "b"})

    assert all(asset.human.is_empty() for asset in found.values())  # type: ignore[union-attr]
    assert all(asset.guide.is_empty() for asset in found.values())  # type: ignore[union-attr]


def test_scope_locus_and_kind_are_set(tmp_path: Path) -> None:
    found = _scan(tmp_path, {"raw.csv": "a"})
    asset = found["repo:raw.csv"]

    assert asset.scope is Scope.QUANT  # type: ignore[union-attr]
    assert asset.locus is Locus.REPO  # type: ignore[union-attr]
    assert asset.kind is Kind.TABLE  # type: ignore[union-attr]


def test_kind_falls_back_to_binary_rather_than_guessing() -> None:
    assert kind_of("a.csv") is Kind.TABLE
    assert kind_of("a.json") is Kind.RECORD
    assert kind_of("a.md") is Kind.DOC
    assert kind_of("a.py") is Kind.CODE
    assert kind_of("a.xlsx") is Kind.BINARY
    assert kind_of("LICENSE") is Kind.BINARY
