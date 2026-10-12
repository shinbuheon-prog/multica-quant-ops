"""9an층이 signal_rules.json을 실행 위치와 상관없이 찾는가 (2026-10-12).

★ 왜
  RULES 후보가 `/home/claude/signal_rules.json` 다음에 상대 경로 `ops/ledgers/signal_rules.json`뿐이라,
  레포 뿌리가 아닌 곳(예: `cd fundamentals_pipeline`)에서 돌리면 규칙 파일을 못 찾았다. 그러면 자체검사가
  대체 규칙 4개로 돌고, 「코어」 규칙이 있어야 나오는 B 행 기대값이 깨져 NG 1이 났다(PR #156 코멘트).
  실제 회차는 bootstrap이 ops/ledgers를 작업 공간에 펴 두어 첫 후보로 찾았다 — 깨진 것은 그 밖의 자리다.

★ 어떻게
  층 파일을 임시 레포 모양(<tmp>/fundamentals_pipeline/ + <tmp>/ops/ledgers/)에 복사하고, 박힌 작업 공간
  경로(/home/claude)를 **없는 폴더**로 바꾼다 — 이 기계에 /home/claude가 있어도 그쪽으로 새지 않게.
  MQO_REPO · GITHUB_WORKSPACE는 지운다(Tests 잡은 GITHUB_WORKSPACE가 있는 채로 돈다).
  자체검사 수는 PR #156 코멘트 때 8건이었고 그 PR이 2건(확인 대기 · 데이터 부족)을 더해 지금 10건이다.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LAYER = REPO / "fundamentals_pipeline" / "s9an_signals.py"
RULES = REPO / "ops" / "ledgers" / "signal_rules.json"
FALLBACK = "signal_rules.json 없음"


def _fake_repo(tmp: Path, with_rules: bool = True) -> Path:
    """<tmp>/repo/fundamentals_pipeline/s9an_signals.py — 작업 공간 경로는 없는 폴더로 바꾼다."""
    repo = tmp / "repo"
    (repo / "fundamentals_pipeline").mkdir(parents=True)
    src = LAYER.read_text(encoding="utf-8").replace("/home/claude", str(tmp / "no_workspace"))
    (repo / "fundamentals_pipeline" / "s9an_signals.py").write_text(src, encoding="utf-8")
    if with_rules:
        (repo / "ops" / "ledgers").mkdir(parents=True)
        shutil.copy(RULES, repo / "ops" / "ledgers" / "signal_rules.json")
    return repo


def _self_test(script: Path, cwd: Path, **env: str) -> subprocess.CompletedProcess[str]:
    e = {k: v for k, v in os.environ.items() if k not in ("MQO_REPO", "GITHUB_WORKSPACE")}
    e.update(env)
    return subprocess.run([sys.executable, str(script), "--self-test"], cwd=cwd, env=e,
                          capture_output=True, text=True, check=False)


def _counts(out: str) -> tuple[int, int]:
    m = re.search(r"OK (\d+) · NG (\d+)", out)
    assert m, out
    return int(m.group(1)), int(m.group(2))


def test_하위_폴더에서_돌려도_규칙_파일을_찾는다(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path)
    r = _self_test(repo / "fundamentals_pipeline" / "s9an_signals.py", cwd=repo / "fundamentals_pipeline")
    assert FALLBACK not in r.stdout, r.stdout     # 고치기 전: 대체 규칙으로 돌았다
    assert _counts(r.stdout) == (10, 0), r.stdout  # 고치기 전: OK 9 · NG 1
    assert r.returncode == 0


def test_레포_밖_아무_폴더에서_돌려도_찾는다(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    r = _self_test(repo / "fundamentals_pipeline" / "s9an_signals.py", cwd=elsewhere)
    assert FALLBACK not in r.stdout and _counts(r.stdout) == (10, 0), r.stdout


def test_사본이_레포_밖에_있으면_MQO_REPO로_찾는다(tmp_path: Path) -> None:
    """작업 공간에 복사된 층(파일 위치로는 레포를 모른다)은 MQO_REPO가 길잡이다."""
    repo = _fake_repo(tmp_path)
    loose = tmp_path / "loose"
    loose.mkdir()
    shutil.copy(repo / "fundamentals_pipeline" / "s9an_signals.py", loose / "s9an_signals.py")
    r = _self_test(loose / "s9an_signals.py", cwd=loose)
    assert FALLBACK in r.stdout, r.stdout          # 대조군: 길잡이가 없으면 못 찾는다
    r = _self_test(loose / "s9an_signals.py", cwd=loose, MQO_REPO=str(repo))
    assert FALLBACK not in r.stdout and _counts(r.stdout) == (10, 0), r.stdout


def test_규칙_파일이_정말_없으면_대체_규칙이라고_말한다(tmp_path: Path) -> None:
    """대조군 — 위 시험들이 「아무 데서나 찾는다」로 통과하는 게 아님을 보인다."""
    repo = _fake_repo(tmp_path, with_rules=False)
    r = _self_test(repo / "fundamentals_pipeline" / "s9an_signals.py", cwd=repo / "fundamentals_pipeline")
    assert FALLBACK in r.stdout, r.stdout


def test_실제_레포의_층을_하위_폴더에서_돌린다() -> None:
    r = _self_test(LAYER, cwd=LAYER.parent)
    assert FALLBACK not in r.stdout and _counts(r.stdout) == (10, 0), r.stdout
