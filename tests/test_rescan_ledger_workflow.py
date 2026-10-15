"""원장 재스캔 봇(.github/workflows/rescan-ledger.yml · tools/rescan_ledger_bot.sh) 시험 — D-3.

둘로 나눈다.
- 워크플로 구조: 트리거 · 권한 · 줄 세우기 · 루프 가드(job if 식을 이벤트별로 평가) · 듣는 봇 목록이
  「main에 커밋하는 워크플로 전부」와 같은지. Actions를 돌리는 시험이 아니다.
- 봇 셸: 임시 git 레포(맨 원격 + 작업 클론)에서 **실제로 돌린다.** 태깅 CLI만 가짜로 바꿔(TAG_CLI)
  「원장 한 파일만 → 커밋 · 다른 파일도 바뀜 → 커밋 안 함 · verify NG → 커밋 안 함 · push 거절 → 한 번 재시도」를 본다.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "rescan-ledger.yml"
BOT = ROOT / "tools" / "rescan_ledger_bot.sh"
LEDGER = "ops/ledgers/assets.jsonl"
MARK = "[ledger-rescan]"


@pytest.fixture(scope="module")
def wf() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def triggers(wf: dict) -> dict:
    # PyYAML(YAML 1.1)은 키 `on`을 True로 읽는다
    return wf.get("on", wf.get(True))


# ── 트리거 ───────────────────────────────────────────────────────────────────
def test_push는_main만_그리고_원장_한_파일_push는_뜨지_않는다(wf):
    p = triggers(wf)["push"]
    assert p["branches"] == ["main"]
    assert p["paths-ignore"] == [LEDGER]
    assert "paths" not in p  # 어느 파일이 바뀌어도 지문은 낡는다 — 좁히지 않는다


def committing_workflows() -> set[str]:
    """main에 git push 하는 워크플로의 이름 — 이 워크플로 자신은 뺀다."""
    names = set()
    for path in WORKFLOWS.glob("*.yml"):
        if path == WORKFLOW:
            continue
        text = path.read_text(encoding="utf-8")
        # 주석은 빼고 센다 — 「push가 거절됐다」 같은 설명 줄이 걸리지 않게
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        # 봇 셸이 push하는 워크플로(self-diagnosis.yml → tools/self_diagnosis_bot.sh)도 센다
        for script in re.findall(r"\bbash (tools/\S+\.sh)\b", code):
            body = (ROOT / script).read_text(encoding="utf-8")
            code += "\n" + "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#"))
        if re.search(r"\bgit push\b", code):
            names.add(yaml.safe_load(text)["name"])
    return names


def test_workflow_run은_main에_커밋하는_봇_전부를_듣는다(wf):
    t = triggers(wf)["workflow_run"]
    assert set(t["workflows"]) == committing_workflows(), "커밋하는 봇이 늘거나 줄었다 — 목록을 맞춘다"
    assert t["types"] == ["completed"]
    assert t["branches"] == ["main"]


def test_자기_자신은_workflow_run_목록에_없다(wf):
    assert wf["name"] not in triggers(wf)["workflow_run"]["workflows"]


def test_수동_실행이_있다(wf):
    assert "workflow_dispatch" in triggers(wf)


def test_예약은_없다(wf):
    # 이벤트 없이 도는 실행은 할 일이 없다 — main이 움직일 때만 지문이 낡는다
    assert "schedule" not in triggers(wf)


# ── 권한 · 줄 세우기 ─────────────────────────────────────────────────────────
def test_권한은_contents_write_하나뿐(wf):
    assert wf["permissions"] == {"contents": "write"}
    assert "permissions" not in wf["jobs"]["rescan"]


def test_concurrency로_줄_세우고_진행중은_끊지_않는다(wf):
    c = wf["concurrency"]
    assert c["group"] == "rescan-ledger"
    assert c["cancel-in-progress"] is False


def test_체크아웃은_이벤트_커밋이_아니라_main_최신(wf):
    co = next(s for s in wf["jobs"]["rescan"]["steps"] if s.get("uses", "").startswith("actions/checkout@"))
    assert co["with"]["ref"] == "main"


def test_봇_단계가_스크립트를_부르고_봇_신원으로_커밋한다(wf):
    runs = [s["run"] for s in wf["jobs"]["rescan"]["steps"] if "run" in s]
    body = "\n".join(runs)
    assert "bash tools/rescan_ledger_bot.sh" in body
    assert 'user.name  "github-actions[bot]"' in body
    # 커밋·push는 스크립트에서만 — 워크플로 본문이 따로 커밋하면 「원장 한 파일」 가드를 비켜 간다
    assert "git commit" not in body and "git push" not in body and "git add" not in body


# ── 루프 가드: job if 식 ─────────────────────────────────────────────────────
def eval_if(expr: str, *, event: str, ref: str = "refs/heads/main", message: str = "",
            head_branch: str | None = None) -> bool:
    """job의 if 식(&& || ! == != contains와 github.* 문맥만 쓴다)을 파이썬으로 옮겨 평가한다."""
    ctx = {
        "github.event_name": event,
        "github.ref": ref,
        "github.event.head_commit.message": message,
        "github.event.workflow_run.head_branch": head_branch,
    }
    py = " ".join(expr.split())
    names = set(re.findall(r"github(?:\.\w+)+", py))
    assert names <= set(ctx), f"시험이 모르는 문맥: {names - set(ctx)}"
    py = re.sub(r"github(?:\.\w+)+", lambda m: f"ctx[{m.group(0)!r}]", py)
    py = py.replace("&&", " and ").replace("||", " or ")
    py = re.sub(r"!(?!=)", " not ", py)
    return bool(eval(py, {"__builtins__": {}},
                     {"ctx": ctx, "contains": lambda hay, needle: needle in (hay or "")}))


BOT_MSG = f"ledger: assets.jsonl 지문 재스캔 {MARK} [skip ci]"
IF_CASES = [
    ("사람 push main", {"event": "push", "message": "feat: 무언가"}, True),
    ("봇 자기 커밋 push main (토큰이 PAT여도)", {"event": "push", "message": BOT_MSG}, False),
    ("push 다른 브랜치", {"event": "push", "ref": "refs/heads/claude/x", "message": "x"}, False),
    ("시세 봇 완료 · main", {"event": "workflow_run", "head_branch": "main"}, True),
    ("봇 완료 · 다른 브랜치", {"event": "workflow_run", "head_branch": "claude/x"}, False),
    ("수동 main", {"event": "workflow_dispatch"}, True),
    ("수동 다른 브랜치", {"event": "workflow_dispatch", "ref": "refs/heads/claude/x"}, False),
    ("모르는 이벤트", {"event": "schedule"}, False),
]


@pytest.mark.parametrize("why,args,expected", IF_CASES, ids=[c[0] for c in IF_CASES])
def test_실행_조건_식을_평가하면(wf, why, args, expected):
    assert eval_if(wf["jobs"]["rescan"]["if"], **args) is expected, why


def test_봇_커밋_메시지가_루프_가드_표식을_담는다():
    text = BOT.read_text(encoding="utf-8")
    assert f'MARK="{MARK}"' in text
    assert re.search(r'git commit .*\$\{MARK\} \[skip ci\]', text)


# ── 봇 셸을 실제로 돌린다 ─────────────────────────────────────────────────────
FAKE_CLI = r'''
import os, subprocess, sys
from pathlib import Path
cmd = sys.argv[1]
state = Path(os.environ["FAKE_STATE"])
n = int(state.read_text()) if state.exists() else 0
if cmd == "scan":
    state.write_text(str(n + 1))
    ledger = Path("ops/ledgers/assets.jsonl")
    body = os.environ.get("FAKE_LEDGER")
    if os.environ.get("FAKE_UNSTABLE") and n % 2 == 1:
        body = (body or "") + "흔들림\n"
    if body is not None:
        ledger.write_bytes(body.encode("utf-8"))
    if os.environ.get("FAKE_EXTRA"):
        Path("README.md").write_text("스캔이 다른 파일도 건드렸다\n", encoding="utf-8")
    hook = os.environ.get("FAKE_ON_FIRST_SCAN")
    if hook and n == 0:
        subprocess.run(["bash", "-c", hook], check=True)
    sys.exit(0)
if cmd == "verify":
    sys.exit(int(os.environ.get("FAKE_VERIFY_RC", "0")))
sys.exit(2)
'''


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, Path]:
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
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
    git(work, "branch", "-q", "--set-upstream-to=origin/main", "main")
    cli = tmp_path / "fake_cli.py"
    cli.write_text(FAKE_CLI, encoding="utf-8")
    return {"tmp": tmp_path, "remote": remote, "work": work, "cli": cli}


def run_bot(repo: dict[str, Path], **env: str) -> subprocess.CompletedProcess:
    full = {**os.environ, "TAG_CLI": f"{sys.executable} {repo['cli']}",
            "FAKE_STATE": str(repo["tmp"] / "scan_count"), "RESCAN_BRANCH": "main", "SEED_CMD": "true",
            "GIT_AUTHOR_NAME": "github-actions[bot]", "GIT_COMMITTER_NAME": "github-actions[bot]",
            "GIT_AUTHOR_EMAIL": "bot@example.invalid", "GIT_COMMITTER_EMAIL": "bot@example.invalid", **env}
    return subprocess.run(["bash", str(BOT)], cwd=repo["work"], env=full, capture_output=True, text=True,
                          timeout=60, check=False)


def remote_log(repo: dict[str, Path]) -> list[str]:
    return git(repo["remote"], "log", "--format=%s", "main").splitlines()


def remote_files_in_head(repo: dict[str, Path]) -> list[str]:
    return git(repo["remote"], "show", "--name-only", "--format=", "main").split()


def test_원장이_같으면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_LEDGER="옛 지문\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "최신" in r.stdout
    assert remote_log(repo) == ["init"]


def test_원장_한_파일만_바뀌면_그_파일만_커밋해_push한다(repo):
    r = run_bot(repo, FAKE_LEDGER="새 지문\n")
    assert r.returncode == 0, r.stdout + r.stderr
    log = remote_log(repo)
    assert len(log) == 2 and MARK in log[0] and "[skip ci]" in log[0]
    assert remote_files_in_head(repo) == [LEDGER]
    assert git(repo["remote"], "show", f"main:{LEDGER}") == "새 지문\n"


def test_원장_밖_파일이_바뀌면_커밋하지_않고_실패한다(repo):
    r = run_bot(repo, FAKE_LEDGER="새 지문\n", FAKE_EXTRA="1")
    assert r.returncode == 1
    assert "원장 밖 파일" in r.stdout
    assert remote_log(repo) == ["init"]
    assert git(repo["work"], "log", "--format=%s").splitlines() == ["init"]


def test_스캔_전부터_더러운_작업트리도_커밋하지_않는다(repo):
    (repo["work"] / "README.md").write_text("누가 손댔다\n", encoding="utf-8")
    r = run_bot(repo, FAKE_LEDGER="새 지문\n")
    assert r.returncode == 1
    assert remote_log(repo) == ["init"]


def test_verify가_NG면_의미_빈칸으로_보고_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_LEDGER="새 지문 · 의미 빈칸\n", FAKE_VERIFY_RC="1")
    assert r.returncode == 1
    assert "의미" in r.stdout
    assert remote_log(repo) == ["init"]
    assert git(repo["work"], "log", "--format=%s").splitlines() == ["init"]


def test_두_번_스캔이_다른_바이트면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_LEDGER="새 지문\n", FAKE_UNSTABLE="1")
    assert r.returncode == 1
    assert "두 번" in r.stdout
    assert remote_log(repo) == ["init"]


def advance_remote(repo: dict[str, Path], path: str, body: str) -> str:
    """다른 누군가(시세 봇)가 그사이 main에 push한 것을 흉내 낸다 — 첫 스캔 도중에 부른다."""
    other = repo["tmp"] / "other"
    return (f"git clone -q {repo['remote']} {other} && cd {other} && "
            f"mkdir -p $(dirname {path}) && printf '{body}' > {path} && "
            f"git add -A && git -c user.name=o -c user.email=o@example.invalid commit -q -m '시세 봇' && "
            f"git push -q origin main")


def test_push가_거절되면_rebase_후_한_번_다시_시도한다(repo):
    r = run_bot(repo, FAKE_LEDGER="새 지문\n",
                FAKE_ON_FIRST_SCAN=advance_remote(repo, "ops/prices/daily.csv", "1,2\\n"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "재시도" in r.stdout
    log = remote_log(repo)
    assert log[1] == "시세 봇" and MARK in log[0]
    assert remote_files_in_head(repo) == [LEDGER]


def test_원격도_원장을_바꿔_rebase가_충돌하면_실패로_둔다(repo):
    r = run_bot(repo, FAKE_LEDGER="새 지문\n",
                FAKE_ON_FIRST_SCAN=advance_remote(repo, LEDGER, "사람이 고친 지문\\n"))
    assert r.returncode == 1
    assert "충돌" in r.stdout
    assert remote_log(repo) == ["시세 봇", "init"]
    # rebase를 끊고 나왔다 — 진행 중인 rebase가 남지 않는다
    assert not (repo["work"] / ".git" / "rebase-merge").exists()
    assert not (repo["work"] / ".git" / "rebase-apply").exists()


# ── 씨앗 적용 단계 (결정 13 · A안) — PR이 원장을 커밋하지 않으면 새 파일의 의미를 봇이 옮겨 적는다 ──────────
def test_봇은_스캔_뒤_씨앗을_적용하고_다시_스캔한다(repo):
    """순서: scan → SEED_CMD → scan → verify. 씨앗이 채운 의미가 최종 원장에 남는다."""
    log = repo["tmp"] / "order.log"
    seed = repo["tmp"] / "seed.sh"
    seed.write_text(f'#!/usr/bin/env bash\necho "seed 전 스캔=$(cat "$FAKE_STATE")" >> "{log}"\n', encoding="utf-8")
    r = run_bot(repo, FAKE_LEDGER="새 지문 · 의미 채움\n", SEED_CMD=f"bash {seed}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert log.read_text(encoding="utf-8").strip() == "seed 전 스캔=1"  # 첫 스캔 뒤, 둘째 스캔 전
    assert git(repo["remote"], "show", f"main:{LEDGER}") == "새 지문 · 의미 채움\n"


def test_씨앗이_실패하면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_LEDGER="새 지문\n", SEED_CMD="false")
    assert r.returncode != 0
    assert remote_log(repo) == ["init"]


def test_봇_기본_씨앗_명령은_씨앗_도구를_부른다():
    text = BOT.read_text(encoding="utf-8")
    assert 'SEED_CMD="${SEED_CMD:-python tools/seed_asset_meanings.py --write}"' in text

