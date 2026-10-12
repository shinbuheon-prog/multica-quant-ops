"""씨앗 도구 시험.

특히 하나를 지킨다 — **기계가 사람 라벨을 덮지 않는다.** 검사 ④-a는 *스캐너*가 H를 싣는지만
보므로 씨앗 도구는 거기 안 걸린다. 그 구멍을 여기서 막는다.
"""

import importlib.util
import json
from pathlib import Path

from multica_quant_ops.tagging.models import (
    Asset,
    GuideLabels,
    HumanLabels,
    Kind,
    Locus,
    Scope,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "seed_asset_meanings", REPO_ROOT / "tools" / "seed_asset_meanings.py"
)
assert _SPEC and _SPEC.loader
seed_tool = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(seed_tool)


def _asset(path: str, *, meaning: str = "") -> Asset:
    return Asset(
        asset_id=f"repo:{path}",
        scope=Scope.QUANT,
        locus=Locus.REPO,
        kind=Kind.DOC,
        human=HumanLabels(meaning=meaning),
        guide=GuideLabels(),
    )


def _row(name: str, block: str = "H", **extra: str) -> dict[str, str]:
    row = {
        "파일": name,
        "블록": block,
        "의미": "옮겨 적은 뜻",
        "아닌것": "이건 아니다",
        "소유자": "사람",
        "근거": "ops/ledgers/온톨로지.md#어딘가",
    }
    row.update(extra)
    return row


def _apply(assets: list[Asset], seed: list[dict[str, str]], **kw: object):  # type: ignore[no-untyped-def]
    return seed_tool.apply_seed(assets, seed, stamp="2026-09-18", **kw)  # type: ignore[arg-type]


def test_an_h_row_fills_the_human_block_with_its_evidence() -> None:
    merged, log = _apply([_asset("a.md")], [_row("a.md")])

    assert merged[0].human.meaning == "옮겨 적은 뜻"
    assert merged[0].human.not_ == "이건 아니다"
    assert merged[0].human.evidence == "ops/ledgers/온톨로지.md#어딘가"
    assert merged[0].human.authored_on == "2026-09-18"
    assert log["H로 적용"] == ["a.md"]


def test_an_existing_human_label_is_never_overwritten() -> None:
    """되살릴 수 없는 값을 기계가 덮는 것은 이 레포에서 가장 나쁜 실패다."""
    merged, log = _apply([_asset("a.md", meaning="사람이 적은 뜻")], [_row("a.md")])

    assert merged[0].human.meaning == "사람이 적은 뜻"
    assert log["이미 사람이 적음"] == ["a.md"]


def test_force_is_the_only_way_to_overwrite() -> None:
    merged, _ = _apply([_asset("a.md", meaning="옛 뜻")], [_row("a.md")], force=True)

    assert merged[0].human.meaning == "옮겨 적은 뜻"


def test_a_g_row_goes_to_the_guide_block_not_the_human_one() -> None:
    merged, log = _apply([_asset("a.md")], [_row("a.md", "G")])

    assert merged[0].human.is_empty(), "추론은 사람 라벨이 아니다"
    assert merged[0].guide.summary == "옮겨 적은 뜻"
    assert merged[0].guide.by == "추론"
    assert log["G로 제안"] == ["a.md"]


def test_a_no_description_row_records_that_the_repo_is_silent() -> None:
    """「안 봤다」와 「보았는데 없더라」는 다르다."""
    merged, log = _apply([_asset("a.md")], [_row("a.md", "설명없음")])

    assert merged[0].human.is_empty()
    assert merged[0].guide.topics == ("설명없음",)
    assert merged[0].guide.by == "조사"
    assert "설명이 없다" in merged[0].guide.summary
    assert log["설명없음 표시"] == ["a.md"]


def test_an_ambiguous_basename_applies_nowhere() -> None:
    """잘못된 파일에 의미를 붙이는 것이 안 붙이는 것보다 나쁘다."""
    assets = [_asset("one/a.md"), _asset("two/a.md")]
    merged, log = _apply(assets, [_row("a.md")])

    assert all(a.human.is_empty() for a in merged)
    assert log["홑이름 모호"] == ["a.md (2곳)"]


def test_an_explicit_path_resolves_an_ambiguous_basename() -> None:
    assets = [_asset("one/a.md"), _asset("two/a.md")]
    merged, log = _apply(assets, [_row("a.md", 경로="two/a.md")])

    by_id = {a.asset_id: a for a in merged}
    assert by_id["repo:two/a.md"].human.meaning == "옮겨 적은 뜻"
    assert by_id["repo:one/a.md"].human.is_empty()
    assert log["H로 적용"] == ["a.md"]


