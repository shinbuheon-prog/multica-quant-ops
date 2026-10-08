"""06 원본 → 레포 사본 갱신(D-2)이 push_results의 쌍 검사를 그대로 지키는지 검사한다.

★ 왜 이 시험이 있는가 (2026-10-08 D-2)
  push_results.ps1 안에 있던 「06 → ops/ledgers 쌍 검사」를 `tools/sync_repo_copies.py`로 옮기고,
  주간 명령 `ops/backup-ledgers.ps1` 끝에서도 부르게 했다. 이 컨테이너에는 PowerShell이 없으므로
  판정은 파이썬에서 **실제 파일로** 확인하고, ps1 배선은 소스 문자열로만 확인한다.

★ 무엇을 증명하는가
  ① 평범한 경우(06이 새것)는 복사한다 — 06은 바이트·수정시각 모두 그대로다(읽기만)
  ② 레포가 새것이면 **하나도** 복사하지 않고 1로 끝난다(옮기기 전 push_results와 같다)
  ③ MANIFEST 지문이 「레포 쪽 수정」이라 하면 06 수정시각이 더 새로워도 멈춘다 — 두 가드가 서로를 무르지 않는다
  ④ 백업(ledger_backup --pull) 바로 뒤에 돌리면 그 백업이 담은 파일은 「같음」, 거부한 파일은 충돌
  ⑤ 두 ps1이 같은 도구를 부르고, 옛 인라인 목록이 남아 있지 않으며, backup-ledgers는 push를 실행하지 않는다
"""

import csv
import hashlib
import importlib.util
import io
import json
import os
import re
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


src = _load("sync_repo_copies")
lb = _load("ledger_backup")

OLD, NEW = 1_700_000_000, 1_800_000_000   # 수정시각 — 앞이 옛것


def _make(tmp: Path) -> tuple[Path, Path]:
    repo, desk = tmp / "repo", tmp / "desk"
    (repo / "ops" / "ledgers").mkdir(parents=True)
    desk.mkdir()
    return repo, desk


def _put(path: Path, text: str, mtime: int) -> None:
    path.write_text(text, encoding="utf-8")
    os.utime(path, (mtime, mtime))


def _manifest(repo: Path, name: str, text: str) -> None:
    with (repo / "ops" / "ledgers" / "MANIFEST.csv").open("w", encoding="utf-8", newline="") as fo:
        w = csv.DictWriter(fo, fieldnames=lb.COLS)
        w.writeheader()
        w.writerow(dict.fromkeys(lb.COLS, "") | {"file": name, "sha256": hashlib.sha256(text.encode()).hexdigest()})


def _sync(repo: Path, desk: Path, **kw):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = src.main(["--desk", str(desk), "--repo", str(repo), *kw.get("extra", [])])
    return rc, buf.getvalue()


def test_06이_새것이면_복사하고_06은_건드리지_않는다(tmp_path: Path) -> None:
    repo, desk = _make(tmp_path)
    _put(desk / "kill_rules.json", "06판", NEW)
    _put(repo / "ops/ledgers/kill_rules.json", "레포판", OLD)
    _put(desk / "core_watch.csv", "a\r\n1\r\n", NEW)            # 레포에 아직 없는 것
    before = {p.name: (p.read_bytes(), p.stat().st_mtime) for p in desk.iterdir()}

    rc, out = _sync(repo, desk)

    assert rc == 0, out
    assert (repo / "ops/ledgers/kill_rules.json").read_text(encoding="utf-8") == "06판"
    assert (repo / "ops/ledgers/core_watch.csv").read_bytes() == b"a\r\n1\r\n", "CRLF 원문이 그대로 와야 한다"
    after = {p.name: (p.read_bytes(), p.stat().st_mtime) for p in desk.iterdir()}
    assert after == before, "06 원본은 읽기만 해야 한다"
    assert "복사 2" in out


def test_레포가_새것이면_하나도_복사하지_않는다(tmp_path: Path) -> None:
    repo, desk = _make(tmp_path)
    _put(desk / "kill_rules.json", "06판", OLD)
    _put(repo / "ops/ledgers/kill_rules.json", "레포에서 고침", NEW)
    _put(desk / "signal_rules.json", "06 새것", NEW)              # 단독이면 복사될 것
    _put(repo / "ops/ledgers/signal_rules.json", "옛것", OLD)

    rc, out = _sync(repo, desk)

    assert rc == 1
    assert (repo / "ops/ledgers/kill_rules.json").read_text(encoding="utf-8") == "레포에서 고침"
    assert (repo / "ops/ledgers/signal_rules.json").read_text(encoding="utf-8") == "옛것", "충돌이 있으면 전부 멈춰야 한다"
    assert "멈춥니다" in out and "kill_rules.json" in out and "git diff --no-index" in out


def test_MANIFEST가_레포_수정이라_하면_수정시각보다_우선한다(tmp_path: Path) -> None:
    repo, desk = _make(tmp_path)
    _manifest(repo, "kill_rules.json", "v1")
    _put(desk / "kill_rules.json", "v1", NEW)                     # 06은 그대로인데 열고 저장만 해서 새것
    _put(repo / "ops/ledgers/kill_rules.json", "레포에서 고침", OLD)

    rc, _ = _sync(repo, desk)

    assert rc == 1
    assert (repo / "ops/ledgers/kill_rules.json").read_text(encoding="utf-8") == "레포에서 고침"


