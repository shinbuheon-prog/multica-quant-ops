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
    if meaning:
        kwargs.setdefault("authored_by", "세션")  # 의미가 있으면 적은이도 있어야 검사 ④를 지난다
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


# ── 검사 ⑦ 회사 자료 · 기밀 (2026-09-23) ─────────────────────────────────────
# 이 레포는 개인 계정 소유라 회사 자료는 원장에 들이지 않고 개수만 둔다(사람의 결정).
# 그 결정이 약속이 아니라 코드가 되게 하는 검사다.


def test_지금_원장의_자산은_전부_개인이라_7은_통과한다() -> None:
    from multica_quant_ops.tagging.models import affiliation_of
    from multica_quant_ops.tagging.registry import load_registry

    assets = load_registry(REPO_ROOT / "ops" / "ledgers" / "assets.jsonl")
    assert assets, "0건을 세고 통과하는 것이 가장 나쁜 실패 모양이다"
    assert {affiliation_of(a) for a in assets} == {"개인"}
    assert "⑦회사" not in _codes(verify(assets, _vocab()))


def test_회사_소속_자산이_들어오면_7이_막는다() -> None:
    biz = replace(_asset("x.md", meaning="뜻", sensitivity="비공개"), scope=Scope.BIZ)
    report = verify([biz], _vocab())
    assert "⑦회사" in _codes(report)


def test_사람이_회사로_뒤집은_자산도_7이_막는다() -> None:
    report = verify([_asset(meaning="뜻", sensitivity="비공개", affiliation="회사")], _vocab())
    assert "⑦회사" in _codes(report)


def test_기밀은_원장에_있으면_안_된다() -> None:
    report = verify([_asset(meaning="뜻", sensitivity="기밀")], _vocab())
    assert "⑦회사" in _codes(report)


def test_주인_모를_바깥_자산은_민감도가_있어야_한다() -> None:
    bare = replace(_asset("y.md", meaning="뜻"), scope=Scope.STREAM, locus=Locus.EXTERNAL)
    assert "⑦회사" in _codes(verify([bare], _vocab()))
    labelled = replace(_asset("y.md", meaning="뜻", sensitivity="비공개"),
                       scope=Scope.STREAM, locus=Locus.EXTERNAL)
    assert "⑦회사" not in _codes(verify([labelled], _vocab()))


def test_사람이_개인으로_뒤집으면_바깥_자산도_7을_지난다() -> None:
    mine = replace(_asset("z.md", meaning="뜻", affiliation="개인"),
                   scope=Scope.STREAM, locus=Locus.EXTERNAL)
    assert "⑦회사" not in _codes(verify([mine], _vocab()))


def test_7은_걸린_자산의_이름을_찍지_않는다() -> None:
    """이름 자체가 고객사일 수 있고, 이 출력은 CI 로그로 간다."""
    secret = replace(_asset("고객사이름_견적서.xlsx", meaning="뜻", sensitivity="비공개"), scope=Scope.BIZ)
    text = verify([secret], _vocab()).render()
    assert "⑦회사" in text and "고객사이름" not in text


def test_사전에_없는_소속은_1이_잡는다() -> None:
    assert "①어휘" in _codes(verify([_asset(meaning="뜻", affiliation="반반")], _vocab()))
