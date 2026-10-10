"""조건 카드 매일 회차(condition-cards-daily.yml · tools/condition_cards_bot.sh) 시험 — 2026-10-10.

임시 git 레포(맨 원격 + 작업 클론)에서 봇 셸을 **실제로 돌린다.** 카드 CLI만 가짜로 바꾼다.
① 바뀐 것만 커밋 ② 허용 경로 밖이면 멈춤 ③ push 거절이면 main 최신에서 다시 잼 ④ 워크플로 구조
⑤ run-pipeline 커밋 단계의 충돌 처리 — 조건 카드 세 파일만 충돌하면 파이프라인 쪽, 그 밖이면 멈춤.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BOT = ROOT / "tools" / "condition_cards_bot.sh"
WF = ROOT / ".github/workflows/condition-cards-daily.yml"
CARDS = "ops/quant/condition_cards.csv"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, Path]:
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    for w in (work,):
        git(w, "config", "user.name", "github-actions[bot]")
        git(w, "config", "user.email", "bot@example.invalid")
    (work / "ops/quant").mkdir(parents=True)
    (work / CARDS).write_text("asof\n2026-10-09\n", encoding="utf-8")
    (work / "README.md").write_text("처음\n", encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "init")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "main")
    return {"remote": remote, "work": work, "tmp": tmp_path}


def run_bot(repo, body: str, **env) -> subprocess.CompletedProcess:
    """가짜 카드 CLI — body를 담은 셸 파일(봇의 CARDS_CLI는 단어로 쪼개 부른다 — 따옴표 없는 경로 하나)."""
    fake = repo["tmp"] / "fake_cards.sh"
    fake.write_text("set -e\n" + body + "\n", encoding="utf-8")
    full = dict(os.environ, CARDS_CLI=f"bash {fake}", **env)
    return subprocess.run(["bash", str(BOT)], cwd=repo["work"], env=full, capture_output=True, text=True, timeout=60, check=False)


def remote_log(repo) -> list[str]:
    return git(repo["remote"], "log", "--format=%s", "main").splitlines()


def test_바뀐_카드만_커밋하고_표식을_단다(repo):
    r = run_bot(repo, f"echo 2026-10-10 >> {CARDS}")
    assert r.returncode == 0, r.stdout + r.stderr
    top = remote_log(repo)[0]
    assert "[condition-cards-daily]" in top and "[skip ci]" in top


def test_바뀐_것이_없으면_커밋하지_않는다(repo):
    r = run_bot(repo, "true")
    assert r.returncode == 0 and "바뀐 것이 없습니다" in r.stdout
    assert remote_log(repo) == ["init"]


def test_허용_경로_밖이면_멈춘다(repo):
    r = run_bot(repo, f"echo x >> {CARDS}; echo y >> README.md")
    assert r.returncode == 1 and "허용 경로 밖" in r.stdout
    assert remote_log(repo) == ["init"]


def test_카드_CLI가_실패하면_그_종료코드로_멈춘다(repo):
    r = run_bot(repo, "exit 2")
    assert r.returncode == 2
    assert remote_log(repo) == ["init"]


def test_push가_거절되면_main_최신에서_다시_잰다(repo):
    # 다른 클론이 먼저 main을 움직인다(목요일 파이프라인이 카드를 새로 쓴 상황)
    other = repo["tmp"] / "other"
    git(repo["tmp"], "clone", "-q", str(repo["remote"]), str(other))
    git(other, "config", "user.name", "o")
    git(other, "config", "user.email", "o@example.invalid")
    (other / CARDS).write_text("asof\n2026-10-10 pipeline\n", encoding="utf-8")
    git(other, "commit", "-qam", "pipeline")
    git(other, "push", "-q", "origin", "main")
    r = run_bot(repo, f"echo daily-$(git log -1 --format=%s) >> {CARDS}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "push 거절" in r.stdout
    assert remote_log(repo)[:2][1] == "pipeline"
    body = git(repo["remote"], "show", f"main:{CARDS}")
    assert "2026-10-10 pipeline" in body and "daily-pipeline" in body      # 최신 main 위에서 다시 잼


# ── 워크플로 구조 ─────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def wf() -> dict:
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def test_시세_성공_뒤_workflow_run과_수동만(wf):
    on = wf.get("on", wf.get(True))
    assert on["workflow_run"]["workflows"] == ["Refresh daily prices"]
    assert on["workflow_run"]["types"] == ["completed"] and on["workflow_run"]["branches"] == ["main"]
    assert "workflow_dispatch" in on and "push" not in on and "schedule" not in on
    assert wf["permissions"] == {"contents": "write"}
    cond = wf["jobs"]["cards"]["if"]
    assert "conclusion == 'success'" in cond and "head_branch == 'main'" in cond


def test_봇을_부르고_비밀값을_쓰지_않는다(wf):
    text = WF.read_text(encoding="utf-8")
    assert "bash tools/condition_cards_bot.sh" in text
    assert "secrets." not in text                                       # 발송은 notify-signals.yml 몫
    assert "--prices-only" in BOT.read_text(encoding="utf-8")


def test_알림과_원장_재스캔이_이_워크플로를_듣는다():
    for name in ("notify-signals.yml", "rescan-ledger.yml"):
        w = yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))
        assert "Condition cards daily" in w.get("on", w.get(True))["workflow_run"]["workflows"], name


# ── run-pipeline 커밋 단계의 충돌 처리 ─────────────────────────────────────────
def _pipeline_snippet() -> str:
    text = (ROOT / ".github/workflows/run-pipeline.yml").read_text(encoding="utf-8")
    m = re.search(r"\n( +)(if ! git pull --rebase --autostash; then\n.*?\n\1fi\n)", text, re.DOTALL)
    assert m, "run-pipeline.yml에 rebase 충돌 처리 블록이 없다"
    ind = m.group(1)
    return "\n".join(line.removeprefix(ind) for line in m.group(2).splitlines())


@pytest.mark.parametrize("other_file, ok", [(CARDS, True), ("README.md", False)])
def test_파이프라인은_조건_카드_충돌만_자기_쪽을_택한다(repo, other_file, ok):
    work = repo["work"]
    # 매일 봇이 먼저 같은 파일을 커밋해 둔다
    other = repo["tmp"] / "daily"
    git(repo["tmp"], "clone", "-q", str(repo["remote"]), str(other))
    git(other, "config", "user.name", "d")
    git(other, "config", "user.email", "d@example.invalid")
    (other / other_file).write_text("daily\n", encoding="utf-8")
    git(other, "commit", "-qam", "daily")
    git(other, "push", "-q", "origin", "main")
    # 파이프라인(옛 main에서 시작)이 같은 파일을 다르게 쓴다 — Actions 체크아웃처럼 origin/main을 추적한다
    git(work, "branch", "-q", "--set-upstream-to=origin/main", "main")
    (work / other_file).write_text("pipeline\n", encoding="utf-8")
    git(work, "commit", "-qam", "pipeline")
    r = subprocess.run(["bash", "-c", "set -e\n" + _pipeline_snippet()], cwd=work, capture_output=True, text=True, timeout=60, check=False)
    if ok:
        assert r.returncode == 0, r.stdout + r.stderr
        assert (work / other_file).read_text(encoding="utf-8") == "pipeline\n"
        assert git(work, "log", "--format=%s", "-2").splitlines() == ["pipeline", "daily"]
    else:
        assert r.returncode == 1 and "조건 카드 밖" in r.stdout
