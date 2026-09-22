"""루틴이 부르는 스킬 대조 — 손으로 찾은 값과 값 단위로 맞는지.

2026-09-21에 지침과 계정 스킬을 손으로 대조해 **없는 것 2건**(`cmkr-quick-log`·
`cmkr-followup-radar`)을 찾았다. 이 시험은 그 2건을 도구가 같은 값으로 찾아내는지를 본다.
「손으로 적은 목록은 낡는다」가 지침에도 적용되므로, 대조 자체를 검사로 옮긴 것이다.

고객 데이터는 한 줄도 쓰지 않는다 — 합성 이름만 쓴다.
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL = REPO_ROOT / "tools" / "check_project_skills.py"


def _tool():
    spec = importlib.util.spec_from_file_location("cps", TOOL)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _routines(root: Path, rows: list[dict[str, object]]) -> None:
    (root / "ops" / "ledgers").mkdir(parents=True, exist_ok=True)
    (root / "ops" / "ledgers" / "routines.json").write_text(
        json.dumps({"루틴": rows}, ensure_ascii=False), encoding="utf-8"
    )


def _skill(base: Path, name: str, body: str = "# 뼈대\n") -> None:
    folder = base / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(body, encoding="utf-8")


def _run(root: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), "--root", str(root), *extra],
        capture_output=True,
        text=True,
        check=False,
    )


def test_손으로_찾은_2건을_도구도_찾아낸다(tmp_path: Path) -> None:
    """지침 세 갈래 중 스킬이 있는 것은 3번뿐 — 1·2번이 비어 있었다."""
    root = tmp_path / "repo"
    _routines(
        root,
        [
            {"id": "quick-log", "스킬": ["cmkr-quick-log"]},
            {"id": "followup-radar", "스킬": ["cmkr-followup-radar"]},
            {"id": "monthly-activity", "스킬": ["cmkr-monthly-activity"]},
        ],
    )
    skills = tmp_path / "skills"
    _skill(skills, "cmkr-monthly-activity")

    result = _run(root, "--skills-dir", str(skills))

    assert result.returncode == 0, result.stderr
    assert "없음 2" in result.stdout
    assert "cmkr-quick-log" in result.stdout
    assert "cmkr-followup-radar" in result.stdout


def test_strict면_없는_스킬에_종료코드_1(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _routines(root, [{"id": "quick-log", "스킬": ["cmkr-quick-log"]}])
    skills = tmp_path / "skills"
    skills.mkdir()

    assert _run(root, "--skills-dir", str(skills)).returncode == 0
    assert _run(root, "--skills-dir", str(skills), "--strict").returncode == 1


def test_스킬_폴더가_없으면_건너뛴다(tmp_path: Path) -> None:
    """★ CI 러너에는 계정 스킬이 없다.

    없는 것을 실패로 만들면 그 검사는 곧 꺼진다 — `test_drive_scan_export.py`가
    `scans/drive.json`에 취한 자세와 같다.
    """
    root = tmp_path / "repo"
    _routines(root, [{"id": "quick-log", "스킬": ["cmkr-quick-log"]}])

    result = _run(root, "--skills-dir", str(tmp_path / "없는폴더"), "--strict")

    assert result.returncode == 0, "없는 폴더는 실패가 아니라 건너뛰기다"
    assert "건너뜁니다" in result.stdout
    assert "없음" not in result.stdout, "확인하지 못한 것을 「없다」고 하면 안 된다"


def test_뼈대만_있는_것을_따로_센다(tmp_path: Path) -> None:
    """★ 2026-09-21 — 뼈대를 쓰자마자 「없는 스킬 0」이 되어 거짓 안심을 줬다.

    「뼈대가 있다」와 「쓸 수 있다」는 다른 말이다.
    """
    tool = _tool()
    repo_skills = tmp_path / "repo" / "skills"
    account = tmp_path / "account"
    _skill(repo_skills, "cmkr-quick-log")
    _skill(repo_skills, "cmkr-monthly-activity")
    _skill(account, "cmkr-monthly-activity")

    have = tool.installed([("레포 뼈대", repo_skills), ("계정 설치본", account)])

    assert have["cmkr-quick-log"] == "레포 뼈대"
    assert have["cmkr-monthly-activity"] == "계정 설치본", "실제로 도는 것은 설치본이다"


def test_SKILL_md가_없는_폴더는_스킬이_아니다(tmp_path: Path) -> None:
    tool = _tool()
    base = tmp_path / "skills"
    (base / "그냥폴더").mkdir(parents=True)
    _skill(base, "진짜스킬")

    assert tool.installed([("레포 뼈대", base)]) == {"진짜스킬": "레포 뼈대"}


def test_스킬_내용은_열지_않는다(tmp_path: Path) -> None:
    """영업 스킬에는 고객사 이름과 실제 메일이 들어 있다 — 이름과 실재만 본다."""
    root = tmp_path / "repo"
    _routines(root, [{"id": "quick-log", "스킬": ["합성스킬"]}])
    skills = tmp_path / "skills"
    _skill(skills, "합성스킬", body="# 비밀\n담당자 합성이름 010-0000-0000\n")

    result = _run(root, "--skills-dir", str(skills))

    assert "합성이름" not in result.stdout
    assert "010-0000-0000" not in result.stdout
    assert "합성스킬" in result.stdout


def test_스킬을_안_부르는_루틴은_세지_않는다(tmp_path: Path) -> None:
    """투자시스템 루틴 16개에는 「스킬」 항목이 없다 — 그것을 결함으로 세면 안 된다."""
    tool = _tool()
    root = tmp_path / "repo"
    _routines(root, [{"id": "s9ae"}, {"id": "quick-log", "스킬": ["가"]}])

    assert tool.wanted(root) == [("quick-log", "가")]
