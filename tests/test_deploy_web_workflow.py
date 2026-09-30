"""웹 배포 워크플로(.github/workflows/deploy-web.yml) 구조 검사 — W1-2.

설계도 §3-2(워크플로) · §3-3(비공개 확인) · §17 ⑦(성공 조건 · 중복 방지)이 워크플로 파일에 실제로 들어
있는지 센다. Actions를 돌리는 시험이 아니다 — 파일 구조(트리거 · 조건 · 필수 단계 · 순서)와, job의 if 식을
이벤트별로 평가한 결과, 배포 전 공개 확인·배포 후 비공개 확인 단계의 셸 본문을 가짜 curl로 실행해 상태 코드별
판정만 본다. 표식 캐시(같은 날 겹친 트리거를 건너뜀)는 키 구성만 본다 — 캐시 적중은 Actions에서만 확인된다.
"""

from __future__ import annotations

import importlib.util
import os
import re
import stat
import sys
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "deploy-web.yml"
PIPELINE = ROOT / ".github" / "workflows" / "run-pipeline.yml"
VERIFY_TAGS = ROOT / ".github" / "workflows" / "verify-tags.yml"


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


def test_수동_실행과_강제_입력이_있다(wf):
    t = triggers(wf)
    assert "workflow_dispatch" in t
    assert t["workflow_dispatch"]["inputs"]["force"]["type"] == "boolean"


def test_예약은_하루_한_번_하나만(wf):
    sched = triggers(wf)["schedule"]
    assert len(sched) == 1
    minute, hour, dom, month, dow = sched[0]["cron"].split()
    # 분·시는 고정 숫자 하나, 나머지는 매일 — 하루 1회보다 잦게 돌지 않는다
    assert minute.isdigit() and hour.isdigit()
    assert (dom, month, dow) == ("*", "*", "*")


# ── 성공 조건 · main 한정 (§17 ⑦) ─────────────────────────────────────────────
def eval_if(expr: str, *, event: str, ref: str = "refs/heads/main",
            conclusion: str | None = None, head_branch: str | None = None) -> bool:
    """job의 if 식(&& || == != 와 github.* 문맥만 쓴다)을 파이썬으로 옮겨 평가한다."""
    ctx = {
        "github.event_name": event,
        "github.ref": ref,
        "github.event.workflow_run.conclusion": conclusion,
        "github.event.workflow_run.head_branch": head_branch,
    }
    py = " ".join(expr.split())
    names = set(re.findall(r"github(?:\.\w+)+", py))
    assert names <= set(ctx), f"시험이 모르는 문맥: {names - set(ctx)}"
    py = re.sub(r"github(?:\.\w+)+", lambda m: f"ctx[{m.group(0)!r}]", py)
    py = py.replace("&&", " and ").replace("||", " or ")
    return bool(eval(py, {"__builtins__": {}}, {"ctx": ctx}))  # noqa: S307 — 워크플로 자기 식만


MAIN, FEATURE = "refs/heads/main", "refs/heads/claude/other"
IF_CASES = [
    # (설명, 인자, 배포 여부)
    ("run-pipeline 성공 · main", dict(event="workflow_run", conclusion="success", head_branch="main"), True),
    ("run-pipeline 실패 · main", dict(event="workflow_run", conclusion="failure", head_branch="main"), False),
    ("run-pipeline 취소 · main", dict(event="workflow_run", conclusion="cancelled", head_branch="main"), False),
    ("run-pipeline 성공 · 다른 브랜치", dict(event="workflow_run", conclusion="success", head_branch="claude/x"), False),
    ("push main", dict(event="push", ref=MAIN), True),
    ("push 다른 브랜치", dict(event="push", ref=FEATURE), False),
    ("수동 main", dict(event="workflow_dispatch", ref=MAIN), True),
    ("수동 다른 브랜치", dict(event="workflow_dispatch", ref=FEATURE), False),
    ("예약 main", dict(event="schedule", ref=MAIN), True),
]


@pytest.mark.parametrize("why,args,expected", IF_CASES, ids=[c[0] for c in IF_CASES])
def test_배포_조건_식을_평가하면(wf, why, args, expected):
    assert eval_if(wf["jobs"]["deploy"]["if"], **args) is expected, why


