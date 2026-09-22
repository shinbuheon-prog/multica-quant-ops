from dataclasses import replace
from pathlib import Path

from multica_quant_ops.tagging.cli import main
from multica_quant_ops.tagging.models import (
    Asset,
    GuideLabels,
    HumanLabels,
    Kind,
    Locus,
    Scope,
)
from multica_quant_ops.tagging.registry import load_registry, save_registry

REPO_ROOT = Path(__file__).resolve().parents[1]


def _asset(path: str, *, guide: GuideLabels | None = None, meaning: str = "") -> Asset:
    return Asset(
        asset_id=f"repo:{path}",
        scope=Scope.QUANT,
        locus=Locus.REPO,
        kind=Kind.DOC,
        human=HumanLabels(meaning=meaning),
        guide=guide or GuideLabels(),
    )


def _workspace(tmp_path: Path, assets: list[Asset]) -> Path:
    registry = tmp_path / "ops" / "ledgers" / "assets.jsonl"
    save_registry(registry, assets)
    for name in ("tag_vocab.json",):
        target = tmp_path / "ops" / "ledgers" / name
        target.write_bytes((REPO_ROOT / "ops" / "ledgers" / name).read_bytes())
    return tmp_path


def _run(root: Path, *argv: str) -> int:
    return main(["--root", str(root), "promote", *argv])


PROPOSAL = GuideLabels(topics=("추론",), summary="제안된 뜻", not_="제안된 아닌것", by="추론")
SURVEYED = GuideLabels(
    topics=("설명없음",), summary="레포 어디에도 설명이 없다", by="조사"
)


def test_listing_without_yes_changes_nothing(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    root = _workspace(tmp_path, [_asset("a.md", guide=PROPOSAL)])
    registry = root / "ops/ledgers/assets.jsonl"
    before = registry.read_bytes()

    assert _run(root, "--all") == 0
    assert registry.read_bytes() == before
    assert "--yes" in capsys.readouterr().out


def test_promote_moves_the_proposal_into_the_human_block(tmp_path: Path) -> None:
    root = _workspace(tmp_path, [_asset("a.md", guide=PROPOSAL)])

    assert _run(root, "repo:a.md", "--yes", "--on", "2026-09-18", "--owner", "사람") == 0

    asset = load_registry(root / "ops/ledgers/assets.jsonl")[0]
    assert asset.human.meaning == "제안된 뜻"
    assert asset.human.not_ == "제안된 아닌것"
    assert asset.human.owner == "사람"
    assert asset.human.authored_on == "2026-09-18"


def test_promote_records_where_the_value_came_from(tmp_path: Path) -> None:
    """원장만 보고도 이 H가 승격된 것임을 알 수 있어야 한다."""
    root = _workspace(tmp_path, [_asset("a.md", guide=PROPOSAL)])

    _run(root, "repo:a.md", "--yes", "--on", "2026-09-18")

    evidence = load_registry(root / "ops/ledgers/assets.jsonl")[0].human.evidence
    assert "승격" in evidence and "2026-09-18" in evidence and "추론" in evidence


def test_promote_empties_the_guide_block(tmp_path: Path) -> None:
    """남겨 두면 다음에도 검토 대상으로 보인다."""
    root = _workspace(tmp_path, [_asset("a.md", guide=PROPOSAL)])

    _run(root, "repo:a.md", "--yes", "--on", "2026-09-18")

    assert load_registry(root / "ops/ledgers/assets.jsonl")[0].guide.is_empty()


def test_an_existing_human_label_is_not_overwritten(tmp_path: Path) -> None:
    root = _workspace(tmp_path, [_asset("a.md", guide=PROPOSAL, meaning="사람이 적은 뜻")])

    assert _run(root, "repo:a.md", "--yes") == 1
    assert load_registry(root / "ops/ledgers/assets.jsonl")[0].human.meaning == "사람이 적은 뜻"


def test_force_overwrites_an_existing_human_label(tmp_path: Path) -> None:
    root = _workspace(tmp_path, [_asset("a.md", guide=PROPOSAL, meaning="옛 뜻")])

    assert _run(root, "repo:a.md", "--yes", "--force", "--on", "2026-09-18") == 0
    assert load_registry(root / "ops/ledgers/assets.jsonl")[0].human.meaning == "제안된 뜻"


def test_a_surveyed_no_description_marker_is_refused(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    """「레포에 설명이 없다」를 의미로 올리면 진도 숫자가 거짓말을 한다."""
    root = _workspace(tmp_path, [_asset("a.md", guide=SURVEYED)])

    assert _run(root, "repo:a.md", "--yes") == 1
    assert "설명없음" in capsys.readouterr().err
    assert load_registry(root / "ops/ledgers/assets.jsonl")[0].human.meaning == ""


def test_promote_all_skips_surveyed_markers(tmp_path: Path) -> None:
    root = _workspace(
        tmp_path,
        [_asset("a.md", guide=PROPOSAL), _asset("b.md", guide=SURVEYED)],
    )

    assert _run(root, "--all", "--yes", "--on", "2026-09-18") == 0

    assets = {a.asset_id: a for a in load_registry(root / "ops/ledgers/assets.jsonl")}
    assert assets["repo:a.md"].human.meaning == "제안된 뜻"
    assert assets["repo:b.md"].human.meaning == ""


def test_promote_all_skips_assets_a_human_already_wrote(tmp_path: Path) -> None:
    root = _workspace(
        tmp_path,
        [_asset("a.md", guide=PROPOSAL, meaning="사람이 적은 뜻")],
    )

    assert _run(root, "--all", "--yes") == 0
    assert load_registry(root / "ops/ledgers/assets.jsonl")[0].human.meaning == "사람이 적은 뜻"


def test_an_unknown_asset_exits_one(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    root = _workspace(tmp_path, [_asset("a.md", guide=PROPOSAL)])

    assert _run(root, "repo:없는것.md", "--yes") == 1
    assert "그런 자산이 없습니다" in capsys.readouterr().err


def test_an_asset_without_a_proposal_exits_one(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    root = _workspace(tmp_path, [_asset("a.md")])

    assert _run(root, "repo:a.md", "--yes") == 1
    assert "올릴 제안이 없습니다" in capsys.readouterr().err


def test_promote_leaves_other_assets_untouched(tmp_path: Path) -> None:
    other = replace(_asset("b.md", meaning="건드리면 안 되는 뜻"))
    root = _workspace(tmp_path, [_asset("a.md", guide=PROPOSAL), other])

    _run(root, "repo:a.md", "--yes", "--on", "2026-09-18")

    assets = {a.asset_id: a for a in load_registry(root / "ops/ledgers/assets.jsonl")}
    assert assets["repo:b.md"] == other
