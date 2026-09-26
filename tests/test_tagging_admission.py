"""선별 등록 — 「고르는 자리」가 실제로 거부하는지 센다.

`--admit-top N`은 「많은 벌 순」이라는 기계의 기준이다. 사람의 판단이 아니다.
여기서 지키려는 것은 **반쯤 고른 상태로는 안 들인다**는 한 줄이다.
"""

import json
import shutil
from pathlib import Path

import pytest

from multica_quant_ops.tagging import admission
from multica_quant_ops.tagging.cli import main
from multica_quant_ops.tagging.registry import load_registry

REPO_ROOT = Path(__file__).resolve().parents[1]
PROPOSAL = Path("ops/ledgers/scans/drive.등록제안.json")


def _workspace(tmp_path: Path) -> Path:
    for relative in (
        "ops/ledgers/tag_vocab.json",
        "ops/ledgers/assets.jsonl",
        "ops/tag_floor.json",
        "ops/ledgers/scans/drive.json",
    ):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / relative, target)
    return tmp_path


def _rows(**over: object) -> list[dict[str, object]]:
    base: list[dict[str, object]] = [
        {"id": "drive:가", "벌": 3, "최신": "2026-09-01T00:00", "바이트": 10,
         "부모가_여럿인가": False, "들인다": True, "왜": "핵심"},
        {"id": "drive:나", "벌": 2, "최신": "2026-09-02T00:00", "바이트": 20,
         "부모가_여럿인가": False, "들인다": False, "왜": "낡음"},
        {"id": "drive:다", "벌": 1, "최신": "2026-09-03T00:00", "바이트": 30,
         "부모가_여럿인가": False, "들인다": None, "왜": ""},
    ]
    for row in base:
        row.update(over)
    return base


def _write(path: Path, rows: list[dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({**admission.HEADER, "묶음": rows}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return path


# ── 고르기 자체 ──────────────────────────────────────────────────────────


def test_null이_남으면_거부하고_몇_개_남았는지_말한다() -> None:
    with pytest.raises(admission.AdmissionPending) as caught:
        admission.chosen(_rows())
    assert caught.value.remaining == 1
    assert caught.value.total == 3
    assert "1개" in str(caught.value)


def test_전부_답하면_true인_것만_들어간다() -> None:
    rows = _rows()
    rows[2]["들인다"] = False
    assert admission.chosen(rows) == {"drive:가"}


def test_전부_false여도_거부하지_않는다() -> None:
    """「하나도 안 들인다」는 **답이다.** 답을 거부하면 사람이 도구를 안 쓴다."""
    assert admission.chosen(_rows(들인다=False)) == set()


def test_들인다에_다른_값이_오면_무엇이_틀렸는지_말한다(tmp_path: Path) -> None:
    path = _write(tmp_path / "p.json", _rows(들인다="예"))
    with pytest.raises(admission.ProposalFormatError) as caught:
        admission.load(path)
    assert "true·false·null" in str(caught.value)


def test_칸이_빠지면_어느_줄의_어느_칸인지_말한다(tmp_path: Path) -> None:
    rows = _rows()
    del rows[1]["왜"]
    path = _write(tmp_path / "p.json", rows)
    with pytest.raises(admission.ProposalFormatError) as caught:
        admission.load(path)
    assert "1번째" in str(caught.value)
    assert "왜" in str(caught.value)


def test_묶음_배열이_없으면_결함으로_말한다(tmp_path: Path) -> None:
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"_설명": "빈 것"}), encoding="utf-8")
    with pytest.raises(admission.ProposalFormatError):
        admission.load(path)


# ── 굽기 ────────────────────────────────────────────────────────────────


def test_다시_구우면_사람이_적은_답이_옮겨진다(tmp_path: Path) -> None:
    """이게 없으면 스캔을 다시 낼 때마다 사람의 답이 지워지고, 그 도구는 곧 안 쓰인다."""
    root = _workspace(tmp_path)
    out = root / PROPOSAL

    assert main(["--root", str(root), "outside", "--source", "drive",
                 "--propose", str(PROPOSAL), "--measured-on", "2026-09-21"]) == 0
    rows = admission.load(out)
    first_id = str(rows[0]["id"])
    rows[0]["들인다"] = True
    rows[0]["왜"] = "사람이 적은 이유"
    _write(out, rows)  # type: ignore[arg-type]

    assert main(["--root", str(root), "outside", "--source", "drive",
                 "--propose", str(PROPOSAL), "--measured-on", "2026-09-21"]) == 0

    again = {str(r["id"]): r for r in admission.load(out)}
    assert again[first_id]["들인다"] is True
    assert again[first_id]["왜"] == "사람이 적은 이유"
    assert sum(1 for r in again.values() if r["들인다"] is not None) == 1