def test_배포_조건에_필요한_문구가_그대로_있다(wf):
    cond = " ".join(wf["jobs"]["deploy"]["if"].split())
    assert "github.event.workflow_run.conclusion == 'success'" in cond
    assert "github.event.workflow_run.head_branch == 'main'" in cond
    assert "github.ref == 'refs/heads/main'" in cond


def test_concurrency_그룹이_있고_진행중_배포는_끊지_않는다(wf):
    c = wf["concurrency"]
    assert c["group"] == "deploy-web"
    assert c["cancel-in-progress"] is False


def test_권한은_읽기만(wf):
    assert wf["permissions"] == {"contents": "read"}


def named(steps: list[dict], prefix: str) -> dict:
    hits = [s for s in steps if s.get("name", "").startswith(prefix)]
    assert len(hits) == 1, f"{prefix!r} 단계가 {len(hits)}개"
    return hits[0]


def test_건너뛰기_조건이_빌드_두_확인_배포_표식_저장에_걸린다(steps):
    gated = [named(steps, "빌드"),
             named(steps, "배포 전 공개 확인"),
             steps[step_index(steps, "wrangler pages deploy")],
             named(steps, "배포 후 비공개 확인"),
             steps[step_index(steps, "actions/cache/save")]]
    for s in gated:
        assert s["if"] == "steps.plan.outputs.deploy == 'true'", f"건너뛰기 조건 없음: {s.get('name')}"


MARKER_PREFIX = "web-deployed-v3-"


def test_표식은_가장_최근_것을_복원해_지금_운영_중인_배포를_뜻한다(steps):
    prev = next(s for s in steps if s.get("id") == "prev")
    assert prev["uses"].startswith("actions/cache/restore@")
    w = prev["with"]
    # 저장된 적 없는 키(run_id로 유일) → 항상 미적중, 접두사 복원이 가장 최근 표식을 고른다
    assert w["key"].startswith(MARKER_PREFIX + "probe-") and "github.run_id" in w["key"]
    assert w["restore-keys"].strip() == MARKER_PREFIX
    assert "lookup-only" not in w  # 내용(지문)을 읽어야 하므로 조회만 하지 않는다
    # 조회 키에 입력·렌더러·날짜를 넣지 않는다 — 넣으면 A→B→A에서 A의 옛 표식이 적중한다
    for banned in ("input_sha", "renderer", "today"):
        assert banned not in w["key"]


def test_표식은_배포마다_유일한_키로_저장된다(steps):
    save = steps[step_index(steps, "actions/cache/save")]["with"]
    assert save["key"].startswith(MARKER_PREFIX)
    assert "github.run_id" in save["key"] and "github.run_attempt" in save["key"]
    for banned in ("input_sha", "renderer", "today"):
        assert banned not in save["key"]
    assert save["path"] == ".deploy-marker"


def test_지문은_입력해시_렌더러해시_UTC날짜로_이루어진다(steps):
    sha = next(s for s in steps if s.get("id") == "sha")
    assert 'echo "fingerprint=$input_sha.$RENDERER_HASH.$TODAY"' in sha["run"]


def run_shell(step: dict, cwd: Path, env_extra: dict[str, str]) -> subprocess.CompletedProcess:
    env = {**os.environ, "GITHUB_OUTPUT": str(cwd / "out.txt"), "GITHUB_STEP_SUMMARY": str(cwd / "sum.txt"),
           **env_extra}
    (cwd / "out.txt").write_text("")
    (cwd / "sum.txt").write_text("")
    return subprocess.run(["bash", "-e", "-c", step["run"]], cwd=cwd, env=env, capture_output=True,
                          text=True, timeout=30)


def plan_deploy(tmp_path: Path, steps: list[dict], *, marker: str | None, current: str,
                force: str = "") -> str:
    cwd = Path(tempfile.mkdtemp(dir=tmp_path))
    if marker is not None:
        (cwd / ".deploy-marker").mkdir()
        (cwd / ".deploy-marker" / "fingerprint.txt").write_text(marker + "\n")
    plan = next(s for s in steps if s.get("id") == "plan")
    r = run_shell(plan, cwd, {"FINGERPRINT": current, "FORCE": force, "INPUT_SHA": "a" * 40})
    assert r.returncode == 0, r.stdout + r.stderr
    out = (cwd / "out.txt").read_text()
    assert out.strip() in ("deploy=true", "deploy=false")
    return out.strip().split("=")[1]


