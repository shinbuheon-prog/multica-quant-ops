"""주간 자기진단 보고(tools/self_diagnosis.py) · 봇 셸(tools/self_diagnosis_bot.sh) · 워크플로 시험 — A-1.

- 보고: 임시 폴더 픽스처로 만든다. 관문 표가 roadmap_gate.judge와 같은지 · 결정함 제안 행 규격(decision_inbox.check_file) ·
  같은 날 재실행 중복 없음 · 기존 같은 날 파일은 덮지 않고 합침 · 입력이 없으면 「미측정」으로 적고 실패하지 않음.
- 봇 셸: 임시 git 레포(맨 원격 + 작업 클론)에서 가짜 CLI로 **실제로 돌린다** — 허용 경로만 커밋 · 밖이면 실패 ·
  verify NG면 실패 · 바뀐 것 없으면 커밋 안 함 · push 거절이면 main 최신에서 한 번만 다시 만든다.
- 워크플로: 트리거 · 권한 · 줄 세우기 · checkout(main · fetch-depth 0) · 커밋은 스크립트에서만.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "self-diagnosis.yml"
BOT = ROOT / "tools" / "self_diagnosis_bot.sh"
MARK = "[self-diagnosis]"
TODAY = date(2026, 10, 9)


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


sd = _load("self_diagnosis")
gate = _load("roadmap_gate")
inbox = _load("decision_inbox")


def _write_json(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    led = r / "ops" / "ledgers"
    _write_json(led / "loop_health.json", {
        "checked_on": "2026-10-08", "요약": {"정상": 1, "임박": 1, "밀림": 1, "기록없음": 0},
        "루틴": [
            {"id": "price-collect", "이름": "시세 수집", "상태": "정상", "마지막_실행": "2026-10-08"},
            {"id": "pipeline-run", "이름": "파이프라인 실행", "상태": "밀림", "마지막_실행": "2026-09-20",
             "경과일": 19, "허용_경과일": 9, "다음_예정": "2026-09-27", "밀리면": "숫자가 머문다"},
            {"id": "ark-refresh", "이름": "ARK 갱신", "상태": "임박", "마지막_실행": "2026-09-04",
             "경과일": 35, "허용_경과일": 30, "다음_예정": "2026-10-04"},
        ]})
    _write_json(led / "routines.json", {"루틴": []})
    _write_json(r / "ops" / "quant" / "run_summary.json", {
        "measured_on": "2026-10-02", "ok": 613, "ng": 15, "died": 13,
        "ng_layers": {"s2_factors.py": 1, "s9g_ticker_detail.py": 4}, "died_layers": ["gas_sim.js"]})
    _write_json(r / "ops" / "verify_floor.json", {"min_ok": 604, "max_ng": 12, "max_died": 14})
    (led / "decision_inbox.csv").write_bytes(
        "﻿proposed_on,source,ticker,kind,proposal,evidence_path,decision,decided_on,note\n"
        "2026-10-08,session,,확인요청,가,ops/ledgers/loop_health.json,승인,2026-10-08,\n"
        "2026-10-08,session,,확인요청,나,ops/ledgers/loop_health.json,,,\n".encode())
    return r


def proposed(root: Path) -> Path:
    return root / "ops" / "ledgers" / f"decision_inbox_proposed_{TODAY:%Y%m%d}.csv"


def report(root: Path) -> Path:
    return root / "ops" / "analysis" / f"self_diagnosis_{TODAY:%Y%m%d}.md"


def rows(p: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(p.read_bytes().decode("utf-8-sig"))))


# ── 보고 ──────────────────────────────────────────────────────────────────────
def test_보고를_만들고_여섯_절을_모두_적는다(root):
    rc, text = sd.run(root, TODAY, "failure")
    assert rc == 0
    assert report(root).read_text(encoding="utf-8") == text
    for head in ("## ① 관문", "## ② 밀림 · 임박 루틴", "## ③ NG 층", "## ④ 낡은 입력", "## ⑤ 결정함", "## ⑥ 사람이 할 일"):
        assert head in text
    assert "Run pipeline 결론: failure" in text


def test_관문_표는_roadmap_gate_judge_그대로다(root):
    _, text = sd.run(root, TODAY)
    for g in gate.judge(gate.measure(root, TODAY)):
        assert f"| {g.stage - 1}→{g.stage} | {g.label} | {g.value} | {g.threshold} | {g.verdict} |" in text


def test_관문은_이_보고를_포함해_센다(root):
    _, text = sd.run(root, TODAY)
    assert "| 자기진단 보고 연속 도착 | 1주 (1건) |" in text


def test_밀림_임박_루틴과_기준선_대비(root):
    _, text = sd.run(root, TODAY)
    assert "| pipeline-run | 파이프라인 실행 | 밀림 |" in text
    assert "| ark-refresh | ARK 갱신 | 임박 |" in text
    assert "price-collect" not in text.split("## ③")[0].split("## ②")[1]
    assert "| NG | 15 | ≤ 12 | 밖 |" in text and "| OK | 613 | ≥ 604 | 안 |" in text
    assert "s9g_ticker_detail.py 4" in text and "gas_sim.js" in text


def test_결정함_대기와_지난_7일_처리(root):
    _, text = sd.run(root, TODAY)
    assert "대기(사람 결정 전) 1행" in text
    assert "처리 1행" in text and "2026-10-03~2026-10-09" in text


def test_결정함_제안_행_규격(root):
    sd.run(root, TODAY)
    p = proposed(root)
    assert inbox.check_file(p, root) == []
    raw = p.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    got = rows(p)
    # 밀림만 — 임박은 보고에만
    assert len(got) == 1
    r = got[0]
    assert (r["source"], r["kind"], r["proposed_on"]) == ("self-diagnosis", "확인요청", TODAY.isoformat())
    assert "pipeline-run" in r["proposal"] and (root / r["evidence_path"]).is_file()
    assert set(got[0]) == set(inbox.PROPOSED_HEADER)  # 사람 열이 없다


def test_같은_날_다시_돌려도_행이_늘지_않고_보고는_같은_바이트(root):
    sd.run(root, TODAY)
    first_csv, first_md = proposed(root).read_bytes(), report(root).read_bytes()
    rc, _ = sd.run(root, TODAY)
    assert rc == 0
    assert proposed(root).read_bytes() == first_csv
    assert report(root).read_bytes() == first_md


def test_같은_날_파일이_있으면_덮지_않고_합친다(root):
    p = proposed(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    before = ("﻿proposed_on,source,ticker,kind,proposal,evidence_path\n"
              f"{TODAY.isoformat()},session,5706,확인요청,세션이 먼저 쓴 행,ops/ledgers/loop_health.json\n").encode()
    p.write_bytes(before)
    sd.run(root, TODAY)
    after = p.read_bytes()
    assert after.startswith(before)
    assert [r["source"] for r in rows(p)] == ["session", "self-diagnosis"]
    assert inbox.check_file(p, root) == []
    sd.run(root, TODAY)
    assert p.read_bytes() == after


def test_낡은_기계_산출물만_제안하고_사람_파일은_보고에만():
    inputs = {"웹": [
        {"key": "universe", "path": "ops/quant/universe_generated.csv", "asof": "2026-09-25", "age": 14,
         "stale": True, "note": "px_last 최대", "human": False},
        {"key": "priceonly", "path": "ops/ledgers/watchlist_priceonly.csv", "asof": "2026-09-26", "age": 13,
         "stale": True, "note": "가격일", "human": True},
        {"key": "run_summary", "path": "ops/quant/run_summary.json", "asof": "2026-10-02", "age": 7,
         "stale": False, "note": "measured_on", "human": False}],
        "연결상태": [{"name": "지표", "path": "ops/quant/sheet_export_generated.csv", "commit": "2026-09-20",
                   "age": 19, "stale": True, "note": ""},
                  {"name": "관심종목", "path": "x.csv", "commit": None, "age": None, "stale": None, "note": "파일 없음"}]}
    got = sd.proposals(TODAY, {"루틴": []}, inputs)
    assert [r["evidence_path"] for r in got] == ["ops/quant/universe_generated.csv",
                                                 "ops/quant/sheet_export_generated.csv"]
    assert all(len(r["proposal"]) <= inbox.PROPOSAL_MAX and "\n" not in r["proposal"] for r in got)


def test_입력이_없으면_미측정으로_적고_실패하지_않는다(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    rc, text = sd.run(empty, TODAY)
    assert rc == 0
    assert report(empty).is_file()
    assert "미측정 — loop_health.json 없음" in text
    assert "미측정 — run_summary.json 없음" in text
    assert "### 웹 대시보드 입력" in text and text.split("(build.json과 같은 계산)")[1].lstrip().startswith("미측정")
    assert "미측정 (파일 없음)" in text
    assert "처리 현황 미측정" in text
    assert not proposed(empty).exists()  # 낼 행이 없으면 빈 제안 파일을 만들지 않는다


def test_시트_연결상태는_파일의_마지막_커밋일(root):
    rel = "ops/quant/sheet_export_generated.csv"
    (root / rel).write_text("티커\nAAPL\n", encoding="utf-8")
    env = {**os.environ, "GIT_AUTHOR_DATE": "2026-09-20T12:00:00+09:00", "GIT_COMMITTER_DATE": "2026-09-20T12:00:00+09:00"}
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "x"]):
        subprocess.run(["git", *args], cwd=root, check=True, env=env, capture_output=True)
    _, text = sd.run(root, TODAY)
    assert f"| 지표 | {rel} | 2026-09-20 | 19 | 지연 |" in text
    assert any(r["evidence_path"] == rel for r in rows(proposed(root)))


EVERY_INPUT_IS_STALE_ON = date(2099, 1, 1)      # 어떤 입력도 이날엔 낡았다 — 실제 레포 시험의 기준일


def test_실제_레포_입력으로_웹_신선도를_잰다():
    # 쓰지 않는다(--dry-run) — 레포의 입력이 렌더러 계약을 지키는 한 웹 절이 「미측정」이 아니다
    # ★ 2026-11-12: 기준일을 2026-10-30으로 못 박았더니 시세가 그날보다 새로워지자(11-12) 「낡음」 줄이 안 나와 이 시험이 main에서
    #   빨갛게 됐다. 아주 먼 미래를 기준일로 삼으면 입력이 얼마나 새로워도 항상 낡게 되어 「낡음 줄이 보고에 적힌다」만 시험한다.
    rc, text = sd.run(ROOT, EVERY_INPUT_IS_STALE_ON, dry_run=True)
    assert rc == 0
    web = text.split("### 웹 대시보드 입력")[1].split("###")[0]
    assert "| universe |" in web and not web.lstrip().startswith("미측정")
    # 시세 입력(build.json price_inputs)도 기계 산출물로 센다 — 빠지면 시세가 멈춰도 보고가 조용하다(PR #101 Codex 리뷰)
    for key, path in (("daily_prices", "ops/prices/daily_prices.csv"),
                      ("long_history", "ops/prices/prices_long_history.csv")):
        assert f"| {key} | {path} |" in web
        assert f"입력 {path} 기준일" in text.split("## ⑥")[1]


# ── 워크플로 구조 ─────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def wf() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_Run_pipeline이_끝나면_성공_실패_무관하게_뜬다(wf):
    on = wf.get("on", wf.get(True))
    assert on["workflow_run"]["workflows"] == ["Run pipeline"]
    assert on["workflow_run"]["types"] == ["completed"]
    assert on["workflow_run"]["branches"] == ["main"]
    assert "workflow_dispatch" in on
    assert "push" not in on and "schedule" not in on and "pull_request" not in on
    assert "conclusion ==" not in wf["jobs"]["report"]["if"]


def test_권한_줄세우기_체크아웃(wf):
    assert wf["permissions"] == {"contents": "write"}
    assert wf["concurrency"] == {"group": "self-diagnosis", "cancel-in-progress": False}
    co = next(s for s in wf["jobs"]["report"]["steps"] if s.get("uses", "").startswith("actions/checkout@"))
    assert co["with"]["ref"] == "main" and co["with"]["fetch-depth"] == 0


def test_커밋은_스크립트에서만(wf):
    body = "\n".join(s["run"] for s in wf["jobs"]["report"]["steps"] if "run" in s)
    assert "bash tools/self_diagnosis_bot.sh" in body
    assert "git commit" not in body and "git push" not in body and "git add" not in body
    step = next(s for s in wf["jobs"]["report"]["steps"] if "run" in s and "self_diagnosis_bot" in s["run"])
    assert "workflow_run.conclusion" in step["env"]["PIPELINE_CONCLUSION"]


def test_rescan_ledger가_이_봇을_듣는다():
    rescan = yaml.safe_load((ROOT / ".github" / "workflows" / "rescan-ledger.yml").read_text(encoding="utf-8"))
    on = rescan.get("on", rescan.get(True))
    assert "Self diagnosis" in on["workflow_run"]["workflows"]


def test_씨앗_표에_보고_제안_경로_패턴이_있다():
    seed = json.loads((ROOT / "ops/ledgers/asset_meanings.seed.json").read_text(encoding="utf-8"))["항목"]
    pats = {r.get("경로패턴") for r in seed if r.get("경로패턴")}
    assert {"ops/analysis/self_diagnosis_*.md", "ops/ledgers/decision_inbox_proposed_*.csv"} <= pats


# ── 봇 셸을 실제로 돌린다 ─────────────────────────────────────────────────────
FAKE = r'''
import os, subprocess, sys
from pathlib import Path
who, args = sys.argv[1], sys.argv[2:]
if who == "diag":
    if os.environ.get("FAKE_DIAG_SAME"):
        sys.exit(0)
    Path("ops/analysis").mkdir(parents=True, exist_ok=True)
    Path("ops/analysis/self_diagnosis_20261009.md").write_text("# 보고 " + os.environ.get("PIPELINE_CONCLUSION", "") + "\n", encoding="utf-8")
    if os.environ.get("FAKE_EXTRA"):
        Path("README.md").write_text("보고 말고 다른 것도 건드렸다\n", encoding="utf-8")
    if os.environ.get("FAKE_PROPOSE"):
        Path("ops/ledgers/decision_inbox_proposed_20261009.csv").write_text("x\n", encoding="utf-8")
    hook = os.environ.get("FAKE_ON_FIRST")
    state = Path(os.environ["FAKE_STATE"])
    if hook and not state.exists():
        state.write_text("1")
        os.system(hook)
    times = int(os.environ.get("FAKE_REJECT_TIMES", "0"))      # 앞 N번의 diag마다 다른 봇이 먼저 push한다
    counter = Path(os.environ["FAKE_STATE"] + "_n")
    done = int(counter.read_text()) if counter.exists() else 0
    if done < times:
        counter.write_text(str(done + 1))
        os.system(os.environ["FAKE_REJECT_HOOK"].replace("@N@", str(done)))
    sys.exit(0)
if who == "tag":
    if args[0] == "scan":
        if not os.environ.get("FAKE_DIAG_SAME"):
            # 진짜 스캔처럼 git ls-files로 센다 — 보고가 스테이지되지 않았으면 원장에 안 들어간다
            seen = subprocess.run(["git", "ls-files", "ops/analysis"], capture_output=True, text=True).stdout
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
    (work / "ops/ledgers/assets.jsonl").write_text("옛 지문\n", encoding="utf-8")
    (work / "README.md").write_text("처음\n", encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "init")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "main")
    fake = tmp_path / "fake.py"
    fake.write_text(FAKE, encoding="utf-8")
    return {"tmp": tmp_path, "remote": remote, "work": work, "fake": fake}


def run_bot(repo: dict[str, Path], **env: str) -> subprocess.CompletedProcess:
    py = f"{sys.executable} {repo['fake']}"
    full = {**os.environ, "SELF_DIAG_CLI": f"{py} diag", "TAG_CLI": f"{py} tag", "SEED_CLI": f"{py} seed",
            "INBOX_CLI": f"{py} inbox", "SELF_DIAG_BRANCH": "main", "PIPELINE_CONCLUSION": "failure",
            "FAKE_STATE": str(repo["tmp"] / "hook_done"), "SELF_DIAG_RETRY_SLEEP": "0",
            "GIT_AUTHOR_NAME": "github-actions[bot]", "GIT_COMMITTER_NAME": "github-actions[bot]",
            "GIT_AUTHOR_EMAIL": "bot@example.invalid", "GIT_COMMITTER_EMAIL": "bot@example.invalid", **env}
    return subprocess.run(["bash", str(BOT)], cwd=repo["work"], env=full, capture_output=True, text=True,
                          timeout=60, check=False)


def remote_log(repo) -> list[str]:
    return git(repo["remote"], "log", "--format=%s", "main").splitlines()


def head_files(repo) -> list[str]:
    return sorted(git(repo["remote"], "show", "--name-only", "--format=", "main").split())


def test_봇이_보고_원장만_커밋하고_표식을_단다(repo):
    r = run_bot(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    log = remote_log(repo)
    assert len(log) == 2 and MARK in log[0] and "[skip ci]" in log[0] and "self_diagnosis_20261009.md" in log[0]
    assert head_files(repo) == ["ops/analysis/self_diagnosis_20261009.md", "ops/ledgers/assets.jsonl"]
    assert git(repo["remote"], "show", "main:ops/analysis/self_diagnosis_20261009.md") == "# 보고 failure\n"
    # 새 보고를 스캔 전에 스테이지했다 — 원장이 보고를 센다(CLAUDE.md 「추적 안 된 새 파일은 안 보인다」)
    assert "ops/analysis/self_diagnosis_20261009.md" in git(repo["remote"], "show", "main:ops/ledgers/assets.jsonl")


def test_제안_파일도_검사를_넘으면_함께_커밋한다(repo):
    r = run_bot(repo, FAKE_PROPOSE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ops/ledgers/decision_inbox_proposed_20261009.csv" in head_files(repo)


def test_제안_파일이_검사를_못_넘으면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_PROPOSE="1", FAKE_INBOX_RC="1")
    assert r.returncode == 1
    assert "규격" in r.stdout
    assert remote_log(repo) == ["init"]


def test_허용_경로_밖_파일이_바뀌면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_EXTRA="1")
    assert r.returncode == 1
    assert "허용 경로 밖" in r.stdout
    assert remote_log(repo) == ["init"]


def test_verify_NG면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_VERIFY_RC="1")
    assert r.returncode == 1
    assert "의미" in r.stdout
    assert remote_log(repo) == ["init"]


def test_바뀐_것이_없으면_커밋하지_않는다(repo):
    r = run_bot(repo, FAKE_DIAG_SAME="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert remote_log(repo) == ["init"]


def test_push가_거절되면_main_최신에서_한_번만_다시_만든다(repo):
    other = repo["tmp"] / "other"
    hook = (f"git clone -q {repo['remote']} {other} && cd {other} && mkdir -p ops/quant && "
            f"printf 'x' > ops/quant/run_summary.json && git add -A && "
            f"git -c user.name=o -c user.email=o@example.invalid commit -q -m '파이프라인 봇' && git push -q origin main")
    r = run_bot(repo, FAKE_ON_FIRST=hook)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "재시도" in r.stdout
    log = remote_log(repo)
    assert log[1] == "파이프라인 봇" and MARK in log[0] and len(log) == 3
    assert head_files(repo) == ["ops/analysis/self_diagnosis_20261009.md", "ops/ledgers/assets.jsonl"]


def _reject_hook(repo) -> str:
    """diag가 돌 때마다 다른 봇이 main에 먼저 push한 상황을 만든다(@N@ = 몇 번째인지)."""
    other = repo["tmp"] / "other@N@"
    return (f"git clone -q {repo['remote']} {other} && cd {other} && mkdir -p ops/quant && "
            f"printf 'x' > ops/quant/run_@N@.json && git add -A && "
            f"git -c user.name=o -c user.email=o@example.invalid commit -q -m '다른 봇 @N@' && git push -q origin main")


def test_push가_연달아_거절돼도_기본_네_번까지_다시_만들어_성공한다(repo):
    # 11-06 실패 재현: 같은 몇 초에 다른 봇이 몰려 한 번이 아니라 세 번 거절되는 경우
    r = run_bot(repo, FAKE_REJECT_TIMES="3", FAKE_REJECT_HOOK=_reject_hook(repo))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "재시도 3회" in r.stdout and r.stdout.count("push 거절") == 3
    log = remote_log(repo)
    assert MARK in log[0] and log[1:4] == ["다른 봇 2", "다른 봇 1", "다른 봇 0"] and len(log) == 5
    assert head_files(repo) == ["ops/analysis/self_diagnosis_20261009.md", "ops/ledgers/assets.jsonl"]


def test_시도_횟수를_넘게_거절되면_사람이_보도록_실패한다(repo):
    r = run_bot(repo, FAKE_REJECT_TIMES="9", FAKE_REJECT_HOOK=_reject_hook(repo), SELF_DIAG_PUSH_TRIES="3")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "3번 거절" in r.stdout + r.stderr and "사람이 봐야" in r.stdout + r.stderr
    assert all(MARK not in s for s in remote_log(repo))          # 반쯤 만든 커밋이 원격에 남지 않는다


def test_다시_만들어_보니_바뀐_것이_없으면_커밋하지_않고_성공한다(repo):
    # 다른 봇이 같은 보고를 먼저 올린 경우 — 재시도에서 diff가 비면 조용히 끝난다
    hook = (f"git clone -q {repo['remote']} {repo['tmp']}/o2 && cd {repo['tmp']}/o2 && mkdir -p ops/analysis && "
            f"printf '# 보고 failure\\n' > ops/analysis/self_diagnosis_20261009.md && "
            f"printf '지문\\nops/analysis/self_diagnosis_20261009.md\\n' > ops/ledgers/assets.jsonl && git add -A && "
            f"git -c user.name=o -c user.email=o@example.invalid commit -q -m '같은 보고' && git push -q origin main")
    r = run_bot(repo, FAKE_ON_FIRST=hook)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "바뀐 것이 없습니다" in r.stdout
    assert all(MARK not in s for s in remote_log(repo))
