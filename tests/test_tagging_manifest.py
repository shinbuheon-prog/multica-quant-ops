from pathlib import Path

from multica_quant_ops.tagging.models import Kind, Locus, Scope
from multica_quant_ops.tagging.scanners.manifest import load_manifest_rows, scan_manifest

REPO_ROOT = Path(__file__).resolve().parents[1]

GRAPH = {
    "단계": 2,
    "그래프": {
        "calc.py": {"reads": ["raw.csv"], "writes": ["lost.json"]},
        "read.py": {"reads": ["lost.json"], "writes": []},
    },
}
ROWS = [
    {"file": "lost.json", "class": "생산자유실"},
    {"file": "kept.csv", "class": "고아입력"},
]


def _graph(tmp_path: Path) -> Path:
    import json

    path = tmp_path / "layer_graph.json"
    path.write_text(json.dumps(GRAPH, ensure_ascii=False), encoding="utf-8")
    return path


def _scan(tmp_path: Path, *, known: tuple[str, ...] = ()) -> dict[str, object]:
    assets = scan_manifest(
        tmp_path,
        layer_graph_path=_graph(tmp_path),
        rows=ROWS,
        known_basenames=known,
        measured_on="2026-09-18",
    )
    return {asset.asset_id: asset for asset in assets}


def test_lost_names_become_container_assets(tmp_path: Path) -> None:
    found = _scan(tmp_path)

    assert set(found) == {"container:lost.json", "container:kept.csv"}


def test_a_name_the_repo_scanner_already_covered_is_skipped(tmp_path: Path) -> None:
    """같은 파일이 두 자산이 되면 한쪽에 적은 의미가 다른 쪽에서 안 보인다."""
    found = _scan(tmp_path, known=("kept.csv",))

    assert set(found) == {"container:lost.json"}


def test_the_class_is_quoted_from_the_manifest_not_recomputed(tmp_path: Path) -> None:
    """실물이 없으니 「층이 살아 있는가」를 적용할 대상 자체가 없다 — 그래서 인용한다."""
    found = _scan(tmp_path)

    assert found["container:lost.json"].rule.cls == "생산자유실"  # type: ignore[union-attr]
    assert found["container:kept.csv"].rule.cls == "고아입력"  # type: ignore[union-attr]


def test_lineage_still_comes_from_the_layer_graph(tmp_path: Path) -> None:
    rule = _scan(tmp_path)["container:lost.json"].rule  # type: ignore[union-attr]

    assert rule.producers == ("calc.py",)
    assert rule.consumers == ("read.py",)


def test_a_lost_asset_carries_no_fingerprint_and_is_untracked(tmp_path: Path) -> None:
    rule = _scan(tmp_path)["container:lost.json"].rule  # type: ignore[union-attr]

    assert rule.tracked is False
    assert rule.sha256 == ""
    assert rule.size == 0


def test_scope_locus_and_kind_are_set(tmp_path: Path) -> None:
    asset = _scan(tmp_path)["container:kept.csv"]

    assert asset.scope is Scope.QUANT  # type: ignore[union-attr]
    assert asset.locus is Locus.CONTAINER  # type: ignore[union-attr]
    assert asset.kind is Kind.TABLE  # type: ignore[union-attr]


def test_scanners_never_emit_human_or_guide_labels(tmp_path: Path) -> None:
    found = _scan(tmp_path)

    assert all(a.human.is_empty() for a in found.values())  # type: ignore[union-attr]
    assert all(a.guide.is_empty() for a in found.values())  # type: ignore[union-attr]


def test_a_missing_manifest_is_not_an_error(tmp_path: Path) -> None:
    assert load_manifest_rows(tmp_path / "nope.csv") == []
    assert scan_manifest(tmp_path, manifest_path=tmp_path / "nope.csv", rows=None) == []


def test_a_row_without_a_filename_is_skipped(tmp_path: Path) -> None:
    assets = scan_manifest(
        tmp_path,
        layer_graph_path=_graph(tmp_path),
        rows=[{"file": "  ", "class": "고아입력"}, {"file": "ok.json", "class": "고아입력"}],
        measured_on="2026-09-18",
    )

    assert [a.asset_id for a in assets] == ["container:ok.json"]


def test_the_real_manifest_yields_the_lost_files(tmp_path: Path) -> None:
    """실물 대조 — 레포의 MANIFEST 91행이 자산이 된다."""
    manifest = REPO_ROOT / "ops" / "ledgers" / "MANIFEST.csv"
    if not manifest.exists():
        return

    assets = scan_manifest(REPO_ROOT, measured_on="2026-09-18")

    assert len(assets) == len(load_manifest_rows(manifest))
    assert all(not a.rule.tracked for a in assets)
