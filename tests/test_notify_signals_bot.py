"""신호 알림 봇 셸(tools/notify_signals_bot.sh) 시험 — B-1 · B-2.

임시 git 레포(맨 원격 + 작업 클론)에서 **실제로 돌린다.** 알림 CLI · 태깅 CLI만 가짜로 바꾼다.
핵심은 둘: ① 발송이 실패하면 아무것도 커밋하지 않는다 ② push가 거절돼도 **다시 발송하지 않는다**(rebase).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BOT = ROOT / "tools" / "notify_signals_bot.sh"
MARK = "[notify-signals]"
STATE = "ops/signals/notify_state.json"
PROP = "ops/ledgers/decision_inbox_proposed_20261009.csv"
LEDGER = "ops/ledgers/assets.jsonl"

FAKE = r'''
import os, subprocess, sys
from pathlib import Path
who, args = sys.argv[1], sys.argv[2:]
if who == "notify":
    with open(os.environ["FAKE_COUNT"], "a") as f:
        f.write("1\n")
    rc = int(os.environ.get("FAKE_NOTIFY_RC", "0"))
    if rc:
        sys.exit(rc)                      # 발송 실패 · 금칙어: 파일을 쓰지 않는다
    if os.environ.get("FAKE_NOTHING"):
        sys.exit(0)
    Path("ops/signals").mkdir(parents=True, exist_ok=True)
    Path("ops/signals/notify_state.json").write_text('{"keys": ["chg|x"]}\n', encoding="utf-8")
    Path("ops/ledgers/decision_inbox_proposed_20261009.csv").write_text("x\n", encoding="utf-8")
    if os.environ.get("FAKE_EXTRA"):
        Path("README.md").write_text("다른 것도 건드렸다\n", encoding="utf-8")
    hook = os.environ.get("FAKE_ON_FIRST")
    done = Path(os.environ["FAKE_STATE"])
    if hook and not done.exists():
        done.write_text("1")
        os.system(hook)
    sys.exit(0)
if who == "tag":
    if args[0] == "scan":
        if os.environ.get("FAKE_NOTHING"):
            sys.exit(0)
        seen = subprocess.run(["git", "ls-files", "ops/signals", "ops/ledgers"], capture_output=True, text=True).stdout
        Path("ops/ledgers/assets.jsonl").write_text("지문\n" + seen, encoding="utf-8")
        sys.exit(0)
    if args[0] == "verify":
        sys.exit(int(os.environ.get("FAKE_VERIFY_RC", "0")))
if who == "seed":
    sys.exit(0)
if who == "inbox":
    sys.exit(int(os.environ.get("FAKE_INBOX_RC", "0")))
sys.exit(2)
'''


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, Path]:
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    git(work, "config", "user.name", "github-actions[bot]")
    git(work, "config", "user.email", "bot@example.invalid")
    (work / "ops" / "ledgers").mkdir(parents=True)
    (work / LEDGER).write_text("옛 지문\n", encoding="utf-8")
    (work / "README.md").write_text("처음\n", encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "init")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "main")
    fake = tmp_path / "fake.py"
    fake.write_text(FAKE, encoding="utf-8")
    return {"tmp": tmp_path, "remote": remote, "work": work, "fake": fake, "count": tmp_path / "count"}


def run_bot(repo: dict[str, Path], **env: str) -> subprocess.CompletedProcess:
    py = f"{sys.executable} {repo['fake']}"
    full = {**os.environ, "NOTIFY_CLI": f"{py} notify", "TAG_CLI": f"{py} tag", "SEED_CLI": f"{py} seed",
            "INBOX_CLI": f"{py} inbox", "NOTIFY_SIGNALS_BRANCH": "main",
            "FAKE_COUNT": str(repo["count"]), "FAKE_STATE": str(repo["tmp"] / "hook_done"),
            "GIT_AUTHOR_NAME": "github-actions[bot]", "GIT_COMMITTER_NAME": "github-actions[bot]",
            "GIT_AUTHOR_EMAIL": "bot@example.invalid", "GIT_COMMITTER_EMAIL": "bot@example.invalid", **env}
    return subprocess.run(["bash", str(BOT)], cwd=repo["work"], env=full, capture_output=True, text=True,
                          timeout=60, check=False)


def sends(repo) -> int:
    return len(repo["count"].read_text().split()) if repo["count"].exists() else 0


def remote_log(repo) -> list[str]:
    return git(repo["remote"], "log", "--format=%s", "main").splitlines()


def head_files(repo) -> list[str]:
    return sorted(git(repo["remote"], "show", "--name-only", "--format=", "main").split())


def test_봇이_상태_제안_원장만_커밋하고_표식을_단다(repo):
    r = run_bot(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    log = remote_log(repo)
    assert len(log) == 2 and MARK in log[0] and "[skip ci]" in log[0]
    assert head_files(repo) == sorted([STATE, PROP, LEDGER])
    # 새 파일을 스캔 전에 스테이지했다 — 원장이 둘을 센다
    led = git(repo["remote"], "show", f"main:{LEDGER}")
    assert STATE in led and PROP in led
    assert sends(repo) == 1


@pytest.mark.parametrize("rc", [1, 2])
def test_발송_실패나_금칙어면_아무것도_커밋하지_않고_실패한다(repo, rc):
    r = run_bot(repo, FAKE_NOTIFY_RC=str(rc))
    assert r.returncode == rc
    assert remote_log(repo) == ["init"]
    assert git(repo["work"], "status", "--porcelain") == ""


def test_바뀐_것이_없으면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_NOTHING="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert remote_log(repo) == ["init"]


def test_허용_경로_밖_파일이_바뀌면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_EXTRA="1")
    assert r.returncode == 1
    assert "허용 경로 밖" in r.stdout
    assert remote_log(repo) == ["init"]


def test_verify_NG면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_VERIFY_RC="1")
    assert r.returncode == 1
    assert remote_log(repo) == ["init"]


def test_제안_파일이_검사를_못_넘으면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_INBOX_RC="1")
    assert r.returncode == 1
    assert "규격" in r.stdout
    assert remote_log(repo) == ["init"]


def test_push가_거절돼도_다시_발송하지_않고_rebase로_올린다(repo):
    other = repo["tmp"] / "other"
    # 발송 도중 다른 봇이 main을 움직인다 — 원장(assets.jsonl)도 건드려 rebase 충돌을 만든다
    hook = (f"git clone -q {repo['remote']} {other} && cd {other} && mkdir -p ops/quant && "
            f"printf 'x' > ops/quant/run_summary.json && printf '다른 지문\\n' > {LEDGER} && git add -A && "
            f"git -c user.name=o -c user.email=o@example.invalid commit -q -m '파이프라인 봇' && git push -q origin main")
    r = run_bot(repo, FAKE_ON_FIRST=hook)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "rebase" in r.stdout
    assert sends(repo) == 1, "push 거절이 발송을 되풀이시켰다"
    log = remote_log(repo)
    assert log[1] == "파이프라인 봇" and MARK in log[0] and len(log) == 3
    assert STATE in git(repo["remote"], "ls-tree", "-r", "--name-only", "main")
    led = git(repo["remote"], "show", f"main:{LEDGER}")
    assert STATE in led and PROP in led                   # 충돌 뒤 다시 스캔했다


def test_원장_밖_파일이_충돌하면_멈추고_알린다(repo):
    other = repo["tmp"] / "other"
    hook = (f"git clone -q {repo['remote']} {other} && cd {other} && mkdir -p ops/signals && "
            f"printf '{{\"keys\": [\"main쪽\"]}}\\n' > {STATE} && git add -A && "
            f"git -c user.name=o -c user.email=o@example.invalid commit -q -m '다른 곳이 상태를 썼다' && git push -q origin main")
    r = run_bot(repo, FAKE_ON_FIRST=hook)
    assert r.returncode == 1
    assert "사람이 봐야" in r.stdout
    assert sends(repo) == 1
    assert git(repo["work"], "status", "--porcelain") == ""   # rebase를 중단해 작업 트리를 되돌렸다
