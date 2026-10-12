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
  ④ 거부하면 MANIFEST를 다시 쓰지 않는다 — 행과 **직전 기록의 지문이 그대로 남는다**
     (2026-10-12부터 하나라도 막히면 전부 멈추고 종료코드 2 — tests/test_ledger_guard.py)
  ⑤ `--force`는 덮는다
  ⑥ 거부한 **다음 실행도** 같은 이유로 거부한다 — 지문을 레포 사본 것으로 바꾸면 오래된 기기 파일이
     레포 수정을 덮어 버린다(2026-09-29 코드 읽기로 발견 · 이 시험이 고친 것을 지킨다)
  ⑦ 기기와 레포 내용이 **같으면** 기록이 낡았어도 조용히 통과하고 기록을 다시 맞춘다
"""

import csv
import hashlib
import importlib.util
import io
import json
import re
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
    assert "멈춥니다" not in out
    assert row["sha256"] == _sha(dest)


def test_a_repo_side_edit_is_not_overwritten(tmp_path: Path) -> None:
    """레포 쪽에서 고쳤으면 덮지 않는다 — bad4b04가 일어난 자리다."""
    dest, _row, out = _pull(tmp_path, "내가 쓴 절", "v1", "v1")
    assert dest.read_text(encoding="utf-8") == "내가 쓴 절"
    assert "멈춥니다" in out
    assert LEDGER_FILE in out
    assert "git diff" in out, "무엇이 다른지 보는 법을 알려 주지 않으면 사람이 확인할 수 없다"


def test_both_sides_changed_is_treated_as_a_conflict(tmp_path: Path) -> None:
    dest, _row, out = _pull(tmp_path, "내가 쓴 절", "기기가 쓴 절", "v1")
    assert dest.read_text(encoding="utf-8") == "내가 쓴 절"
    assert "병합" in out, f"충돌 사유가 화면에 없다: {out!r}"


def test_a_refused_row_stays_in_the_manifest_with_the_reason(tmp_path: Path) -> None:
    """행을 지우지 않는다 — 멈추면 MANIFEST를 아예 다시 쓰지 않으므로 직전 행이 그대로다.

    지문은 **직전 기록 그대로**여야 한다. 레포 사본의 지문을 적으면 다음 실행이 「레포 그대로 ·
    기기 바뀜」으로 읽어 오래된 기기 파일로 레포 수정을 덮는다(아래 두 번째 실행 시험).
    """
    _dest, row, _ = _pull(tmp_path, "내가 쓴 절", "v1", "v1")
    assert row["file"] == LEDGER_FILE
    assert row["sha256"] == hashlib.sha256(b"v1").hexdigest(), "거부한 행이 직전 기록의 지문을 잃었다"
    assert row["captured_at"] == "2026-09-18", "멈췄는데 MANIFEST를 다시 썼다"


def _run_again(repo: Path, desk: Path) -> str:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        lb.run(str(repo), [str(desk)], True, [str(desk)])
    return buffer.getvalue()


def test_a_second_run_after_a_refusal_still_refuses(tmp_path: Path) -> None:
    """거부 뒤 곧바로 다시 돌려도 레포 수정을 덮지 않는다 — 옛 코드는 여기서 덮었다."""
    repo, desk = _build(tmp_path, "내가 쓴 절", "v1", "v1")
    dest = repo / "ops" / "ledgers" / LEDGER_FILE
    first = _run_again(repo, desk)
    assert "멈춥니다" in first
    second = _run_again(repo, desk)
    assert dest.read_text(encoding="utf-8") == "내가 쓴 절", "두 번째 실행이 레포 수정을 덮었다"
    assert "멈춥니다" in second
    third = _run_again(repo, desk)
    assert dest.read_text(encoding="utf-8") == "내가 쓴 절", "세 번째 실행이 레포 수정을 덮었다"
    assert "멈춥니다" in third


def test_a_conflict_also_survives_repeated_runs(tmp_path: Path) -> None:
    repo, desk = _build(tmp_path, "내가 쓴 절", "기기가 쓴 절", "v1")
    dest = repo / "ops" / "ledgers" / LEDGER_FILE
    _run_again(repo, desk)
    second = _run_again(repo, desk)
    assert dest.read_text(encoding="utf-8") == "내가 쓴 절"
    assert "멈춥니다" in second


def test_identical_content_with_a_stale_record_passes_quietly(tmp_path: Path) -> None:
    """기기와 레포 내용이 같으면 기록이 낡았어도 경고하지 않고, 기록을 지금 지문으로 다시 맞춘다."""
    repo, desk = _build(tmp_path, "같은 내용", "같은 내용", "옛 기록")
    dest = repo / "ops" / "ledgers" / LEDGER_FILE
    first = _run_again(repo, desk)
    assert "멈춥니다" not in first, "내용이 같은데 충돌로 거부했다"
    assert dest.read_text(encoding="utf-8") == "같은 내용"
    rows = list(csv.DictReader((repo / "ops" / "ledgers" / "MANIFEST.csv").open(encoding="utf-8", newline="")))
    row = next(r for r in rows if r["file"] == LEDGER_FILE)
    assert row["sha256"] == _sha(dest), "기록이 지금 지문으로 다시 맞춰지지 않았다"
    # 다시 맞춘 뒤에는 기기만 바뀐 평범한 백업이 그대로 통한다
    (desk / LEDGER_FILE).write_text("기기가 새로 쓴 것", encoding="utf-8")
    _run_again(repo, desk)
    assert dest.read_text(encoding="utf-8") == "기기가 새로 쓴 것"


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
    assert "멈춥니다" in buffer.getvalue()
    assert dest.read_text(encoding="utf-8") == "내가 쓴 절", "--check 가 썼다"


# ── 사람 소유 목록이 조용히 빠지지 않게 (2026-09-21 사고에서 나온 것) ──────────
#
# 분류(cls)는 「만드는 스크립트가 있는가」를 묻는데, 백업이 물어야 하는 것은
# 「잃으면 되찾을 수 있는가」다. main이 채점 드라이버 8벌을 복구하자
# judgment_scores.csv가 생산자유실 → 재생성가능으로 바뀌어 MANIFEST에서 **조용히
# 빠졌다.** 예고돼 있던 일인데(3ed551f) 아무 검사도 그걸 막지 않았다.
#
# 그래서 CLAUDE.md의 「사람 소유 파일은 덮어쓰지 않는다」 줄과 ALWAYS를 맞댄다.
# 한 줄에 모아 둔 목록을 읽는 자세는 ops/ledgers/README.md의 원본 목록과 같다 —
# 문장 안에 흩어 두면 뽑는 쪽이 옆 문단까지 긁어 온다.

HUMAN_OWNED_LINE = "사람 소유 파일은 덮어쓰지 않는다"


def _claude_md_human_owned() -> set[str]:
    """CLAUDE.md의 그 한 줄에서 백틱 이름을 긁는다."""
    for line in (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines():
        if HUMAN_OWNED_LINE in line:
            return set(re.findall(r"`([^`]+)`", line))
    raise AssertionError(f"CLAUDE.md에 「{HUMAN_OWNED_LINE}」 줄이 없습니다")


def test_claude_md의_사람_소유_목록과_ALWAYS가_같다() -> None:
    """★ 두 대장이 갈라지면 여기서 깨진다.

    sla.json↔코드 상수(독립검증 ⑱)·terms.json↔decision_roles.json(검사 ⑳)과 같은 방식.
    한쪽만 고치면 조용히 어긋나고, 어긋난 쪽이 백업이면 사람이 적은 글이 사라진다.
    """
    선언 = _claude_md_human_owned()
    코드 = set(lb.ALWAYS)

    assert 선언 <= 코드, (
        f"CLAUDE.md가 보호하라는데 ALWAYS에 없습니다: {sorted(선언 - 코드)}\n"
        "분류가 「재생성가능」이 되는 순간 MANIFEST에서 조용히 빠집니다."
    )


def test_judgment_scores가_재생성가능이어도_담긴다() -> None:
    """★ 2026-09-21에 실제로 빠졌던 그 경우를 값으로 고정한다."""
    table = {
        "judgment_scores.csv": {
            "cls": "재생성가능",
            "reads": [],
            "producers": ["score8_full.py"],
            "producers_alive": ["score8_full.py"],
        },
        "그냥재생성본.csv": {
            "cls": "재생성가능",
            "reads": [],
            "producers": ["s1.py"],
            "producers_alive": ["s1.py"],
        },
    }

    out = lb.irreplaceable(table)

    assert "judgment_scores.csv" in out, "사람이 적은 점수는 재생성가능이어도 담는다"
    assert out["judgment_scores.csv"]["cls"] == "재생성가능·반드시"
    assert out["judgment_scores.csv"]["always"], "왜 담는지가 비어 있으면 다음 사람이 지운다"
    assert "그냥재생성본.csv" not in out, "진짜 재생성가능은 담지 않는다 — 검사가 늘 참이면 안 된다"


def test_ALWAYS의_모든_항목에_이유가_적혀_있다() -> None:
    """이유 없는 예외는 다음 사람이 「왜 있지」 하고 지운다."""
    빈것 = sorted(f for f, why in lb.ALWAYS.items() if not str(why).strip())

    assert not 빈것, f"이유가 비어 있는 항목: {빈것}"


def test_레포에_없는_보호_파일은_조용히_지나간다() -> None:
    """feedback_log.csv·watchlist_priceonly.csv는 지금 레포에 없다.

    없는 것을 만들어 내는 장치가 아니라, **있는데 빠지는 것**을 막는 장치다.
    """
    out = lb.irreplaceable({})

    assert out == {}, "표에 없는 파일을 ALWAYS가 만들어 내면 안 된다"


# ── 폴더 단위 항목 TREES · score_history.csv (2026-10-12 NG 입력 회수) ─────────────────
def _run_tree(tmp_path, desk_text, repo_text=None, recorded_sha=None):
    """06/detail_inputs/researched/X.json 한 개짜리 작업장에서 run(--pull)을 돌린다 → (종료코드, repo 경로)."""
    desk = tmp_path / "desk"
    led = desk / "06"
    (led / "detail_inputs" / "researched").mkdir(parents=True)
    (desk / "layer_graph.json").write_text(json.dumps({"그래프": {}}), encoding="utf-8")
    (led / "detail_inputs" / "researched" / "X.json").write_text(desk_text, encoding="utf-8")
    repo = tmp_path / "repo"
    (repo / "ops" / "ledgers").mkdir(parents=True)
    if repo_text is not None:
        d = repo / "ops" / "detail_inputs" / "researched"
        d.mkdir(parents=True)
        (d / "X.json").write_text(repo_text, encoding="utf-8")
    if recorded_sha:
        with (repo / "ops" / "ledgers" / "MANIFEST.csv").open("w", encoding="utf-8", newline="") as fo:
            w = csv.DictWriter(fo, fieldnames=lb.COLS)
            w.writeheader()
            w.writerow({**dict.fromkeys(lb.COLS, ""), "file": "detail_inputs/researched/X.json", "sha256": recorded_sha})
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = lb.run(str(repo), [str(desk)], True, [str(led)])
    return rc, repo


def test_폴더_단위_항목은_레포_폴더로_담기고_명세에_상대_경로가_적힌다(tmp_path) -> None:
    rc, repo = _run_tree(tmp_path, '{"a": 1}')
    assert rc == 0
    assert (repo / "ops/detail_inputs/researched/X.json").read_text(encoding="utf-8") == '{"a": 1}'
    rows = list(csv.DictReader((repo / "ops/ledgers/MANIFEST.csv").open(encoding="utf-8", newline="")))
    row = next(r for r in rows if r["file"] == "detail_inputs/researched/X.json")
    assert row["sha256"] == hashlib.sha256(b'{"a": 1}').hexdigest()


def test_폴더_단위_항목도_레포_쪽_수정은_덮지_않고_멈춘다(tmp_path) -> None:
    recorded = hashlib.sha256(b"old").hexdigest()
    # 마지막 백업이 담은 건 "old", 지금 레포 사본은 "repo edit", 06은 "old" 그대로 → 레포만 바뀜
    rc, repo = _run_tree(tmp_path, "old", repo_text="repo edit", recorded_sha=recorded)
    assert rc == 2
    assert (repo / "ops/detail_inputs/researched/X.json").read_text(encoding="utf-8") == "repo edit"


def test_score_history가_ALWAYS에_있다() -> None:
    assert "score_history.csv" in lb.ALWAYS
