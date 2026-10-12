"""GAS v7.0 전체 교체판 — v6.0 + v6.1 … v6.8을 한 파일로 합친 판이 「순서대로 실은 것」과 같은지 본다(2026-10-12).

세 겹으로 본다.
① 글자: 함수 이름 집합이 같고, 이름마다 v7.0 본문 = 시트 순서에서 마지막 정의. 함수가 아닌 줄은 순서까지 같다.
② node vm: 두 경우를 한 스크립트로 실어 남은 전역(이름 · 함수 본문 · 펼친 값)을 하나씩 대조한다.
③ 기존 node GAS 시험 전부(tests/gas_*_check.js 12개)를 두 경우로 돌려 출력 줄을 대조한다 — 시험 스크립트는 그대로 두고,
   읽는 gas 파일의 함수 본문만 「순서대로 실은 것의 마지막 정의」 / 「v7.0의 정의」로 바꿔 준다(tests/gas_v70_hook.js).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GAS = REPO / "gas"
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests"))
import build_gas_v70 as b70
from test_gas_v6 import _blocks

V70 = b70.OUT
SEQ_FILES = [GAS / f for _v, f in b70.ORDER]
# 기존 node 시험을 부르는 pytest 파일 — 이 안의 node 호출이 전부 대조 대상이다
NODE_SUITES = ["tests/test_gas_v6.py", "tests/test_decision_inbox.py", "tests/test_gas_self_diag_mirror.py"]
NODE_SCRIPTS = sorted(p.name for p in (REPO / "tests").glob("gas_*_check.js") if p.name != "gas_v70_equiv_check.js")


def _node() -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    return node


def _seq_last() -> dict[str, str]:
    last: dict[str, str] = {}
    for p in SEQ_FILES:
        last.update(_blocks(p.read_text(encoding="utf-8")))     # 같은 이름이면 나중 것이 이긴다(GAS와 같은 규칙)
    return last


def _strip_fns(text: str) -> list[str]:
    """함수 선언 · 「옛 정의 뺌」 줄 · 빈 줄을 뺀 나머지 줄(순서 그대로)."""
    lines = text.replace("\r\n", "\n").split("\n")
    drop: set[int] = set()
    for _n, a, b in b70.spans("\n".join(lines)):
        drop.update(range(a, b))
    return [ln for i, ln in enumerate(lines) if i not in drop and ln.strip() and not b70.DROP_RE.match(ln)]


# ── ① 글자 대조 ──

def test_레포의_v70은_빌더가_지금_만든_것과_같다() -> None:
    assert V70.read_text(encoding="utf-8") == b70.build(), "python3 tools/build_gas_v70.py 로 다시 만든다"


def test_빌더의_함수_구분은_test_gas_v6과_같다() -> None:
    for p in [*SEQ_FILES, V70]:
        t = p.read_text(encoding="utf-8")
        lines = t.split("\n")
        assert [(n, "\n".join(lines[a:b])) for n, a, b in b70.spans(t)] == _blocks(t), p.name


def test_v70은_같은_이름_함수가_한_번씩이고_본문은_마지막_판과_같다() -> None:
    names = [n for n, _ in _blocks(V70.read_text(encoding="utf-8"))]
    assert len(names) == len(set(names)), sorted({n for n in names if names.count(n) > 1})
    last, mine = _seq_last(), dict(_blocks(V70.read_text(encoding="utf-8")))
    assert set(mine) == set(last), (sorted(set(last) - set(mine)), sorted(set(mine) - set(last)))
    assert [n for n in last if last[n] != mine[n]] == []


def test_v70의_함수가_아닌_줄은_순서까지_같다() -> None:
    seq = [ln for p in SEQ_FILES for ln in _strip_fns(p.read_text(encoding="utf-8"))]
    t = V70.read_text(encoding="utf-8")
    body = t[t.index("*/\n") + 3:]                          # v7.0 머리 주석만 새로 붙었다
    assert _strip_fns(body) == seq


def test_v70에서_뺀_것은_나중_판에_다시_정의된_옛_정의뿐이다() -> None:
    t = V70.read_text(encoding="utf-8")
    marks = [(m.group(1), m.group(2)) for m in map(b70.DROP_RE.match, t.split("\n")) if m]
    want = [(n, w) for n, _v, w in b70.dropped(b70.sources())]
    assert marks == want and len(marks) == 13
    # 뺀 이름마다 이기는 판이 더 뒤에 있다
    order = [v for v, _ in b70.ORDER]
    for n, v, w in b70.dropped(b70.sources()):
        assert order.index(w) > order.index(v), (n, v, w)


def test_v70_구획_순서는_시트_순서이고_v66b_v66이_v67_앞이다() -> None:
    t = V70.read_text(encoding="utf-8")
    heads = re.findall(r"^   (v6\.\d) — ", t, re.MULTILINE)
    # v6.6b 파일 머리는 「v6.6 — … 섀넌: 보유 종목 옮기기」로 적혀 있다(기기 파일 그대로)
    assert heads == ["v6.0", "v6.1", "v6.2", "v6.3", "v6.4", "v6.5", "v6.6", "v6.6", "v6.7", "v6.8"]
    i66b, i66, i67 = t.index("var SHANNON2 = {"), t.index("var VP_JOBS = {"), t.index("var SH_REVIEW = {")
    assert t.index("var VP_FIX = {") < i66b < i66 < i67 < t.index("var SH_ROWSTART = {")


def test_v70은_runAll을_바꾸지_않고_시트_밖_내보내기를_늘리지_않는다() -> None:
    last, mine = _seq_last(), dict(_blocks(V70.read_text(encoding="utf-8")))
    for name in ("runAll", "runChecks", "vpRunAllDaily", "vpDaily", "writeVpStatus_", "shannonRefresh", "shannonReview_"):
        assert mine[name] == last[name], name
    seq_text = "\n".join(p.read_text(encoding="utf-8") for p in SEQ_FILES)
    for call in ("writeDriveText_(", "writeDriveCsv_(", "UrlFetchApp.fetch(", "writeMeta_("):
        assert V70.read_text(encoding="utf-8").count(call) <= seq_text.count(call), call


# ── ② node vm 전역 대조 ──

def _equiv(v70: Path, seq: list[Path]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([_node(), str(REPO / "tests" / "gas_v70_equiv_check.js"), str(v70), *map(str, seq)],
                          capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)


def test_v70_node_vm으로_전역을_하나씩_대조한다() -> None:
    r = _equiv(V70, SEQ_FILES)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout and f"함수 {len(_seq_last())}개" in r.stdout


def test_대조기는_구획_순서가_바뀌거나_마지막_정의를_잘못_남기면_잡는다(tmp_path: Path) -> None:
    """대조기가 실제로 차이를 잡는지(엉터리 v7.0 두 개)."""
    segs = b70.sources()
    # ⓐ v6.6(작업 기록)을 v6.7 뒤로 — v6.7 안전장치가 먼저 돌아 VP_JOBS.NAMES가 달라진다
    swapped = [s for s in segs if s[0] != "6.6"]
    swapped.insert(next(i for i, s in enumerate(swapped) if s[0] == "6.7") + 1, next(s for s in segs if s[0] == "6.6"))
    bad1 = tmp_path / "bad1.gs.txt"
    bad1.write_text("\n".join(t for _v, t in swapped), encoding="utf-8")
    r = _equiv(bad1, SEQ_FILES)
    assert r.returncode == 1 and "NG 설정값" in r.stdout, r.stdout
    # ⓑ 첫 정의를 남기고 마지막을 뺌(v6.8 shSleeveCash_ 대신 v6.5) — 함수 본문 대조가 갈린다
    t = V70.read_text(encoding="utf-8")
    old65 = dict(_blocks((GAS / "Code_v6.5_붙여넣기용.gs.txt").read_text(encoding="utf-8")))["shSleeveCash_"]
    new68 = dict(_blocks(t))["shSleeveCash_"]
    bad2 = tmp_path / "bad2.gs.txt"
    bad2.write_text(t.replace(new68, old65), encoding="utf-8")
    r = _equiv(bad2, SEQ_FILES)
    assert r.returncode == 1 and "다름: shSleeveCash_" in r.stdout, r.stdout


# ── ③ 기존 node 시험을 두 경우로 ──

def _replace_defs(text: str, defs: dict[str, str]) -> str:
    lines = text.split("\n")
    for name, a, b in reversed(b70.spans(text)):
        if name in defs:
            lines[a:b] = defs[name].split("\n")
    return "\n".join(lines)


def _run_node_suites(tmp: Path, tag: str, defs: dict[str, str] | None) -> dict[str, list[str]]:
    """NODE_SUITES를 한 번 돌리고 node 시험 스크립트별 출력 줄을 모은다. defs가 있으면 gas 파일의 함수 본문을 바꿔 준다."""
    _node()
    log, mp = tmp / f"{tag}.log", tmp / f"{tag}.map.json"
    files = {}
    if defs is not None:
        for p in GAS.glob("Code_v*.gs.txt"):
            if p != V70:
                files[str(p.resolve())] = _replace_defs(p.read_text(encoding="utf-8"), defs)
    mp.write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
    env = dict(os.environ, GAS_V70_MAP=str(mp), GAS_V70_LOG=str(log),
               NODE_OPTIONS=f"--require={REPO / 'tests' / 'gas_v70_hook.js'}")
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *NODE_SUITES],
                   cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8", timeout=600, check=False)
    out: dict[str, list[str]] = {}
    for ln in log.read_text(encoding="utf-8").splitlines() if log.exists() else []:
        key, _, line = ln.partition("\t")
        out.setdefault(key, []).append(line)
    return out


# 이 셋은 시트에서 이미 죽어 있던 옛 정의(괄호 안 판)를 따로 떼어 시험한다. 「마지막 정의」로 바꾸면 그 정의가 부르는
# 나중 판 도우미(시험이 싣지 않은 파일에 있다)가 없어 두 경우 모두 같은 자리에서 멈춘다. 마지막 정의 자체는
# gas_vp66_check(vpFreshness_ v6.6) · gas_v67_check(shSleeveCash_ v6.8 · vpRunAllDaily v6.7)가 두 경우 모두 통과로 본다.
OLD_DEF_ONLY = {
    "gas_shannon_check.js": "shRowStartOf_ is not defined",                  # shSleeveCash_ v6.5 → v6.8
    "gas_vp63_check.js": "vpFreshLimit_ is not defined",                      # vpFreshness_ v6.3 → v6.6
    "gas_vp66_flow_check.js": "shannonReview_ is not defined",                # vpRunAllDaily v6.6 → v6.7
}


def test_기존_node_시험_전부가_순서대로_실은_것과_v70에서_같은_출력을_낸다(tmp_path: Path) -> None:
    base = _run_node_suites(tmp_path, "base", None)                           # 지금 시험 그대로(판별 파일)
    seq = _run_node_suites(tmp_path, "seq", _seq_last())                      # v6.0 + … + v6.8 순서대로 — 마지막 정의
    one = _run_node_suites(tmp_path, "v70", dict(_blocks(V70.read_text(encoding="utf-8"))))
    ran = {k.split(" ")[0] for k in seq}
    assert ran == set(NODE_SCRIPTS), ("node 시험이 다 돌지 않았다", sorted(set(NODE_SCRIPTS) - ran))
    # ★ 핵심: 순서대로 실은 것과 v7.0은 모든 시험 · 모든 줄이 같다
    assert seq == one
    # 지금 시험 그대로는 전부 통과한다
    assert all(v[-1] == "#exit 0" for v in base.values()), {k: v[-3:] for k, v in base.items() if v[-1] != "#exit 0"}
    # 순서대로 실은 것에서 갈리는 것은 옛 정의만 떼어 보는 세 시험뿐이고, 사유는 위 표 그대로다
    differ = {k for k in base if base[k] != seq.get(k)}
    assert {k.split(" ")[0] for k in differ} == set(OLD_DEF_ONLY), sorted(differ)
    for k in differ:
        want = OLD_DEF_ONLY[k.split(" ")[0]]
        assert seq[k][-1] == "#exit 1" and any(ln == "#err " + want or ln.endswith(want) for ln in seq[k]), seq[k][-4:]
    for k in set(seq) - differ:
        assert seq[k][-1] == "#exit 0", (k, seq[k][-3:])
