import json
import shutil
import subprocess
import sys
from pathlib import Path

from multica_quant_ops.tagging.cli import main
from multica_quant_ops.tagging.registry import load_registry

REPO_ROOT = Path(__file__).resolve().parents[1]


def _workspace(tmp_path: Path) -> Path:
    """레포의 원장만 옮겨 담은 작은 작업 공간. git을 부르지 않는 경로만 시험한다."""
    for relative in (
        "ops/ledgers/tag_vocab.json",
        "ops/ledgers/assets.jsonl",
        "ops/tag_floor.json",
    ):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / relative, target)
    return tmp_path


def _surveyed_workspace(tmp_path: Path) -> Path:
    """실물 원장에 「설명없음」 자산을 하나 더한 작업 공간 (실물에는 이제 없다)."""
    root = _workspace(tmp_path)
    ledger = root / "ops/ledgers/assets.jsonl"
    row = {
        "asset_id": "container:합성_설명없음.txt", "scope": "quant", "locus": "container", "kind": "doc",
        "guide": {"topics": ["설명없음"], "summary": "레포 어디에도 설명이 없다", "not": "읽던 층도 유실", "by": "조사"},
    }
    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return root


def _run(*argv: str) -> int:
    return main(list(argv))


def test_scan_without_write_leaves_the_registry_untouched(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    registry = root / "ops/ledgers/assets.jsonl"
    before = registry.read_bytes()

    assert _run("--root", str(REPO_ROOT), "scan", "--measured-on", "2026-09-18") == 0
    assert registry.read_bytes() == before


def test_scan_says_plainly_when_the_registry_is_already_current(  # type: ignore[no-untyped-def]
    tmp_path: Path, capsys
) -> None:
    """달라진 게 없으면 --write를 권하지 않는다 — 쓸 것이 없는데 권하면 소음이다.

    레포에 커밋된 원장을 그대로 쓰지 않고 **먼저 써서 최신으로 만든 뒤** 다시 훑는다.
    커밋된 원장에 기대면 레포 파일을 하나만 고쳐도 이 시험이 깨진다 — 실제로 그렇게 깨졌다.
    """
    registry = tmp_path / "assets.jsonl"
    _run("--root", str(REPO_ROOT), "--registry", str(registry), "scan",
         "--write", "--measured-on", "2026-09-21")
    capsys.readouterr()

    _run("--root", str(REPO_ROOT), "--registry", str(registry), "scan",
         "--measured-on", "2026-09-21")

    out = capsys.readouterr().out
    assert "자산" in out
    assert "같습니다" in out
    assert "--write" not in out


def test_scan_of_an_outside_locus_exits_two_and_says_where_to_go(capsys) -> None:  # type: ignore[no-untyped-def]
    """바깥 로커스는 `scan`이 통째로 쓰지 않는다 — 전수 등록이 함정이라서다.

    2026-09-21까지는 「아직 없다」고만 말했고 가리키는 곳이 소스 파일이었다. 지금은 갈 곳이
    생겼으니 **명령**을 가리킨다 — 점검이 끝나고 할 일이 있으면 그 일을 알려 주어야 한다.
    """
    code = _run("--root", str(REPO_ROOT), "scan", "--locus", "desk")

    assert code == 2
    assert "outside --source desk" in capsys.readouterr().err


def test_verify_passes_on_the_shipped_registry(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    """출고 원장 + 지금 레포 파일 → verify NG 0.

    원장 지문은 PR이 아니라 main의 재스캔 봇이 맞춘다(결정 13 · A안). 그래서 커밋된 원장을 그대로 재지 않고
    임시 복사본을 「스캔 → 씨앗 적용 → 스캔」한 뒤 잰다 — Verify tags의 임시 스캔 단계와 같은 순서다.
    새 파일의 의미 빈칸 · 어휘 · 누락은 여전히 여기서 잡힌다.
    """
    work = tmp_path / "assets.jsonl"
    shutil.copy(REPO_ROOT / "ops/ledgers/assets.jsonl", work)
    base = ("--root", str(REPO_ROOT), "--registry", str(work))

    assert _run(*base, "scan", "--write", "--measured-on", "2026-09-18") == 0
    seeded = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools/seed_asset_meanings.py"), "--root", str(REPO_ROOT),
         "--registry", str(work), "--write"],
        capture_output=True, text=True, check=False,
    )
    assert seeded.returncode == 0, seeded.stdout + seeded.stderr
    assert _run(*base, "scan", "--write", "--measured-on", "2026-09-18") == 0
    capsys.readouterr()

    code = _run(*base, "verify", "--measured-on", "2026-09-18")

    assert code == 0
    assert "NG 0" in capsys.readouterr().out