A, B = "sha-A.render-1.2026-09-30", "sha-B.render-1.2026-09-30"


def test_표식이_없으면_배포한다(tmp_path, steps):
    assert plan_deploy(tmp_path, steps, marker=None, current=A) == "true"


def test_표식이_비어_있으면_배포한다(tmp_path, steps):
    assert plan_deploy(tmp_path, steps, marker="", current=A) == "true"


def test_지금_운영_중인_것과_지문이_같으면_건너뛴다(tmp_path, steps):
    assert plan_deploy(tmp_path, steps, marker=A, current=A) == "false"


def test_롤백_A에서_B로_배포한_뒤_A로_되돌리면_다시_배포한다(tmp_path, steps):
    # 마지막으로 성공한 배포의 표식은 B다. 지금 입력이 옛 A로 돌아왔으면 A는 배포돼야 한다
    assert plan_deploy(tmp_path, steps, marker=B, current=A) == "true"


def test_날짜만_다르면_다시_배포한다(tmp_path, steps):
    assert plan_deploy(tmp_path, steps, marker="sha-A.render-1.2026-09-29", current=A) == "true"


def test_force_는_같은_지문이어도_배포한다(tmp_path, steps):
    assert plan_deploy(tmp_path, steps, marker=A, current=A, force="true") == "true"
    assert plan_deploy(tmp_path, steps, marker=A, current=A, force="false") == "false"


def test_표식_기록_단계는_지문을_그대로_적는다(tmp_path, steps):
    cwd = Path(tempfile.mkdtemp(dir=tmp_path))
    r = run_shell(named(steps, "배포 표식 남기기"), cwd, {"FINGERPRINT": A, "INPUT_SHA": "b" * 40})
    assert r.returncode == 0, r.stdout + r.stderr
    assert (cwd / ".deploy-marker" / "fingerprint.txt").read_text().strip() == A


def test_오늘은_한_번_UTC로_정해_검사_해시_빌드가_같은_날을_본다(steps):
    today = next(s for s in steps if s.get("id") == "today")
    assert "date -u" in today["run"]
    order = [steps.index(today), step_index(steps, "tools/build_web_dash.py --check")]
    assert order == sorted(order)
    check = steps[step_index(steps, "tools/build_web_dash.py --check")]
    assert '--today "$TODAY"' in check["run"] and "steps.today.outputs.today" in check["env"]["TODAY"]
    sha = next(s for s in steps if s.get("id") == "sha")
    assert "steps.today.outputs.today" in sha["env"]["TODAY"] and 'os.environ["TODAY"]' in sha["run"]
    build = named(steps, "빌드")
    assert '--today "$TODAY"' in build["run"] and "steps.today.outputs.today" in build["env"]["TODAY"]


def test_표식은_배포와_두_확인이_통과한_뒤에만_저장된다(steps):
    save = step_index(steps, "actions/cache/save")
    assert save > step_index(steps, "wrangler pages deploy")
    assert save > step_index(steps, "배포 후 비공개 확인")
    s = steps[save]
    assert "always()" not in s["if"] and "failure()" not in s["if"]  # 기본 success() — 앞 단계 실패 시 안 남는다


def test_입력해시_계산에_시각과_커밋을_섞지_않는다(steps):
    # 해시 계산은 build_web_dash.input_sha가 한다 — 워크플로가 시각·SHA를 더하지 않는다
    sha = next(s for s in steps if s.get("id") == "sha")
    body = sha["run"] + " ".join(str(v) for v in sha["env"].values())
    for banned in ("github.sha", "$(date", "built_at", "git_sha", "github.run", "datetime.now"):
        assert banned not in body


