"""바깥 스캐너 — 묶음이 자산이 되는 자리.

성공 기준 ⑤(안 바뀐 재실행은 0줄 diff)·⑥(두 번 돌리면 같은 바이트)은 스키마를 넓힐 때도
지켜야 한다. `members`를 새로 넣으면서 기존 자산 449행이 한 글자도 안 바뀌는지를 여기서 잡는다.
"""

from pathlib import Path

import pytest

from multica_quant_ops.tagging.models import Kind, Locus, RuleLabels, Scope
from multica_quant_ops.tagging.registry import dumps_registry, load_registry
from multica_quant_ops.tagging.scanners.base import ScannerNotReady
from multica_quant_ops.tagging.scanners.imported import (
    ScanFormatError,
    assets_from_scan,
    group,
    load_scan,
)

REGISTRY = Path("ops/ledgers/assets.jsonl")


def _f(fid: str, title: str, modified: str, *, parent: str = "root", size: int = 1) -> dict:
    return {
        "id": fid,
        "title": title,
        "kind": "document",
        "bytes": size,
        "created": modified,
        "modified": modified,
        "parent": parent,
    }


FILES = [
    _f("a", "보고서_v1", "2026-09-01T00:00:00Z", size=10),
    _f("c", "보고서_v3", "2026-09-03T00:00:00Z", size=30),
    _f("b", "보고서_v2", "2026-09-02T00:00:00Z", size=20),
    _f("z", "따로_사는_것", "2026-09-01T00:00:00Z"),
]


def test_같은_것은_한_자산이_된다() -> None:
    assets = assets_from_scan(FILES, prefix="drive", measured_on="2026-09-21")
    ids = {a.asset_id for a in assets}
    assert ids == {"drive:보고서", "drive:따로_사는_것"}


def test_벌은_최신순이고_크기는_최신_것을_쓴다() -> None:
    """「어느 벌이 지금 것인가」를 새 필드 없이 답하게 하는 자리다."""
    assets = {a.asset_id: a for a in assets_from_scan(FILES, prefix="drive", measured_on="x")}
    보고서 = assets["drive:보고서"]
    assert 보고서.rule.members == ("c", "b", "a")
    assert 보고서.rule.size == 30


def test_같은_시각이면_id로_갈라_순서가_흔들리지_않는다() -> None:
    """재현성이 들어온 순서에 기대면 안 된다."""
    same = [
        _f("bbb", "같은것", "2026-09-01T00:00:00Z"),
        _f("aaa", "같은것", "2026-09-01T00:00:00Z"),
    ]
    first = assets_from_scan(same, prefix="drive", measured_on="x")[0]
    second = assets_from_scan(list(reversed(same)), prefix="drive", measured_on="x")[0]
    assert first.rule.members == second.rule.members


def test_폴더가_갈리면_같은_것이라_단정하지_않는다() -> None:
    split = [
        _f("a", "README.md", "2026-09-01T00:00:00Z", parent="folder1"),
        _f("b", "README.md", "2026-09-02T00:00:00Z", parent="folder2"),
    ]
    asset = assets_from_scan(split, prefix="drive", measured_on="x")[0]
    assert asset.rule.basename_ambiguous is True

    together = [_f("a", "README.md", "2026-09-01T00:00:00Z")]
    assert assets_from_scan(together, prefix="drive", measured_on="x")[0].rule.basename_ambiguous is False


def test_스캐너는_R만_만든다() -> None:
    """H도 G도 내지 않는다 — `base.py`가 적어 둔 경계의 실행 지점이다."""
    for asset in assets_from_scan(FILES, prefix="drive", measured_on="x"):
        assert asset.human.is_empty()
        assert asset.guide.is_empty()


def test_스코프는_미정이고_생존성은_미분류로_둔다() -> None:
    """모르면서 아는 척하지 않는다. 층 지도가 없는 자산에 「생산자유실」은 뜻이 없다."""
    asset = assets_from_scan(FILES, prefix="drive", measured_on="x")[0]
    assert asset.scope is Scope.UNKNOWN
    assert asset.locus is Locus.EXTERNAL
    assert asset.rule.cls == "미분류"
    assert asset.rule.producers == ()
    assert asset.rule.sha256 == ""


def test_형식은_제목의_확장자를_먼저_본다() -> None:
    """내보낸 kind는 `plain`으로 뭉개져 온다 — 제목이 더 정확하다."""
    rows = [{**_f("a", "x.py", "2026-09-01T00:00:00Z"), "kind": "plain"}]
    assert assets_from_scan(rows, prefix="drive", measured_on="x")[0].kind is Kind.CODE


def test_두_번_돌리면_같은_것이_나온다() -> None:
    a = assets_from_scan(FILES, prefix="drive", measured_on="2026-09-21")
    b = assets_from_scan(FILES, prefix="drive", measured_on="2026-09-21")
    assert [x.to_json() for x in a] == [x.to_json() for x in b]


def test_잰날만_바뀌면_나머지는_그대로다() -> None:
    a = assets_from_scan(FILES, prefix="drive", measured_on="2026-09-21")
    b = assets_from_scan(FILES, prefix="drive", measured_on="2026-12-25")
    for x, y in zip(a, b, strict=True):
        assert x.to_json() | {"rule": {}} == y.to_json() | {"rule": {}}
        assert x.rule.members == y.rule.members
        assert x.rule.measured_on != y.rule.measured_on


def test_members가_비면_키를_아예_안_쓴다() -> None:
    """기존 자산 449행을 바이트 그대로 두려는 것이다."""
    assert "members" not in RuleLabels().to_json()
    assert RuleLabels(members=("a",)).to_json()["members"] == ["a"]


def test_기존_레지스트리가_members_때문에_바뀌지_않는다() -> None:
    """스키마를 넓혔는데 원장이 통째로 diff가 나면 신호가 묻힌다."""
    if not REGISTRY.exists():
        pytest.skip("레지스트리가 없습니다")
    raw = REGISTRY.read_text(encoding="utf-8")
    assert dumps_registry(load_registry(REGISTRY)) == raw


def test_내보낸_것이_없으면_못한다고_말한다() -> None:
    """「할 수 없다」와 「안 했다」를 가른다."""
    with pytest.raises(ScannerNotReady):
        load_scan(Path("ops/ledgers/scans/없는파일.json"))


def test_형식이_틀리면_입력의_결함이라고_말한다(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"files": [{"id": "a"}]}', encoding="utf-8")
    with pytest.raises(ScanFormatError):
        load_scan(bad)


def test_묶음은_열쇠순_자산은_열쇠순으로_나온다() -> None:
    """정렬을 고정해 두지 않으면 같은 입력이 다른 순서로 나와 diff가 번진다."""
    keys = list(group(FILES))
    assert keys == sorted(keys)
