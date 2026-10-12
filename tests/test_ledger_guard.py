"""백업 덮어쓰기 가드 — 「나중에 쓴 쪽이 앞 변경을 덮는」 사고를 멈춘다 (2026-10-12).

★ 왜 이 시험이 있는가
  09-13 온톨로지 421줄(09-18 426줄로 다시 셈) · 09-21 루틴 · 09-26 결함 대장 13건이 같은 모양이었다 —
  레포에서 고친 사본을 기기 원본이 다음 백업에서 덮었다. 판정은 있었지만 거부해도 나머지를
  복사하고 종료코드 0이라 화면에서 묻혔다. 이제 하나라도 막히면 **전부 멈추고 종료코드 2**.

★ 무엇을 증명하는가
  ① 판정 네 경우 — 같음 · 레포만 바뀜 · 원본만 바뀜 · 둘 다 바뀜 (순수 함수와 실제 파일 둘 다)
  ② 멈추면 다른 파일도 복사하지 않고 MANIFEST도 그대로다 — 일부만 담으면 지문이 어긋난다
  ③ 중단 화면에 경로와 `git diff --no-index 원본 사본`이 찍힌다
  ④ MANIFEST에 원본 수정시각(src_mtime, Asia/Seoul)과 sha256이 같이 남는다
  ⑤ ps1이 이 모듈(ledger_backup.py → ledger_guard.py)을 부르고 -Force·종료코드 2를 잇는다
"""

import csv
import hashlib
import importlib.util
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load("ledger_guard")
lb = _load("ledger_backup")

A, B, C = "a" * 64, "b" * 64, "c" * 64


# ── ① 판정 네 경우 (순수 함수) ────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("label", "recorded", "repo", "src", "expected", "halts"),
    [
        ("같음", A, A, A, guard.SAME, False),
        ("레포만 바뀜", A, B, A, guard.REPO_EDITED, True),
        ("원본만 바뀜", A, A, B, guard.COPY, False),
        ("둘 다 바뀜", A, B, C, guard.CONFLICT, True),
    ],
)
def test_네_경우(label, recorded, repo, src, expected, halts) -> None:
    v = guard.overwrite_verdict(recorded, repo, src)
    assert v == expected, label
    assert guard.must_halt([v]) is halts, label
    assert guard.must_halt([v], force=True) is False, "--force 는 멈추지 않는다"


def test_원본과_사본이_같으면_기록이_낡아도_통과() -> None:
    assert guard.overwrite_verdict(A, B, B) == guard.SAME


def test_기록이_없으면_판정하지_않는다() -> None:
    assert guard.overwrite_verdict("", B, C) == guard.UNKNOWN
    assert guard.overwrite_verdict(A, "", C) == guard.UNKNOWN
    assert guard.must_halt([guard.UNKNOWN]) is False


def test_ledger_backup은_같은_판정을_쓴다() -> None:
    """두 벌이 아니라 한 벌 — sync_repo_copies.py가 부르는 별칭도 여기를 가리킨다."""
    assert lb.overwrite_verdict is guard.overwrite_verdict or lb.overwrite_verdict(A, B, A) == guard.REPO_EDITED
    assert (lb.KEEP_REPO_EDITED, lb.KEEP_CONFLICT, lb.KEEP_COPY) == (guard.REPO_EDITED, guard.CONFLICT, guard.COPY)


# ── 실제 파일로 ───────────────────────────────────────────────────────────────
FILES = ("온톨로지.md", "routines.json")
GRAPH = {"그래프": {"s1.py": {"reads": list(FILES), "writes": ["out.csv"]}}}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _build(tmp: Path, cases: dict[str, tuple[str, str, str]]) -> tuple[Path, Path]:
    """cases: 파일 → (MANIFEST 기록 내용, 레포 사본 내용, 기기 원본 내용)"""
    repo, desk = tmp / "repo", tmp / "desk"
    (repo / "ops" / "ledgers").mkdir(parents=True)
    (repo / "fundamentals_pipeline").mkdir(parents=True)
    (repo / "fundamentals_pipeline" / "s1.py").write_text("x", encoding="utf-8")
    desk.mkdir()
    (desk / "layer_graph.json").write_text(json.dumps(GRAPH), encoding="utf-8")
    rows = []
    for name, (recorded, repo_text, desk_text) in cases.items():
        (desk / name).write_text(desk_text, encoding="utf-8")
        (repo / "ops" / "ledgers" / name).write_text(repo_text, encoding="utf-8")
        rows.append(dict.fromkeys(lb.COLS, "") | {"file": name, "class": "고아입력",
                                                  "sha256": _sha(recorded), "captured_at": "2026-09-18"})
    with (repo / "ops" / "ledgers" / "MANIFEST.csv").open("w", encoding="utf-8", newline="") as h:
        w = csv.DictWriter(h, fieldnames=lb.COLS)
        w.writeheader()
        w.writerows(rows)
    return repo, desk


def _run(repo: Path, desk: Path, *, force: bool = False) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = lb.run(str(repo), [str(desk)], True, [str(desk)], force=force)
    return rc, buf.getvalue()