# ── 필수 단계와 순서 (§3-2) ───────────────────────────────────────────────────
def test_필수_단계가_순서대로_있다(steps):
    order = [
        step_index(steps, "actions/checkout"),
        step_index(steps, "tools/build_web_dash.py --check"),
        next(i for i, s in enumerate(steps) if s.get("name") == "빌드"),
        step_index(steps, "배포 전 공개 확인"),
        step_index(steps, "wrangler pages deploy"),
        step_index(steps, "배포 후 비공개 확인"),
    ]
    assert order == sorted(order) and len(set(order)) == 6


def test_배포_전_확인이_실패하면_배포에_이르지_못한다(steps):
    pre = named(steps, "배포 전 공개 확인")
    deploy = steps[step_index(steps, "wrangler pages deploy")]
    assert not pre.get("continue-on-error")
    # 배포 단계는 「앞 단계가 성공했을 때」(기본 success())만 돈다 — always()·failure() 등으로 우회하지 않는다
    assert deploy["if"] == "steps.plan.outputs.deploy == 'true'"
    assert not deploy.get("continue-on-error")


def test_배포는_web_dist_를_운영_브랜치로_올린다(steps):
    run = steps[step_index(steps, "wrangler pages deploy")]["run"]
    # 버전을 못 박아 쓴다(wrangler@4) — 뜻밖의 메이저 변경으로 배포가 깨지지 않게
    assert re.search(r"npx --yes wrangler@\d+ pages deploy web/dist ", run)
    assert '--project-name "$CF_PAGES_PROJECT"' in run
    assert "--branch main" in run


# ── 공개 확인 · 비공개 확인 (§3-3) — 배포 앞·뒤 같은 판정 ──────────────────────
CHECK_STEPS = ["배포 전 공개 확인", "배포 후 비공개 확인"]


def run_check(tmp_path: Path, step: dict, codes: list[str]) -> subprocess.CompletedProcess:
    """가짜 curl이 codes를 차례로 돌려주는 상태로 확인 단계의 셸 본문을 실행한다."""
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
    return subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True,
                          text=True, timeout=30)


@pytest.mark.parametrize("which", CHECK_STEPS)
@pytest.mark.parametrize("code", ["302", "401", "403"])
def test_확인_302_401_403_은_통과(tmp_path, steps, which, code):
    r = run_check(tmp_path, named(steps, which), [code])
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("which", CHECK_STEPS)
def test_확인_200_은_실패(tmp_path, steps, which):
    r = run_check(tmp_path, named(steps, which), ["200"])
    assert r.returncode == 1
    assert "Access가 꺼져" in r.stdout


def test_배포_전_확인의_200_실패는_배포하지_않는다고_말한다(tmp_path, steps):
    r = run_check(tmp_path, named(steps, "배포 전 공개 확인"), ["200"])
    assert r.returncode == 1 and "배포하지 않는다" in r.stdout


@pytest.mark.parametrize("which", CHECK_STEPS)
@pytest.mark.parametrize("code", ["404", "500", "301", "000"])
def test_확인_그_밖의_응답과_연결실패는_통과가_아니다(tmp_path, steps, which, code):
    assert run_check(tmp_path, named(steps, which), [code]).returncode == 1


@pytest.mark.parametrize("which", CHECK_STEPS)
def test_확인_연결실패는_재시도하고_뒤에_302면_통과(tmp_path, steps, which):
    assert run_check(tmp_path, named(steps, which), ["000", "000", "302"]).returncode == 0


@pytest.mark.parametrize("which", CHECK_STEPS)
def test_확인은_주소와_응답_머리를_로그에_찍지_않는다(tmp_path, steps, which):
    for codes in (["302"], ["200"], ["000"]):
        r = run_check(tmp_path, named(steps, which), codes)
        assert "비밀.example" not in r.stdout + r.stderr


@pytest.mark.parametrize("which", CHECK_STEPS)
def test_확인은_리다이렉트를_따라가지_않고_인증을_싣지_않는다(steps, which):
    run = named(steps, which)["run"]
    assert "curl -sI" in run
    assert " -L" not in run and "--location" not in run
    for banned in ("Authorization", "CLOUDFLARE_API_TOKEN", "-H ", "--cookie", "-u "):
        assert banned not in run