def test_an_explicit_path_that_matches_nothing_is_reported() -> None:
    merged, log = _apply([_asset("one/a.md")], [_row("a.md", 경로="three/a.md")])

    assert all(a.human.is_empty() for a in merged)
    assert log["경로 안 맞음"] == ["a.md → three/a.md"]


def test_a_name_missing_from_the_registry_is_reported_not_crashed() -> None:
    merged, log = _apply([_asset("a.md")], [_row("없는것.md")])

    assert merged == [_asset("a.md")]
    assert log["원장에 없음"] == ["없는것.md"]


def test_an_unknown_block_is_reported() -> None:
    _, log = _apply([_asset("a.md")], [_row("a.md", "이상한블록")])

    assert log["모르는 블록"] == ["a.md ('이상한블록')"]


def test_writing_h_clears_this_tools_own_earlier_guide() -> None:
    """한 자산이 「이건 이것이다」와 「설명이 없다」를 동시에 말하면 안 된다."""
    surveyed = _asset("a.md")
    surveyed = type(surveyed)(
        **{**surveyed.__dict__, "guide": GuideLabels(
            topics=("설명없음",), summary="레포 어디에도 설명이 없다", by="조사")}
    )

    merged, _ = _apply([surveyed], [_row("a.md")])

    assert merged[0].human.meaning == "옮겨 적은 뜻"
    assert merged[0].guide.is_empty(), "낡은 제안이 남으면 서로 모순된다"


def test_writing_h_leaves_a_guide_from_another_author_alone() -> None:
    """남이 붙인 가이드까지 지우면 그건 이 도구의 권한 밖이다."""
    other = _asset("a.md")
    other = type(other)(
        **{**other.__dict__, "guide": GuideLabels(summary="남이 붙인 제안", by="llm")}
    )

    merged, _ = _apply([other], [_row("a.md")])

    assert merged[0].human.meaning == "옮겨 적은 뜻"
    assert merged[0].guide.summary == "남이 붙인 제안"


def test_the_shipped_registry_never_holds_h_and_g_at_once() -> None:
    """실물 대조 — 실제로 이 모순이 났었다(2026-09-18)."""
    import json as _json

    registry = REPO_ROOT / "ops" / "ledgers" / "assets.jsonl"
    if not registry.exists():
        return

    both = []
    for line in registry.read_text(encoding="utf-8").splitlines():
        row = _json.loads(line)
        if row["human"]["meaning"].strip() and row["guide"]["summary"].strip():
            both.append(row["asset_id"])

    assert both == [], f"의미와 제안이 동시에 적힌 자산: {both}"


def _pattern(pattern: str, **extra: str) -> dict[str, str]:
    row = _row("", 경로패턴=pattern, 의미="수집 폴더의 뜻")
    del row["파일"]
    row.update(extra)
    return row


def test_a_path_pattern_labels_every_matching_asset() -> None:
    assets = [_asset("ops/ir/AAPL/2026-07-31_10-Q.txt.gz"), _asset("ops/ir/7203/2026-09-26_決算短信.txt.gz"),
              _asset("ops/ir/ir_index.csv")]
    merged, log = _apply(assets, [_pattern("ops/ir/*/*.txt.gz")])

    assert [a.human.meaning for a in merged] == ["수집 폴더의 뜻", "수집 폴더의 뜻", ""]
    assert len(log["H로 적용"]) == 2


def test_a_pattern_star_does_not_cross_folders() -> None:
    merged, log = _apply([_asset("ops/ir/AAPL/old/x.txt.gz")], [_pattern("ops/ir/*/*.txt.gz")])

    assert merged[0].human.meaning == ""
    assert log["패턴 안 맞음"] == ["ops/ir/*/*.txt.gz"]


def test_a_pattern_never_overwrites_a_human_label() -> None:
    merged, log = _apply([_asset("ops/ir/A/x.txt.gz", meaning="사람이 적음")], [_pattern("ops/ir/*/*.txt.gz")])

    assert merged[0].human.meaning == "사람이 적음"
    assert log["이미 사람이 적음"] == ["ops/ir/A/x.txt.gz"]


def test_an_individual_row_beats_a_pattern_even_under_force() -> None:
    assets = [_asset("ops/ir/A/x.txt.gz"), _asset("ops/ir/B/y.txt.gz")]
    seed = [_pattern("ops/ir/*/*.txt.gz"), _row("x.txt.gz", 의미="이 파일만의 뜻")]
    merged, _ = _apply(assets, seed, force=True)

    assert [a.human.meaning for a in merged] == ["이 파일만의 뜻", "수집 폴더의 뜻"]


