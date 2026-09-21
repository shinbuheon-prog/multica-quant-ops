"""백업이 레포 쪽 수정을 덮지 않는지 검사한다.

★ 왜 이 시험이 있는가 (2026-09-21)
  `tools/ledger_backup.py --pull`은 기기 원본을 `ops/ledgers/` 위에 조건 없이
  복사해 왔다. 그런데 그 폴더에는 레포 쪽에서 고쳐 온 파일이 섞여 있다.
  2026-09-13 `bad4b04`에서 `온톨로지.md` 421줄(절 7개)이 그렇게 지워진 채 커밋됐고,
  커밋 메시지에도 실행 화면에도 그 사실이 없었다.

  「사람이 원문을 읽고 판단해 적은 것은 되살릴 방법이 없다」는 이유로 만든 도구가
  바로 그것을 지우고 있었다. 그래서 가드를 넣었고, 여기서 **실제 파일로** 확인한다.

★ 무엇을 증명하는가
  ① 평범한 주간 백업(기기만 바뀜)은 **막히지 않는다** — 이게 제일 중요하다.
     가드가 평범한 경우까지 막으면 도구를 못 쓰게 만드는 것이지 지키는 게 아니다.
  ② 레포 쪽 수정이 있으면 덮지 않는다 — 바이트로 확인한다
  ③ 둘 다 바뀌면 충돌로 보고 덮지 않는다
  ④ 거부해도 MANIFEST에서 행을 지우지 않고, 사유와 **레포 실물의 지문**을 적는다
  ⑤ `--force`는 덮는다
"""

import csv
import hashlib
import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location(
    "ledger_backup", REPO_ROOT / "tools" / "ledger_backup.py"
)
assert _spec and _spec.loader
lb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lb)

LEDGER_FILE = "온톨로지.md"
GRAPH = {"그래프": {"s1.py": {"reads": [LEDGER_FILE], "writes": ["out.csv"]}}}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build(tmp: Path, repo_text: str, desk_text: str, recorded_text: str) -> tuple[Path, Path]:
    """가짜 레포와 가짜 기기 폴더를 만든다. 직전 백업의 명세까지 흉내 낸다."""
    repo, desk = tmp / "repo", tmp / "desk"
    (repo / "ops" / "ledgers").mkdir(parents=True)
    (repo / "fundamentals_pipeline").mkdir(parents=True)
    (repo / "fundamentals_pipeline" / "s1.py").write_text("x", encoding="utf-8")
    desk.mkdir()
    (desk / "layer_graph.json").write_text(json.dumps(GRAPH), encoding="utf-8")
    (desk / LEDGER_FILE).write_text(desk_text, encoding="utf-8")
    (repo / "ops" / "ledgers" / LEDGER_FILE).write_text(repo_text, encoding="utf-8")

    recorded = hashlib.sha256(recorded_text.encode("utf-8")).hexdigest()
    path = repo / "ops" / "ledgers" / "MANIFEST.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=lb.COLS)
        writer.writeheader()
        writer.writerow(
            dict.fromkeys(lb.COLS, "")
            | {
                "file": LEDGER_FILE,
                "class": "고아입력",
                "sha256": recorded,
                "captured_at": "2026-09-18",
                "note": "사람·외부 소유. 지우면 되살릴 방법이 없다",
            }
        )
    return repo, desk


def _pull(tmp: Path, repo_text: str, desk_text: str, recorded_text: str, *, force: bool = False):
    repo, desk = _build(tmp, repo_text, desk_text, recorded_text)
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        lb.run(str(repo), [str(desk)], True, [str(desk)], force=force)
    dest = repo / "ops" / "ledgers" / LEDGER_FILE
    rows = list(
        csv.DictReader((repo / "ops" / "ledgers" / "MANIFEST.csv").open(encoding="utf-8", newline=""))
    )
    row = next(r for r in rows if r["file"] == LEDGER_FILE)
    return dest, row, buffer.getvalue()


def test_a_normal_weekly_backup_is_not_blocked(tmp_path: Path) -> None:
    """기기만 바뀐 평범한 경우 — 지금까지처럼 담는다."""
    dest, row, out = _pull(tmp_path, "v1", "v2", "v1")
    assert dest.read_text(encoding="utf-8") == "v2", "평범한 백업이 막혔다 — 가드가 과하다"
    assert "덮지 않은 파일" not in out
    assert row["sha256"] == _sha(dest)


def test_a_repo_side_edit_is_not_overwritten(tmp_path: Path) -> None:
    """레포 쪽에서 고쳤으면 덮지 않는다 — bad4b04가 일어난 자리다."""
    dest, _row, out = _pull(tmp_path, "내가 쓴 절", "v1", "v1")
    assert dest.read_text(encoding="utf-8") == "내가 쓴 절"
    assert "덮지 않은 파일" in out
    assert LEDGER_FILE in out
    assert "git diff" in out, "무엇이 다른지 보는 법을 알려 주지 않으면 사람이 확인할 수 없다"


def test_both_sides_changed_is_treated_as_a_conflict(tmp_path: Path) -> None:
    dest, row, _out = _pull(tmp_path, "내가 쓴 절", "기기가 쓴 절", "v1")
    assert dest.read_text(encoding="utf-8") == "내가 쓴 절"
    assert "병합" in row["note"], f"충돌 사유가 명세에 없다: {row['note']!r}"


def test_a_refused_row_stays_in_the_manifest_with_the_reason(tmp_path: Path) -> None:
    """행을 지우지 않는다 — 무엇을 안 담았는지가 기록이다.

    지문은 **레포에 지금 있는 바이트**의 것이어야 한다. 담지도 않은 기기 원본의
    지문을 적으면 다음 실행이 「레포 그대로」로 잘못 읽어 조용히 덮어 버린다.
    """
    dest, row, _ = _pull(tmp_path, "내가 쓴 절", "v1", "v1")
    assert row["file"] == LEDGER_FILE
    assert "덮지 않았다" in row["note"]
    assert row["sha256"] == _sha(dest)
    assert row["bytes"] == str(dest.stat().st_size)


def test_force_overwrites_and_says_so(tmp_path: Path) -> None:
    dest, _, out = _pull(tmp_path, "내가 쓴 절", "v1", "v1", force=True)
    assert dest.read_text(encoding="utf-8") == "v1"
    assert "--force" in out and "덮었습니다" in out


def test_check_warns_before_anything_is_written(tmp_path: Path) -> None:
    """쓰기 전에 보이는 것이 제일 낫다 — `--check`도 같은 판정을 내놓는다."""
    repo, desk = _build(tmp_path, "내가 쓴 절", "v1", "v1")
    dest = repo / "ops" / "ledgers" / LEDGER_FILE
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        lb.run(str(repo), [str(desk)], False, [str(desk)])
    assert "덮지 않은 파일" in buffer.getvalue()
    assert dest.read_text(encoding="utf-8") == "내가 쓴 절", "--check 가 썼다"