def test_두_번_구우면_바이트가_같다(tmp_path: Path) -> None:
    """순서가 안 고정되면 매 실행 diff가 난다 — 성공 기준 ⑤(0줄 diff)·⑥(재현성)."""
    root = _workspace(tmp_path)
    out = root / PROPOSAL
    argv = ["--root", str(root), "outside", "--source", "drive",
            "--propose", str(PROPOSAL), "--measured-on", "2026-09-21"]

    main(argv)
    once = out.read_bytes()
    main(argv)

    assert out.read_bytes() == once


def test_많은_벌_순으로_굽는다(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    main(["--root", str(root), "outside", "--source", "drive",
          "--propose", str(PROPOSAL), "--measured-on", "2026-09-21"])

    counts = [int(str(r["벌"])) for r in admission.load(root / PROPOSAL)]
    assert counts == sorted(counts, reverse=True)


# ── 명령줄 ──────────────────────────────────────────────────────────────


def test_admit_from은_null이_남으면_아무것도_안_쓴다(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    root = _workspace(tmp_path)
    registry = root / "ops/ledgers/assets.jsonl"
    main(["--root", str(root), "outside", "--source", "drive",
          "--propose", str(PROPOSAL), "--measured-on", "2026-09-21"])
    before = registry.read_bytes()
    capsys.readouterr()

    code = main(["--root", str(root), "outside", "--source", "drive",
                 "--admit-from", str(PROPOSAL), "--write", "--measured-on", "2026-09-21"])

    err = capsys.readouterr().err
    assert code == 1
    assert "거부" in err
    assert "63개" in err  # 실물 drive.json 묶음 수 — 09-26 회사 묶음 4개를 떨궈 67 → 63
    assert registry.read_bytes() == before


def test_admit_from은_true인_것만_등록한다(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    registry = root / "ops/ledgers/assets.jsonl"
    before = {a.asset_id for a in load_registry(registry)}
    main(["--root", str(root), "outside", "--source", "drive",
          "--propose", str(PROPOSAL), "--measured-on", "2026-09-21"])

    rows = admission.load(root / PROPOSAL)
    for i, row in enumerate(rows):
        row["들인다"] = i < 2
        row["왜"] = "시험"
    _write(root / PROPOSAL, rows)  # type: ignore[arg-type]
    want = {str(r["id"]) for r in rows[:2]}

    code = main(["--root", str(root), "outside", "--source", "drive",
                 "--admit-from", str(PROPOSAL), "--write", "--measured-on", "2026-09-21"])

    assert code == 0
    after = {a.asset_id for a in load_registry(registry)}
    assert after - before == want


def test_write_없이는_고른_것도_안_쓴다(tmp_path: Path) -> None:
    """`--write`가 없으면 아무것도 안 쓴다 — 이 명령줄 전체의 자세다."""
    root = _workspace(tmp_path)
    registry = root / "ops/ledgers/assets.jsonl"
    main(["--root", str(root), "outside", "--source", "drive",
          "--propose", str(PROPOSAL), "--measured-on", "2026-09-21"])
    rows = admission.load(root / PROPOSAL)
    for row in rows:
        row["들인다"] = True
    _write(root / PROPOSAL, rows)  # type: ignore[arg-type]
    before = registry.read_bytes()

    assert main(["--root", str(root), "outside", "--source", "drive",
                 "--admit-from", str(PROPOSAL), "--measured-on", "2026-09-21"]) == 0
    assert registry.read_bytes() == before


# ── 고객 자료가 새지 않는가 ────────────────────────────────────────────


def test_레포에_구워진_제안에_고객자료가_없다() -> None:
    """`drive_scan_import.py`가 두 겹으로 떨궜다. 그게 **여기까지** 유효한지 다시 센다.

    이름을 적지 않고 **모양**으로 막는다 — 이름을 적으면 그것이 곧 유출이다.
    """
    import re

    text = (REPO_ROOT / PROPOSAL).read_text(encoding="utf-8")
    for label, pattern in (
        ("메일", r"[\w.+-]+@[\w-]+\.[\w.]+"),
        ("전화", r"0\d{1,2}[-. ]?\d{3,4}[-. ]?\d{4}"),
        ("법인표기", r"㈜|주식회사|株式会社"),
    ):
        assert not re.findall(pattern, text), f"{label} 모양이 제안에 있습니다"


def test_레포에_구워진_제안이_아직_전부_미답이다() -> None:
    """사람이 고르기 전에 제가 대신 고르지 않았는지 봅니다.

    사람이 답을 적기 시작하면 이 시험을 지우십시오 — **그때가 이 시험의 수명 끝**입니다.
    """
    rows = admission.load(REPO_ROOT / PROPOSAL)
    assert rows, "제안이 비어 있습니다"
    assert all(r["들인다"] is None for r in rows)