def test_a_pattern_row_claiming_a_human_author_is_refused() -> None:
    merged, log = _apply([_asset("ops/ir/A/x.txt.gz")], [_pattern("ops/ir/*/*.txt.gz", 적은이="사람")])

    assert merged[0].human.meaning == ""
    assert log["적은이 거부"]


def test_applying_twice_changes_nothing_the_second_time() -> None:
    once, _ = _apply([_asset("a.md")], [_row("a.md")])
    twice, log = _apply(once, [_row("a.md")])

    assert twice == once
    assert log["이미 사람이 적음"] == ["a.md"]


def test_the_shipped_seed_covers_every_manifest_row() -> None:
    """실물 대조 — 씨앗 표가 대체불가 91개를 빠짐없이 덮는가."""
    import csv

    seed_path = REPO_ROOT / "ops" / "ledgers" / "asset_meanings.seed.json"
    manifest = REPO_ROOT / "ops" / "ledgers" / "MANIFEST.csv"
    if not seed_path.exists() or not manifest.exists():
        return

    # 경로 패턴 행은 홑이름이 없다 — 대장 대조는 개별 행만 본다
    #   폴더 단위 항목(MANIFEST의 file이 `detail_inputs/researched/X.json`처럼 경로)은 씨앗의 `경로`로 덮는다 — 2026-10-12
    seeded = {row["파일"] for row in seed_tool.load_seed(seed_path) if not row.get("경로패턴")}
    covered = seeded | {row["경로"] for row in seed_tool.load_seed(seed_path) if row.get("경로") and not row.get("경로패턴")}
    with manifest.open(encoding="utf-8", newline="") as handle:
        names = {row["file"] for row in csv.DictReader(handle)}

    assert names - covered == set(), "씨앗이 덮지 않는 대체불가 파일이 있다"

    # 씨앗이 대장보다 넓은 것은 괜찮다 — **원장이 아는 이름**이기만 하면.
    #
    # ★ 왜 이 단서가 붙었나 (2026-09-21)
    #   대장을 다시 찍으면 되살아난 층이 만드는 파일은 재생성가능이 되어 대장에서 빠진다.
    #   그때 `seeded - names == set()`을 그대로 두면 시험을 초록으로 만들려고 **씨앗에서
    #   그 행을 지워야 하는데, 거기엔 사람이 적은 의미가 들어 있다.** 되살릴 수 없는 값을
    #   시험 하나 때문에 지우는 것은 이 레포에서 가장 나쁜 실패다.
    #
    #   「레포에 파일로 있는가」로는 안 된다. score5_full.json처럼 실물은 컨테이너에만
    #   있었던 것이 섞여 있어서다. 물어야 할 것은 「이 시스템이 아는 이름인가」이고,
    #   그 답을 가진 것은 원장이다 — 사라진 자산도 tracked=false로 남겨 두기 때문이다.
    #
    #   오타 방지라는 원래 목적은 그대로다. 대장에도 원장에도 없는 이름은 실패한다.
    registry = REPO_ROOT / "ops" / "ledgers" / "assets.jsonl"
    known = {
        json.loads(line)["asset_id"].split(":", 1)[1].rsplit("/", 1)[-1]
        for line in registry.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    ghosts = sorted(seeded - names - known)
    assert not ghosts, (
        "대장에도 원장에도 없는 이름이 씨앗에 있습니다: "
        + ", ".join(ghosts)
        + " — 오타이거나, 어디에도 없는 파일의 행이 남은 것입니다."
    )


def test_every_shipped_seed_row_carries_evidence() -> None:
    """근거 없는 의미는 다음에 또 묻게 된다."""
    seed_path = REPO_ROOT / "ops" / "ledgers" / "asset_meanings.seed.json"
    if not seed_path.exists():
        return

    for row in seed_tool.load_seed(seed_path):
        name = row.get("파일") or row.get("경로패턴")
        assert row.get("근거", "").strip(), f"{name}: 근거가 비어 있다"
        if row.get("블록") in ("H", "G"):
            assert row.get("의미", "").strip(), f"{name}: 의미가 비어 있다"
            assert row.get("아닌것", "").strip(), f"{name}: 「무엇이 아닌가」가 비어 있다"


def test_the_shipped_seed_is_valid_json_with_its_rules_written_down() -> None:
    seed_path = REPO_ROOT / "ops" / "ledgers" / "asset_meanings.seed.json"
    if not seed_path.exists():
        return
    raw = json.loads(seed_path.read_text(encoding="utf-8"))

    assert raw["_규칙"], "이 표가 어떻게 만들어졌는지 적혀 있어야 한다"
    assert any("손으로 조립" in rule for rule in raw["_규칙"]), "기계 추출이 아님을 밝혀야 한다"
