"""GAS v7.1 — 킬상태 「발동」을 머리 정확 일치로 센다(2026-10-12).

v7.0의 /발동/ 부분 일치가 「미발동 — …」 · 「근접 — K1 근접 · K2 미발동」 · 「발동 아님」까지 킬로 세는 것을
tests/gas_kill_status_repro.js로 재현하고(v7.0은 --strict에서 NG), v7.1(전체 교체판 · v7.0 + 패치)은 통과하는지 본다.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GAS = REPO / "gas"
sys.path.insert(0, str(REPO / "tools"))
import build_gas_v70 as b70
import build_gas_v71 as b71

V70 = b70.OUT
V71 = b71.OUT
PATCH = GAS / "Code_v7.1_붙여넣기용.gs.txt"
CHECK = REPO / "tests" / "gas_kill_status_repro.js"
CHANGED = ["paintSignals_", "shannonRefresh", "shReviewRow_", "hcRows_"]


def _fns(text: str) -> dict[str, str]:
    lines = text.split("\n")
    return {n: "\n".join(lines[a:b]) for n, a, b in b70.spans(text)}


def _node() -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    return node


def _run(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([_node(), str(CHECK), str(path), *args], capture_output=True, text=True, timeout=60, check=False)


def test_레포의_v71은_빌더가_지금_만든_것과_같다() -> None:
    assert V71.read_text(encoding="utf-8") == b71.build(), "python3 tools/build_gas_v71.py 로 다시 만든다"


def test_바뀐_함수는_네_개이고_판정_한_줄만_다르다() -> None:
    old, new = _fns(V70.read_text(encoding="utf-8")), _fns(V71.read_text(encoding="utf-8"))
    assert set(new) - set(old) == {"killHead_", "killFired_"}
    assert sorted(n for n in old if old[n] != new[n]) == sorted(CHANGED)
    for n in CHANGED:
        a, b = old[n].split("\n"), new[n].split("\n")
        assert len(a) == len(b), n
        diff = [(x, y) for x, y in zip(a, b) if x != y]
        assert len(diff) == 1, (n, diff)
        assert "발동" in diff[0][0] and "killFired_(" in diff[0][1], (n, diff)


def test_v71_함수_본문에는_발동_정규식이_남지_않는다() -> None:
    fns = _fns(V71.read_text(encoding="utf-8"))
    assert sorted(n for n, body in fns.items() if re.search(r"/\^?발동/", body)) == []


def test_v71_함수가_아닌_줄은_v70과_v71_패치_그대로다() -> None:
    def rest(t: str) -> list[str]:
        lines = t.split("\n")
        drop: set[int] = set()
        for _n, a, b in b70.spans(t):
            drop.update(range(a, b))
        return [ln for i, ln in enumerate(lines) if i not in drop and ln.strip() and not b70.DROP_RE.match(ln)]

    full = rest(V71.read_text(encoding="utf-8"))
    parts = rest(V70.read_text(encoding="utf-8")) + rest(PATCH.read_text(encoding="utf-8"))
    head = len(full) - len(parts)
    assert head > 0 and full[head:] == parts


def test_v70_재현_미발동_근접_발동아님을_킬로_센다() -> None:
    r = _run(V70)
    assert r.returncode == 0, r.stdout + r.stderr
    row = {ln.split(" | ")[1]: ln.split(" | ") for ln in r.stdout.splitlines() if ln.startswith("# | ")}
    for t in ("KB", "KE", "KH", "KI"):      # 미발동 · 근접(K2 미발동) · 발동 아님 · 미발동(실제 산출물 모양)
        assert row[t][3] == "매수 보류(킬 발동)" and row[t][4] == "킬 발동 — 매수 쪽 보류" and row[t][6] == "걸림", row[t]
    assert "킬 보류 6 " in r.stdout and "걸림 6종목" in r.stdout
    s = _run(V70, "--strict")
    assert s.returncode == 1 and "ng 16" in s.stdout, s.stdout


def test_v71_전체교체판은_발동만_킬로_센다() -> None:
    r = _run(V71, "--strict")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_v70_아래에_패치만_붙여도_같다(tmp_path: Path) -> None:
    p = tmp_path / "v70_plus_patch.gs"
    p.write_text(V70.read_text(encoding="utf-8") + "\n" + PATCH.read_text(encoding="utf-8"), encoding="utf-8")
    a, b = _run(p, "--strict"), _run(V71, "--strict")
    assert a.returncode == 0, a.stdout + a.stderr
    assert a.stdout == b.stdout