def _copy(repo: Path, name: str) -> str:
    return (repo / "ops" / "ledgers" / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("label", "case", "rc_expected", "repo_after"),
    [
        ("같음", ("v1", "v1", "v1"), 0, "v1"),
        ("레포만 바뀜", ("v1", "레포에서 쓴 절", "v1"), 2, "레포에서 쓴 절"),
        ("원본만 바뀜", ("v1", "v1", "v2"), 0, "v2"),
        ("둘 다 바뀜", ("v1", "레포에서 쓴 절", "기기에서 쓴 절"), 2, "레포에서 쓴 절"),
    ],
)
def test_네_경우_실제_파일(tmp_path: Path, label, case, rc_expected, repo_after) -> None:
    repo, desk = _build(tmp_path, {FILES[0]: case})
    rc, _ = _run(repo, desk)
    assert rc == rc_expected, label
    assert _copy(repo, FILES[0]) == repo_after, label


def test_하나라도_막히면_다른_파일도_복사하지_않고_MANIFEST도_그대로(tmp_path: Path) -> None:
    repo, desk = _build(tmp_path, {
        FILES[0]: ("v1", "레포에서 쓴 절", "v1"),   # 막힌다
        FILES[1]: ("v1", "v1", "v2"),               # 평소라면 담는다
    })
    manifest = repo / "ops" / "ledgers" / "MANIFEST.csv"
    before = manifest.read_bytes()
    rc, out = _run(repo, desk)
    assert rc == guard.EXIT_HALT == 2
    assert _copy(repo, FILES[1]) == "v1", "멈췄는데 다른 파일을 복사했다"
    assert manifest.read_bytes() == before, "멈췄는데 MANIFEST를 다시 썼다"
    # ③ 경로와 비교 명령
    assert f"ops/ledgers/{FILES[0]}" in out
    assert str(desk / FILES[0]) in out
    assert f'git diff --no-index "{desk / FILES[0]}" "ops/ledgers/{FILES[0]}"' in out
    assert FILES[1] not in out.split("사람이 할 일")[0], "막히지 않은 파일까지 중단 사유로 찍었다"


def test_사람이_원본에_옮기면_다시_실행이_통과한다(tmp_path: Path) -> None:
    """가이드 3줄의 흐름 — 레포 줄을 원본에 옮기고 다시 돌리면 멈추지 않는다."""
    repo, desk = _build(tmp_path, {FILES[0]: ("v1", "v1\n레포에서 쓴 절", "v1")})
    assert _run(repo, desk)[0] == 2
    (desk / FILES[0]).write_text("v1\n레포에서 쓴 절", encoding="utf-8")
    rc, _ = _run(repo, desk)
    assert rc == 0
    assert _copy(repo, FILES[0]) == "v1\n레포에서 쓴 절"


def test_force는_덮고_무엇을_버렸는지_찍는다(tmp_path: Path) -> None:
    repo, desk = _build(tmp_path, {FILES[0]: ("v1", "레포에서 쓴 절", "v1")})
    rc, out = _run(repo, desk, force=True)
    assert rc == 0
    assert _copy(repo, FILES[0]) == "v1"
    assert "덮었습니다" in out and FILES[0] in out


def test_MANIFEST에_원본_수정시각과_지문이_남는다(tmp_path: Path) -> None:
    repo, desk = _build(tmp_path, {FILES[0]: ("v1", "v1", "v2")})
    stamp = 1760000000  # 2025-10-09T08:53:20Z → +09:00 17:53:20
    os.utime(desk / FILES[0], (stamp, stamp))
    assert _run(repo, desk)[0] == 0
    rows = list(csv.DictReader((repo / "ops" / "ledgers" / "MANIFEST.csv").open(encoding="utf-8", newline="")))
    row = next(r for r in rows if r["file"] == FILES[0])
    assert row["sha256"] == _sha("v2")
    assert row["src_mtime"] == "2025-10-09T17:53:20+09:00"
    assert lb.load_recorded_mtimes(str(repo))[FILES[0]] == row["src_mtime"]


def test_중단_화면에_기록된_수정시각이_나온다(tmp_path: Path) -> None:
    repo, desk = _build(tmp_path, {FILES[0]: ("v1", "v1", "v2")})
    _run(repo, desk)                                    # 평범한 백업 → src_mtime 기록
    recorded = lb.load_recorded_mtimes(str(repo))[FILES[0]]
    (repo / "ops" / "ledgers" / FILES[0]).write_text("레포에서 쓴 절", encoding="utf-8")
    rc, out = _run(repo, desk)
    assert rc == 2
    assert f"기록 {recorded}" in out


# ── ⑤ ps1 배선 ────────────────────────────────────────────────────────────────
def test_ps1이_모듈을_부르고_Force와_종료코드_2를_잇는다() -> None:
    ps1 = (REPO_ROOT / "ops" / "backup-ledgers.ps1").read_text(encoding="utf-8-sig")
    assert "tools\\ledger_backup.py --pull @backupArgs" in ps1
    assert "[switch]$Force" in ps1
    assert "if ($Force) { $backupArgs += '--force' }" in ps1
    assert "if ($backupRc -eq 2)" in ps1 and "exit 2" in ps1
    src = (REPO_ROOT / "tools" / "ledger_backup.py").read_text(encoding="utf-8")
    assert "'ledger_guard.py'" in src


def test_가이드에_중단_시_할_일_세_줄이_있다() -> None:
    doc = (REPO_ROOT / "ops" / "ledgers" / "README.md").read_text(encoding="utf-8")
    assert "중단 메시지를 받았을 때" in doc
    section = doc.split("중단 메시지를 받았을 때", 1)[1]
    for phrase in ("git diff --no-index", "기기 원본에 먼저 옮", "다시 실행"):
        assert phrase in section, phrase