def test_MANIFEST가_06만_바뀌었다_하면_레포_수정시각이_새로워도_복사한다(tmp_path: Path) -> None:
    repo, desk = _make(tmp_path)
    _manifest(repo, "kill_rules.json", "v1")
    _put(desk / "kill_rules.json", "v2", OLD)
    _put(repo / "ops/ledgers/kill_rules.json", "v1", NEW)         # git pull·checkout이 수정시각만 올렸다

    rc, _ = _sync(repo, desk)

    assert rc == 0
    assert (repo / "ops/ledgers/kill_rules.json").read_text(encoding="utf-8") == "v2"


def test_같거나_06에_없으면_그대로_두고_dry_run은_쓰지_않는다(tmp_path: Path) -> None:
    repo, desk = _make(tmp_path)
    _put(desk / "kill_rules.json", "같다", OLD)
    _put(repo / "ops/ledgers/kill_rules.json", "같다", NEW)
    _put(repo / "ops/ledgers/core_watch.csv", "레포만", NEW)     # 06에 없다 → 지우지 않는다
    _put(desk / "signal_rules.json", "새것", NEW)

    rc, out = _sync(repo, desk, extra=["--dry-run"])

    assert rc == 0
    assert not (repo / "ops/ledgers/signal_rules.json").exists(), "--dry-run은 쓰지 않는다"
    assert (repo / "ops/ledgers/core_watch.csv").read_text(encoding="utf-8") == "레포만"
    assert "복사할 것 1" in out


def test_06_폴더가_없으면_아무것도_안_하고_0(tmp_path: Path) -> None:
    repo, _ = _make(tmp_path)
    rc, out = _sync(repo, tmp_path / "없음")
    assert rc == 0 and "06 폴더가 없습니다" in out


def test_백업_바로_뒤에_돌리면_담긴_것은_같음_거부된_것은_충돌(tmp_path: Path) -> None:
    """backup-ledgers.ps1 의 실제 순서 — ledger_backup --pull → sync_repo_copies."""
    repo, desk = _make(tmp_path)
    (repo / "fundamentals_pipeline").mkdir()
    (repo / "fundamentals_pipeline" / "s1.py").write_text("x", encoding="utf-8")
    graph = {"그래프": {"s1.py": {"reads": ["kill_rules.json", "signal_rules.json"], "writes": ["out.csv"]}}}
    (desk / "layer_graph.json").write_text(json.dumps(graph), encoding="utf-8")
    # 평범한 주간: 06만 바뀜
    _put(desk / "signal_rules.json", "06 v2", NEW)
    _put(repo / "ops/ledgers/signal_rules.json", "v1", OLD)
    with redirect_stdout(io.StringIO()):
        lb.run(str(repo), [str(desk)], True, [str(desk)])
    rc, out = _sync(repo, desk)
    assert rc == 0, out
    verdicts = {n: v for n, v, _ in src.judge(str(desk), str(repo))}
    assert verdicts["signal_rules.json"] == src.SAME

    # 레포 쪽 수정 — 백업이 거부하고, 06 수정시각이 더 새로워도 여기서 멈춘다
    _put(repo / "ops/ledgers/signal_rules.json", "레포에서 고침", OLD)
    _put(desk / "signal_rules.json", "06 v2", NEW + 10)
    with redirect_stdout(io.StringIO()):
        lb.run(str(repo), [str(desk)], True, [str(desk)])
    rc, _ = _sync(repo, desk)
    assert rc == 1
    assert (repo / "ops/ledgers/signal_rules.json").read_text(encoding="utf-8") == "레포에서 고침"


# ── ps1 배선 (PowerShell이 없어 소스로만 본다) ─────────────────────────────

def _ps1(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8-sig")


def test_backup_ledgers는_백업_뒤에_사본_갱신을_부르고_push는_안내만_한다() -> None:
    text = _ps1("ops/backup-ledgers.ps1")
    pull = text.index("tools\\ledger_backup.py --pull")
    sync = text.index("tools\\sync_repo_copies.py --desk")
    assert pull < sync, "사본 갱신은 백업이 MANIFEST를 쓴 뒤에 불러야 한다"
    code = [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    runs_git_push = [ln for ln in code if re.search(r"\bgit\s+(push|commit|add)\b", ln) and "Write-Host" not in ln]
    assert not runs_git_push, f"backup-ledgers가 git을 직접 실행한다: {runs_git_push}"
    assert "push_results.ps1" in text, "다음에 사람이 칠 명령을 안내해야 한다"


def test_push_results는_같은_도구를_부르고_옛_인라인_목록이_없다() -> None:
    text = _ps1("tools/push_results.ps1")
    call = text.index("tools\\sync_repo_copies.py --desk")
    assert call < text.index("git add -- $files"), "사본 갱신은 add 앞이어야 한다"
    assert "if ($LASTEXITCODE -ne 0) { exit 1 }" in text[call:call + 200], "충돌이면 커밋 전에 멈춰야 한다"
    assert "$pairNames" not in text, "복사 목록이 두 벌로 남았다"
    staged = set(re.findall(r'"ops/ledgers/([^"]+)"', text))
    missing = set(src.PAIR_NAMES) - staged
    assert not missing, f"갱신하는 사본을 push_results가 커밋하지 않는다: {sorted(missing)}"