def test_확인_단계는_Variable_만_받고_Secret_은_받지_않는다(steps):
    for which in CHECK_STEPS:
        env = named(steps, which)["env"]
        assert list(env) == ["WEB_DASH_URL"]
        assert "vars.WEB_DASH_URL" in env["WEB_DASH_URL"]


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
    env = {**os.environ, "CLOUDFLARE_API_TOKEN": "", "CLOUDFLARE_ACCOUNT_ID": "acc-secretval",
           "CF_PAGES_PROJECT": "proj-비밀값", "WEB_DASH_URL": "https://url-비밀값.example"}
    r = subprocess.run(["bash", "-e", "-c", s["run"]], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 1
    assert "CLOUDFLARE_API_TOKEN" in r.stdout
    assert "비밀값" not in r.stdout + r.stderr and "secretval" not in r.stdout + r.stderr
    ok = {**env, "CLOUDFLARE_API_TOKEN": "tok-secretval"}
    assert subprocess.run(["bash", "-e", "-c", s["run"]], env=ok, capture_output=True,
                          text=True, timeout=30).returncode == 0
    bad = {**ok, "WEB_DASH_URL": "http://평문.example"}
    assert subprocess.run(["bash", "-e", "-c", s["run"]], env=bad, capture_output=True,
                          text=True, timeout=30).returncode == 1


# ── 산출물은 레포에 남기지 않는다 ─────────────────────────────────────────────
def test_빌드_산출물은_gitignore_에_있다():
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "web/dist/" in lines


# ── verify-tags.yml의 paths가 렌더러 시험이 읽는 파일을 빠짐없이 덮는다 (W1-3 리뷰 P2) ──────────────
def path_regex(glob: str) -> re.Pattern:
    """GitHub 경로 필터의 글롭: `**`는 `/`를 넘고 `*`는 넘지 않는다."""
    out, i = "", 0
    while i < len(glob):
        if glob[i:i + 2] == "**":
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile("^" + out + "$")


def load_renderer():
    spec = importlib.util.spec_from_file_location("build_web_dash_paths_check", ROOT / "tools" / "build_web_dash.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # @dataclass가 모듈을 찾는다
    spec.loader.exec_module(mod)
    return mod


def renderer_reads() -> list[str]:
    """렌더러 시험이 직접·간접으로 읽는 저장소 파일(코드에서 읽어 온다 — 손으로 적은 목록이 낡지 않게)."""
    mod = load_renderer()
    reads = [spec["path"] for spec in mod.INPUTS.values()]          # 입력 8개
    reads += [spec["path"] for spec in mod.OPTIONAL_INPUTS.values()]  # 선택 입력 3개(W1-4 퍼널 띠 — 레포 사본)
    reads += list(mod.GATE_FILES)                                     # 관문 집계 · input_sha
    reads += [str(p.relative_to(ROOT)) for p in sorted((ROOT / "web" / "templates").glob("*.html"))]
    reads += [
        "tools/build_web_dash.py",
        "tools/roadmap_gate.py",                       # gate_rows()가 불러 쓴다
        "ops/analysis/self_diagnosis_20260101.md",     # roadmap_gate가 이름의 날짜만 센다(이 이름은 글롭 확인용)
        ".gitignore",                                  # test_dist_is_gitignored (git check-ignore)
        "pyproject.toml", "tests/conftest.py",         # pytest 설정
        "tests/test_build_web_dash.py", "tests/test_deploy_web_workflow.py",
        ".github/workflows/deploy-web.yml", ".github/workflows/run-pipeline.yml", "requirements-dev.txt",
    ]
    return reads


@pytest.mark.parametrize("event", ["push", "pull_request"])
def test_verify_tags_paths가_렌더러_시험이_읽는_파일을_덮는다(event):
    wf = yaml.safe_load(VERIFY_TAGS.read_text(encoding="utf-8"))
    patterns = [path_regex(g) for g in triggers(wf)[event]["paths"]]
    missing = [rel for rel in renderer_reads() if not any(r.match(rel) for r in patterns)]
    assert not missing, f"verify-tags.yml {event}.paths에 빠진 파일: {missing}"


def test_paths_글롭_해석은_GitHub_규칙을_따른다():
    assert path_regex("web/templates/**").match("web/templates/base.html")
    assert path_regex("ops/analysis/self_diagnosis_*.md").match("ops/analysis/self_diagnosis_20260929.md")
    assert not path_regex("ops/analysis/self_diagnosis_*.md").match("ops/analysis/deep/self_diagnosis_1.md")
    assert not path_regex("ops/quant/*.csv").match("ops/quant/sub/x.csv")


# ── Secret 값 검사 (2026-09-30 첫 배포: 줄바꿈이 섞여 wrangler가 invalid header value로 실패) ──────────
SETTINGS_STEP = "배포 설정이 채워져 있는지 본다"
GOOD_ENV = {
    "CLOUDFLARE_API_TOKEN": "tok_Abc-123_XYZ",
    "CLOUDFLARE_ACCOUNT_ID": "0123456789abcdef0123456789abcdef",
    "CF_PAGES_PROJECT": "proj",
    "WEB_DASH_URL": "https://dash.example",
}


def run_settings(tmp_path: Path, steps: list[dict], **override: str) -> subprocess.CompletedProcess:
    cwd = Path(tempfile.mkdtemp(dir=tmp_path))
    return run_shell(named(steps, SETTINGS_STEP), cwd, {**GOOD_ENV, **override})


def test_설정_단계는_두_Secret_을_env로만_받는다(steps):
    step = named(steps, SETTINGS_STEP)
    for name in SECRETS:
        assert f"secrets.{name}" in step["env"][name]
    # 공백·줄바꿈·눈에 안 보이는 문자 검사가 본문에 들어 있다 — ASCII 인쇄 가능 범위 밖은 모두 거른다
    assert "33 <= ord(c) <= 126" in step["run"]
    for name in SECRETS:
        assert f'"{name}"' in step["run"]


def test_정상_값은_통과한다(tmp_path, steps):
    r = run_settings(tmp_path, steps)
    assert r.returncode == 0, r.stdout + r.stderr


BAD_SUFFIXES = {
    "뒤 줄바꿈": "\n", "뒤 CR": "\r", "뒤 CRLF": "\r\n", "앞 공백": " ", "앞 탭": "\t",
    "제로폭 공백": "​", "BOM": "﻿", "NBSP": " ", "중간 공백": "mid dle",
}


@pytest.mark.parametrize("secret", SECRETS)
@pytest.mark.parametrize("why", list(BAD_SUFFIXES))
def test_공백_줄바꿈_보이지_않는_문자가_섞인_Secret_은_이름만_알리고_실패한다(tmp_path, steps, secret, why):
    junk = BAD_SUFFIXES[why]
    base = GOOD_ENV[secret]
    value = junk + base if why.startswith("앞") else (base[:5] + junk + base[5:] if why == "중간 공백" else base + junk)
    r = run_settings(tmp_path, steps, **{secret: value})
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    assert secret in out
    other = next(n for n in SECRETS if n != secret)
    assert other not in out  # 문제 없는 Secret은 말하지 않는다
    assert base not in out and base[:5] not in out  # 값(조각)은 찍지 않는다
    assert "​" not in out and "﻿" not in out


def test_두_Secret_이_모두_나쁘면_두_이름을_모두_알린다(tmp_path, steps):
    r = run_settings(tmp_path, steps, CLOUDFLARE_API_TOKEN="a\n", CLOUDFLARE_ACCOUNT_ID="b ")
    assert r.returncode == 1
    assert all(n in r.stdout for n in SECRETS)


def test_비어_있으면_기존대로_이름을_알리고_실패한다(tmp_path, steps):
    r = run_settings(tmp_path, steps, CLOUDFLARE_API_TOKEN="")
    assert r.returncode == 1 and "CLOUDFLARE_API_TOKEN" in r.stdout


def test_설정_검사는_배포보다_앞에_있다(steps):
    assert step_index(steps, SETTINGS_STEP) < step_index(steps, "wrangler pages deploy")


# ── 러너 OS 고정 ────────────────────────────────────────────────────────────
def test_러너는_ubuntu_24_04로_고정한다(wf):
    # ubuntu-latest는 2026-10-19부터 Ubuntu 26으로 옮겨진다는 GitHub 통지 — 운영 배포 job은 OS가 바뀌지 않게 고정
    assert wf["jobs"]["deploy"]["runs-on"] == "ubuntu-24.04"