def test_verify_fails_and_exits_one_when_the_floor_is_not_met(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    """무음 실패 가드 — 스캐너가 덜 찾았는데 NG 0으로 통과하면 안 된다."""
    root = _workspace(tmp_path)
    (root / "ops/tag_floor.json").write_text('{"min_assets": 99999}', encoding="utf-8")

    code = _run("--root", str(root), "verify", "--locus", "none", "--measured-on", "2026-09-18")

    out = capsys.readouterr().out
    assert code == 1
    assert "min_assets" in out


def test_verify_survives_a_workspace_without_git(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    """git이 없으면 검사 ④⑤만 건너뛰고 나머지는 돈다 — 여기서 죽으면 CI 전체가 멈춘다."""
    root = _workspace(tmp_path)

    code = _run("--root", str(root), "verify", "--measured-on", "2026-09-18")

    captured = capsys.readouterr()
    assert code == 0
    assert "건너뜁니다" in captured.err
    assert "NG 0" in captured.out


def test_show_prints_all_three_blocks(capsys) -> None:  # type: ignore[no-untyped-def]
    code = _run("--root", str(REPO_ROOT), "show", "repo:ops/ledgers/terms.json")

    out = capsys.readouterr().out
    assert code == 0
    assert "[R]" in out and "[H]" in out
    assert "이름 사전" in out


def test_show_prints_the_evidence_behind_a_meaning(capsys) -> None:  # type: ignore[no-untyped-def]
    """근거를 같이 내지 않으면 「이 의미가 맞나」를 확인할 길이 없다."""
    _run("--root", str(REPO_ROOT), "show", "container:abb_ABBN_detail.json")

    out = capsys.readouterr().out
    assert "[H] 근거" in out
    assert "layer_graph.json" in out


def test_show_marks_an_asset_the_repo_never_explained(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    """「안 봤다」와 「보았는데 없더라」는 다르게 보여야 한다.

    실물 원장에는 2026-09-26부터 설명없음이 하나도 없다(마지막 셋을 사용자 결정으로 닫았다).
    그래서 합성 작업 공간에 설명없음 자산 하나를 두고 본다 — 행동은 그대로 지킨다.
    """
    root = _surveyed_workspace(tmp_path)
    _run("--root", str(root), "show", "container:합성_설명없음.txt")

    out = capsys.readouterr().out
    assert "설명없음" in out
    assert "조사한 것" in out


def test_show_accepts_a_glob(capsys) -> None:  # type: ignore[no-untyped-def]
    assert _run("--root", str(REPO_ROOT), "show", "repo:ops/ledgers/*", "--limit", "3") == 0
    assert "──" in capsys.readouterr().out


def test_show_of_an_unknown_asset_exits_one(capsys) -> None:  # type: ignore[no-untyped-def]
    assert _run("--root", str(REPO_ROOT), "show", "repo:없는파일.md") == 1
    assert "맞는 자산이 없습니다" in capsys.readouterr().err


def test_pending_separates_what_can_be_promoted_from_what_cannot(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    """「promote 하면 되는 것」과 「기억을 꺼내야 하는 것」을 섞어 내면 안 된다."""
    root = _surveyed_workspace(tmp_path)
    code = _run("--root", str(root), "pending")

    out = capsys.readouterr().out
    assert code == 0
    assert "레포가 답하지 못하는 것" in out
    assert "docs/TAG_QUESTIONS.md" in out, "어디를 볼지 알려 준다"
    assert "container:합성_설명없음.txt" in out


def test_pending_says_so_plainly_when_there_is_nothing(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    root = _workspace(tmp_path)
    (root / "ops/ledgers/assets.jsonl").write_text("", encoding="utf-8")

    assert _run("--root", str(root), "pending") == 0
    assert "검토 대기 없음" in capsys.readouterr().out


def test_explain_prints_the_definition_its_negation_and_the_source(capsys) -> None:  # type: ignore[no-untyped-def]
    code = _run("--root", str(REPO_ROOT), "explain", "자산라벨")

    out = capsys.readouterr().out
    assert code == 0
    assert "무엇이 아닌가" in out
    assert "XBRL" in out, "헷갈리는 짝을 같이 보여 준다"
    assert "tag_vocab.json" in out, "출처를 같이 낸다"


def test_explain_of_an_unknown_term_suggests_near_matches(capsys) -> None:  # type: ignore[no-untyped-def]
    assert _run("--root", str(REPO_ROOT), "explain", "태그") == 1
    assert "혹시 이것입니까" in capsys.readouterr().err


def test_show_marks_an_asset_whose_basename_is_ambiguous(capsys) -> None:  # type: ignore[no-untyped-def]
    assets = load_registry(REPO_ROOT / "ops/ledgers/assets.jsonl")
    ambiguous = [a for a in assets if a.rule.basename_ambiguous]
    assert ambiguous, "레포에 홑이름이 겹치는 파일이 실제로 있다"

    _run("--root", str(REPO_ROOT), "show", ambiguous[0].asset_id)

    assert "홑이름" in capsys.readouterr().out


def test_scan_names_what_differs_instead_of_just_saying_it_differs(  # type: ignore[no-untyped-def]
    tmp_path: Path, capsys
) -> None:
    """「달라집니다」만 말하고 끝내면 사람은 --write를 믿고 누를 수밖에 없다."""
    root = _workspace(tmp_path)
    registry = root / "ops/ledgers/assets.jsonl"
    rows = registry.read_text(encoding="utf-8").splitlines()
    first = json.loads(rows[0])
    first["rule"]["sha256"] = "0" * 64
    rows[0] = json.dumps(first, ensure_ascii=False)
    registry.write_text("\n".join(rows) + "\n", encoding="utf-8")

    _run("--root", str(REPO_ROOT), "--registry", str(registry), "scan", "--measured-on", "2026-09-21")

    out = capsys.readouterr().out
    assert "레지스트리와 다른 자산" in out
    assert first["asset_id"] in out
    assert "지문" in out, "왜 다른지까지 말해야 한다"
