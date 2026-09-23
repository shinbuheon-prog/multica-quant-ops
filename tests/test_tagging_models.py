import json

import pytest

from multica_quant_ops.tagging.models import (
    Asset,
    AssetFormatError,
    GuideLabels,
    HumanLabels,
    Kind,
    Locus,
    RuleLabels,
    Scope,
)


def _asset() -> Asset:
    return Asset(
        asset_id="repo:ops/ledgers/terms.json",
        scope=Scope.QUANT,
        locus=Locus.REPO,
        kind=Kind.RECORD,
        rule=RuleLabels(
            cls="고아입력",
            producers=("s1_normalize.py",),
            consumers=("s2_factors.py",),
            size=42,
            sha256="abc",
            tracked=True,
            basename_ambiguous=True,
            measured_on="2026-09-18",
        ),
        human=HumanLabels(meaning="이름 사전", not_="산문이 아니다", owner="사람", terms=("티커",)),
        guide=GuideLabels(topics=("사전",), summary="제안", by="llm"),
    )


def test_round_trip_preserves_every_field() -> None:
    original = _asset()

    assert Asset.from_json(original.to_json()) == original


def test_key_order_is_fixed_and_asset_id_leads() -> None:
    keys = list(_asset().to_json())

    assert keys == ["asset_id", "scope", "locus", "kind", "rule", "human", "guide"]


def test_korean_is_not_escaped_in_the_ledger_line() -> None:
    line = json.dumps(_asset().to_json(), ensure_ascii=False)

    assert "이름 사전" in line
    assert "\\u" not in line


def test_a_meaning_with_a_newline_still_serialises_to_one_line() -> None:
    asset = Asset(
        asset_id="repo:a.md",
        scope=Scope.QUANT,
        locus=Locus.REPO,
        kind=Kind.DOC,
        human=HumanLabels(meaning="첫 줄\n둘째 줄"),
    )

    line = json.dumps(asset.to_json(), ensure_ascii=False)

    assert "\n" not in line
    assert Asset.from_json(json.loads(line)).human.meaning == "첫 줄\n둘째 줄"


def test_unknown_enum_value_is_rejected_by_name() -> None:
    payload = _asset().to_json()
    payload["kind"] = "스프레드시트"

    with pytest.raises(AssetFormatError, match="kind"):
        Asset.from_json(payload)


def test_missing_asset_id_is_rejected() -> None:
    payload = _asset().to_json()
    payload["asset_id"] = ""

    with pytest.raises(AssetFormatError, match="asset_id"):
        Asset.from_json(payload)


def test_a_block_that_is_not_an_object_is_rejected() -> None:
    payload = _asset().to_json()
    payload["human"] = ["의미"]

    with pytest.raises(AssetFormatError, match="human"):
        Asset.from_json(payload)


def test_path_strips_the_locus_prefix() -> None:
    assert _asset().path == "ops/ledgers/terms.json"


def test_empty_blocks_report_themselves_as_empty() -> None:
    assert HumanLabels().is_empty()
    assert GuideLabels().is_empty()
    assert not HumanLabels(meaning="x").is_empty()


def test_소속은_비면_줄에_안_쓰고_적으면_왕복한다() -> None:
    """기존 자산 줄을 바이트 그대로 두려고, 비어 있는 affiliation은 키째 안 쓴다."""
    from multica_quant_ops.tagging.models import HumanLabels

    assert "affiliation" not in HumanLabels(meaning="뜻").to_json()
    back = HumanLabels.from_json(HumanLabels(meaning="뜻", affiliation="회사").to_json())
    assert back.affiliation == "회사"


def test_소속은_scope에서_계산하고_사람이_뒤집는다() -> None:
    from dataclasses import replace as _replace

    from multica_quant_ops.tagging.models import (
        AFFILIATION_BY_SCOPE,
        Asset,
        HumanLabels,
        Kind,
        Locus,
        Scope,
        affiliation_of,
    )

    assert set(AFFILIATION_BY_SCOPE) == set(Scope), "scope가 늘면 소속 규칙도 정해야 한다"
    a = Asset(asset_id="repo:a", scope=Scope.QUANT, locus=Locus.REPO, kind=Kind.DOC)
    assert affiliation_of(a) == "개인"
    assert affiliation_of(_replace(a, scope=Scope.BIZ)) == "회사"
    assert affiliation_of(_replace(a, human=HumanLabels(affiliation="회사"))) == "회사"
