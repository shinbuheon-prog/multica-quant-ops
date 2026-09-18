from dataclasses import replace
from pathlib import Path

import pytest

from multica_quant_ops.tagging.models import (
    Asset,
    GuideLabels,
    HumanLabels,
    Kind,
    Locus,
    RuleLabels,
    Scope,
)
from multica_quant_ops.tagging.registry import (
    RegistryFormatError,
    carry_forward,
    dumps_registry,
    load_registry,
    merge,
    save_registry,
)


def _asset(path: str, *, meaning: str = "", cls: str = "그래프밖", stamp: str = "2026-09-18") -> Asset:
    return Asset(
        asset_id=f"repo:{path}",
        scope=Scope.QUANT,
        locus=Locus.REPO,
        kind=Kind.DOC,
        rule=RuleLabels(cls=cls, tracked=True, measured_on=stamp),
        human=HumanLabels(meaning=meaning),
    )


def test_save_sorts_by_asset_id_and_ends_with_a_newline(tmp_path: Path) -> None:
    path = tmp_path / "assets.jsonl"

    save_registry(path, [_asset("z.md"), _asset("a.md")])

    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert [line.split('"')[3] for line in text.splitlines()] == ["repo:a.md", "repo:z.md"]


def test_round_trip_through_the_file_is_byte_stable(tmp_path: Path) -> None:
    path = tmp_path / "assets.jsonl"
    assets = [_asset("a.md", meaning="가"), _asset("b.md")]
    save_registry(path, assets)

    first = path.read_bytes()
    save_registry(path, load_registry(path))

    assert path.read_bytes() == first


def test_a_missing_file_is_not_an_error(tmp_path: Path) -> None:
    assert load_registry(tmp_path / "nope.jsonl") == []


def test_a_broken_line_names_the_line_number(tmp_path: Path) -> None:
    path = tmp_path / "assets.jsonl"
    path.write_text(dumps_registry([_asset("a.md")]) + "{없는 json\n", encoding="utf-8")

    with pytest.raises(RegistryFormatError, match=":2"):
        load_registry(path)


def test_a_duplicate_asset_id_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "assets.jsonl"
    path.write_text(dumps_registry([_asset("a.md")]) * 2, encoding="utf-8")

    with pytest.raises(RegistryFormatError, match="중복"):
        load_registry(path)


def test_merge_never_touches_the_human_block() -> None:
    existing = [_asset("a.md", meaning="사람이 적은 뜻")]
    scanned = [_asset("a.md", cls="고아입력")]

    merged = merge(existing, scanned)

    assert merged[0].human.meaning == "사람이 적은 뜻"
    assert merged[0].rule.cls == "고아입력"


def test_merge_replaces_the_rule_block_wholesale() -> None:
    stale = replace(
        _asset("a.md"),
        rule=RuleLabels(cls="생산자유실", producers=("gone.py",), tracked=True),
    )
    scanned = [_asset("a.md", cls="재생성가능")]

    merged = merge([stale], scanned)

    assert merged[0].rule.producers == ()


def test_a_vanished_asset_is_kept_but_marked_untracked() -> None:
    existing = [_asset("a.md", meaning="뜻"), _asset("gone.md", meaning="잃은 것")]

    merged = merge(existing, [_asset("a.md")])

    gone = next(asset for asset in merged if asset.asset_id == "repo:gone.md")
    assert gone.rule.tracked is False
    assert gone.human.meaning == "잃은 것"


def test_guide_is_frozen_unless_explicitly_asked() -> None:
    existing = [replace(_asset("a.md"), guide=GuideLabels(summary="예전 제안"))]
    scanned = [replace(_asset("a.md"), guide=GuideLabels(summary="새 제안"))]

    assert merge(existing, scanned)[0].guide.summary == "예전 제안"
    assert merge(existing, scanned, with_guide=True)[0].guide.summary == "새 제안"


def test_carry_forward_keeps_the_old_date_when_nothing_else_changed() -> None:
    previous = [_asset("a.md", stamp="2026-01-01")]
    scanned = [_asset("a.md", stamp="2099-12-31")]

    assert carry_forward(scanned, previous)[0].rule.measured_on == "2026-01-01"


def test_carry_forward_stamps_a_new_date_when_something_did_change() -> None:
    previous = [_asset("a.md", cls="그래프밖", stamp="2026-01-01")]
    scanned = [_asset("a.md", cls="고아입력", stamp="2099-12-31")]

    assert carry_forward(scanned, previous)[0].rule.measured_on == "2099-12-31"


def test_carry_forward_leaves_brand_new_assets_alone() -> None:
    assert carry_forward([_asset("new.md", stamp="2099-12-31")], [])[0].rule.measured_on == (
        "2099-12-31"
    )
