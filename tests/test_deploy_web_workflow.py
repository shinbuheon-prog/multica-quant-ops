"""웹 배포 워크플로(.github/workflows/deploy-web.yml) 구조 검사 — W1-2.

설계도 §3-2(워크플로) · §3-3(비공개 확인) · §17 ⑦(성공 조건 · 중복 방지)이 워크플로 파일에 실제로 들어
있는지 센다. Actions를 돌리는 시험이 아니다 — 파일 구조(트리거 · 조건 · 필수 단계 · 순서)와, 비공개 확인
단계의 셸 본문을 가짜 curl로 실행해 상태 코드별 판정만 본다.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "deploy-web.yml"
PIPELINE = ROOT / ".github" / "workflows" / "run-pipeline.yml"


@pytest.fixture(scope="module")
def wf() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def steps(wf) -> list[dict]:
    return wf["jobs"]["deploy"]["steps"]


def triggers(wf: dict) -> dict:
    # PyYAML(YAML 1.1)은 키 `on`을 True로 읽는다
    return wf.get("on", wf.get(True))


def step_index(steps: list[dict], needle: str) -> int:
    hits = [i for i, s in enumerate(steps)
            if needle in s.get("run", "") or needle in s.get("uses", "") or needle in s.get("name", "")]
    assert hits, f"단계를 못 찾음: {needle}"
    return hits[0]


# ── 트리거 ───────────────────────────────────────────────────────────────────
def test_workflow_run_은_run_pipeline_완료에만(wf):
    t = triggers(wf)["workflow_run"]
    pipeline_name = yaml.safe_load(PIPELINE.read_text(encoding="utf-8"))["name"]
    assert t["workflows"] == [pipeline_name]
    assert t["types"] == ["completed"]


def test_push_는_렌더러와_web_경로만_그리고_main만(wf):
    p = triggers(wf)["push"]
    assert sorted(p["paths"]) == ["tools/build_web_dash.py", "web/**"]
    assert p["branches"] == ["main"]


def test_수동_실행과_강제_입력이_있고_예약은_없다(wf):
    t = triggers(wf)
    assert "workflow_dispatch" in t
    assert t["workflow_dispatch"]["inputs"]["force"]["type"] == "boolean"
    assert "schedule" not in t


# ── 성공 조건 · 중복 방지 (§17 ⑦) ─────────────────────────────────────────────
def test_workflow_run_은_success_일_때만(wf):
    cond = wf["jobs"]["deploy"]["if"]
    assert "github.event.workflow_run.conclusion == 'success'" in cond
    # push · 수동은 막지 않는다
    assert "github.event_name != 'workflow_run'" in cond


def test_concurrency_그룹이_있고_진행중_배포는_끊지_않는다(wf):
    c = wf["concurrency"]
    assert c["group"] == "deploy-web"
    assert c["cancel-in-progress"] is False


def test_권한은_읽기만(wf):
    assert wf["permissions"] == {"contents": "read"}


def test_입력해시가_같으면_빌드_배포_확인을_건너뛴다(steps):
    plan = next(s for s in steps if s.get("id") == "plan")
    assert "CACHE_HIT" in plan["env"] and "FORCE" in plan["env"]
    # 표식 조회는 키에 input_sha와 렌더러 해시를 넣는다
    prev = next(s for s in steps if s.get("id") == "prev")
    assert prev["with"]["lookup-only"] is True
    assert "steps.sha.outputs.input_sha" in prev["with"]["key"]
    assert "steps.sha.outputs.renderer" in prev["with"]["key"]
    gated = [next(s for s in steps if s.get("name") == "빌드"),
             steps[step_index(steps, "wrangler pages deploy")],
             steps[step_index(steps, "curl -sI")],
             steps[step_index(steps, "actions/cache/save")]]
    for s in gated:
        assert s["if"] == "steps.plan.outputs.deploy == 'true'", f"건너뛰기 조건 없음: {s.get('name')}"


def test_표식은_배포와_확인이_통과한_뒤에만_저장된다(steps):
    save = step_index(steps, "actions/cache/save")
    assert save > step_index(steps, "wrangler pages deploy")
    assert save > step_index(steps, "curl -sI")
    s = steps[save]
    assert "always()" not in s["if"] and "failure()" not in s["if"]  # 기본 success() — 앞 단계 실패 시 안 남는다


def test_입력해시_계산에_시각과_커밋을_섞지_않는다():
    # 해시 계산은 build_web_dash.input_sha가 한다 — 워크플로가 시각·SHA를 더하지 않는다
    text = WORKFLOW.read_text(encoding="utf-8")
    sha_block = text.split("입력 해시 계산", 1)[1].split("직전 배포와 같은지", 1)[0]
    for banned in ("github.sha", "date ", "built_at", "git_sha", "github.run"):
        assert banned not in sha_block


# ── 필수 단계와 순서 (§3-2) ───────────────────────────────────────────────────
def test_필수_단계가_순서대로_있다(steps):
    order = [
        step_index(steps, "actions/checkout"),
        step_index(steps, "tools/build_web_dash.py --check"),
        next(i for i, s in enumerate(steps) if s.get("name") == "빌드"),
        step_index(steps, "wrangler pages deploy"),
        step_index(steps, "curl -sI"),
    ]
    assert order == sorted(order) and len(set(order)) == 5


def test_배포는_web_dist_를_운영_브랜치로_올린다(steps):
    run = steps[step_index(steps, "wrangler pages deploy")]["run"]
    # 버전을 못 박아 쓴다(wrangler@4) — 뜻밖의 메이저 변경으로 배포가 깨지지 않게
    assert re.search(r"npx --yes wrangler@\d+ pages deploy web/dist ", run)
    assert '--project-name "$CF_PAGES_PROJECT"' in run
    assert "--branch main" in run


# ── 비공개 확인 (§3-3) ────────────────────────────────────────────────────────
def curl_step(steps: list[dict]) -> dict:
    return steps[step_index(steps, "curl -sI")]


def run_private_check(tmp_path: Path, steps: list[dict], codes: list[str]) -> subprocess.CompletedProcess:
    """가짜 curl이 codes를 차례로 돌려주는 상태로 비공개 확인 단계의 셸 본문을 실행한다."""
    tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # 같은 tmp_path로 여러 번 불러도 겹치지 않게
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    counter = tmp_path / "n"
    counter.write_text("0")
    seq = tmp_path / "codes"
    seq.write_text("\n".join(codes) + "\n")
    fake = bin_dir / "curl"
    fake.write_text(
        "#!/bin/sh\n"
        f'n=$(cat "{counter}"); n=$((n+1)); echo $n > "{counter}"\n'
        f'code=$(sed -n "${{n}}p" "{seq}"); [ -z "$code" ] && code=$(tail -n 1 "{seq}")\n'
        'echo "$code"\n'
        'echo "curl 오류 https://비밀.example" >&2\n'
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    sleep = bin_dir / "sleep"
    sleep.write_text("#!/bin/sh\nexit 0\n")
    sleep.chmod(sleep.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "WEB_DASH_URL": "https://비밀.example"}
    return subprocess.run(["bash", "-e", "-c", curl_step(steps)["run"]], env=env, capture_output=True,
                          text=True, timeout=30)


@pytest.mark.parametrize("code", ["302", "401", "403"])
def test_비공개_확인_302_401_403_은_통과(tmp_path, steps, code):
    r = run_private_check(tmp_path, steps, [code])
    assert r.returncode == 0, r.stdout + r.stderr


def test_비공개_확인_200_은_실패(tmp_path, steps):
    r = run_private_check(tmp_path, steps, ["200"])
    assert r.returncode == 1
    assert "Access가 꺼져" in r.stdout


@pytest.mark.parametrize("code", ["404", "500", "301", "000"])
def test_비공개_확인_그_밖의_응답과_연결실패는_통과가_아니다(tmp_path, steps, code):
    assert run_private_check(tmp_path, steps, [code]).returncode == 1


def test_비공개_확인_연결실패는_재시도하고_뒤에_302면_통과(tmp_path, steps):
    assert run_private_check(tmp_path, steps, ["000", "000", "302"]).returncode == 0


def test_비공개_확인은_주소와_응답_머리를_로그에_찍지_않는다(tmp_path, steps):
    for codes in (["302"], ["200"], ["000"]):
        r = run_private_check(tmp_path, steps, codes)
        assert "비밀.example" not in r.stdout + r.stderr


def test_비공개_확인은_리다이렉트를_따라가지_않고_인증을_싣지_않는다(steps):
    run = curl_step(steps)["run"]
    assert "curl -sI" in run
    assert " -L" not in run and "--location" not in run
    for banned in ("Authorization", "CLOUDFLARE_API_TOKEN", "-H ", "--cookie", "-u "):
        assert banned not in run


# ── 값을 로그에 찍지 않는다 ───────────────────────────────────────────────────
SECRETS = ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID")
VARS = ("CF_PAGES_PROJECT", "WEB_DASH_URL")


def test_secret_variable_이름이_설계와_같다():
    text = WORKFLOW.read_text(encoding="utf-8")
    for name in SECRETS:
        assert f"secrets.{name}" in text
    for name in VARS:
        assert f"vars.{name}" in text


def test_run_본문에_표현식을_직접_쓰지_않는다(steps):
    # ${{ secrets.* }}를 run에 끼우면 셸 문자열로 풀려 로그·명령줄에 새기 쉽다 — env로만 받는다
    for s in steps:
        assert "${{" not in s.get("run", ""), s.get("name")


def test_secret_은_쓰는_단계의_env에만_있다(steps):
    for s in steps:
        for value in (s.get("env") or {}).values():
            if "secrets." in str(value):
                assert s["name"] in ("배포 설정이 채워져 있는지 본다", "배포 (wrangler pages deploy)")
    # with: 로 넘기지 않는다
    for s in steps:
        assert "secrets." not in str(s.get("with", ""))


def test_값을_찍는_명령이_없다(steps):
    names = SECRETS + VARS
    for s in steps:
        run = s.get("run", "")
        assert "set -x" not in run and "env |" not in run and "printenv" not in run
        for line in run.splitlines():
            if line.lstrip().startswith(("echo", "printf", "tee")):
                for n in names:
                    assert f"${n}" not in line and f"${{{n}}}" not in line, line


def test_설정_확인_단계는_이름만_말한다(tmp_path, steps):
    s = steps[step_index(steps, "비어 있는 설정")]
    env = {**os.environ, "CLOUDFLARE_API_TOKEN": "", "CLOUDFLARE_ACCOUNT_ID": "acc-비밀값",
           "CF_PAGES_PROJECT": "proj-비밀값", "WEB_DASH_URL": "https://url-비밀값.example"}
    r = subprocess.run(["bash", "-e", "-c", s["run"]], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 1
    assert "CLOUDFLARE_API_TOKEN" in r.stdout
    assert "비밀값" not in r.stdout + r.stderr
    ok = {**env, "CLOUDFLARE_API_TOKEN": "tok-비밀값"}
    assert subprocess.run(["bash", "-e", "-c", s["run"]], env=ok, capture_output=True,
                          text=True, timeout=30).returncode == 0
    bad = {**ok, "WEB_DASH_URL": "http://평문.example"}
    assert subprocess.run(["bash", "-e", "-c", s["run"]], env=bad, capture_output=True,
                          text=True, timeout=30).returncode == 1


# ── 산출물은 레포에 남기지 않는다 ─────────────────────────────────────────────
def test_빌드_산출물은_gitignore_에_있다():
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "web/dist/" in lines
