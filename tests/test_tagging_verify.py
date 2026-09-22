import json
from dataclasses import replace
from pathlib import Path

from multica_quant_ops.tagging.models import (
    Asset,
    GuideLabels,
    HumanLabels,
    Kind,
    Locus,
    RuleLabels,
    Scope,
)
from multica_quant_ops.tagging.verify import Floor, human_boundary, verify
from multica_quant_ops.tagging.vocab import Vocab, load_vocab

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_VOCAB = REPO_ROOT / "ops" / "ledgers" / "tag_vocab.json"


def _vocab() -> Vocab:
    return load_vocab(REAL_VOCAB)


def _asset(path: str = "a.md", *, meaning: str = "", cls: str = "그래프밖", **kwargs: object) -> Asset:
    return Asset(
        asset_id=f"repo:{path}",
        scope=Scope.QUANT,
        locus=Locus.REPO,
        kind=Kind.DOC,
        rule=RuleLabels(cls=cls, tracked=True, measured_on="2026-09-18"),
        human=HumanLabels(meaning=meaning, **kwargs),  # type: ignore[arg-type]
    )


def _codes(report: object) -> list[str]:
    return [finding.check for finding in report.findings]  # type: ignore[attr-defined]


def test_a_clean_registry_passes() -> None:
    report = verify([_asset(meaning="뜻")], _vocab())

    assert report.passed
    assert report.total == 1 and report.meaningful == 1 and report.unmeaning == 0


def test_an_unknown_class_is_reported() -> None:
    report = verify([_asset(cls="이상한분류")], _vocab())

    assert "①어휘" in _codes(report)
    assert "이상한분류" in report.render()


def test_an_unknown_sensitivity_is_reported() -> None:
    report = verify([_asset(sensitivity="일급기밀")], _vocab())

    assert "①어휘" in _codes(report)


def test_the_placeholder_class_is_not_treated_as_unknown() -> None:
    assert verify([_asset(cls="미분류")], _vocab()).passed


def test_an_empty_sensitivity_is_not_treated_as_unknown() -> None:
    assert verify([_asset(sensitivity="")], _vocab()).passed


def test_a_defective_vocabulary_is_reported_even_with_clean_assets(tmp_path: Path) -> None:
    path = tmp_path / "v.json"
    path.write_text(
        json.dumps(
            {"어휘": {"가": {"갈래": "class", "정의": "x", "무엇이_아닌가": "", "헷갈리는_짝": ["나"]}}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    report = verify([], load_vocab(path))

    assert "②짝" in _codes(report)
    assert "③정의" in _codes(report)


def test_a_tracked_file_missing_from_the_registry_is_reported() -> None:
    report = verify([_asset("a.md")], _vocab(), tracked=["a.md", "b.md"])

    assert "⑤누락" in _codes(report)
    assert "repo:b.md" in report.render()


def test_coverage_is_skipped_when_the_tree_could_not_be_listed() -> None:
    assert verify([_asset("a.md")], _vocab(), tracked=None).passed


def test_a_scan_that_leaves_human_labels_alone_passes_the_boundary_check() -> None:
    existing = [_asset("a.md", meaning="사람이 적은 뜻")]
    scanned = [_asset("a.md", cls="고아입력")]

    assert human_boundary(existing, scanned) == []
    assert verify(existing, _vocab(), scanned=scanned).passed


def test_a_scanner_that_emits_a_human_label_is_caught() -> None:
    """④-a — 스캐너는 R만 만들어야 한다. 여기가 실제로 잡는 쪽이다."""
    existing = [_asset("a.md", meaning="사람이 적은 뜻")]
    contaminating = [replace(_asset("a.md"), human=HumanLabels(meaning="기계가 지어낸 뜻"))]

    findings = human_boundary(existing, contaminating)

    assert [finding.check for finding in findings] == ["④경계"]
    assert findings[0].subject == "repo:a.md"
    assert "R만" in findings[0].detail


def test_the_real_scanner_passes_the_boundary_check() -> None:
    """④-a를 실물 스캐너에 건다 — 이 시험이 스캐너의 규율을 붙잡아 둔다."""
    from multica_quant_ops.tagging.scanners.repo import scan_repo

    scanned = scan_repo(REPO_ROOT, measured_on="2026-09-18")

    assert scanned, "레포를 훑지 못하면 시험이 무의미하다"
    assert human_boundary([], scanned) == []


def test_a_guide_label_alone_never_disturbs_the_human_block() -> None:
    existing = [_asset("a.md", meaning="뜻")]
    scanned = [replace(_asset("a.md"), guide=GuideLabels(summary="제안", by="llm"))]

    assert human_boundary(existing, scanned) == []


def test_the_floor_catches_a_scanner_that_silently_found_nothing() -> None:
    report = verify([_asset(meaning="뜻")], _vocab(), floor=Floor(min_assets=300))

    assert "⑥기준선" in _codes(report)
    assert "min_assets" in report.render()


def test_the_floor_catches_meaning_going_backwards() -> None:
    report = verify([_asset(), _asset("b.md")], _vocab(), floor=Floor(max_unmeaning=1))

    assert "⑥기준선" in _codes(report)
    assert "max_unmeaning" in report.render()


def test_the_floor_passes_when_things_improved() -> None:
    assert verify(
        [_asset(meaning="뜻")], _vocab(), floor=Floor(min_assets=1, max_unmeaning=5)
    ).passed


def test_floor_is_loaded_from_the_shipped_file() -> None:
    floor = Floor.load(REPO_ROOT / "ops" / "tag_floor.json")

    assert floor.min_assets > 0
    assert floor.max_unmeaning is not None


def test_render_names_every_finding() -> None:
    report = verify([_asset(cls="이상한분류")], _vocab(), tracked=["a.md", "b.md"])

    rendered = report.render()
    assert "이상한분류" in rendered and "repo:b.md" in rendered
    assert f"NG {report.ng}" in rendered
