"""GAS v6.0 전체 교체판 — 패치 19개를 합친 판이 마지막 패치들과 같은 함수를 갖는지 본다(2026-10-10).

합칠 때는 node vm으로 「live(v5.15.1까지) + v5.16 … v5.25」와 전역 이름 203개를 대조해 차이 0을 확인했다
(live 판은 기기 01_AppsScript코드에만 있어 CI가 다시 할 수 없다). 이 시험은 레포에 있는 패치(v5.15 이후)에
대해 같은 약속을 지킨다: 각 함수의 **마지막 정의**가 v6.0의 정의와 글자까지 같다. 다른 것은 의도한 셋뿐이다.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GAS = REPO / "gas"
V6 = GAS / "Code_v6.0_전체교체용.gs.txt"
PATCHES = ["5.15", "5.15.1", "5.16", "5.17", "5.18", "5.19", "5.19.1", "5.19.2", "5.19.3", "5.20", "5.20.1",
           "5.20.2", "5.20.3", "5.20.4", "5.21", "5.21.1", "5.22", "5.23", "5.24", "5.25"]
CHANGED_IN_V6 = {"runAll", "arrangeTabs", "runPortfolioViews_"}
HEAD = re.compile(r"^function ([A-Za-z0-9_$]+)\(")


def _blocks(text: str) -> list[tuple[str, str]]:
    """맨 앞 칸의 function 선언을 (이름, 본문)으로. 한 줄짜리(괄호가 그 줄에서 닫히는 것)도 받는다."""
    lines = text.replace("\r\n", "\n").split("\n")
    out, i = [], 0
    while i < len(lines):
        m = HEAD.match(lines[i])
        if not m:
            i += 1
            continue
        if lines[i].count("{") and lines[i].count("{") == lines[i].count("}"):
            out.append((m.group(1), lines[i]))
            i += 1
            continue
        j = i + 1
        while j < len(lines) and lines[j] != "}":
            j += 1
        out.append((m.group(1), "\n".join(lines[i:j + 1])))
        i = j + 1
    return out


def _fns(text: str) -> dict[str, str]:
    return dict(_blocks(text))                # 같은 이름이면 나중 것이 이긴다(GAS와 같은 규칙)


def test_패치의_마지막_정의가_v6과_같다() -> None:
    last: dict[str, str] = {}
    for v in PATCHES:
        last.update(_fns((GAS / f"Code_v{v}_붙여넣기용.gs.txt").read_text(encoding="utf-8")))
    v6 = _fns(V6.read_text(encoding="utf-8"))
    missing = sorted(set(last) - set(v6))
    assert not missing, missing
    differ = sorted(n for n in last if n not in CHANGED_IN_V6 and last[n] != v6[n])
    assert not differ, differ


def test_v6에는_같은_이름의_함수가_한_번만_있다() -> None:
    names = [n for n, _ in _blocks(V6.read_text(encoding="utf-8"))]
    dup = sorted({n for n in names if names.count(n) > 1})
    assert not dup, dup


def test_v6_runAll은_마지막_패치의_단계를_그대로_두고_파생_탭_갱신만_더한다() -> None:
    def steps(body: str) -> list[str]:
        return [ln.strip() for ln in body.splitlines()[1:] if ln.strip() and ln.strip() != "}"]
    old = steps(_fns((GAS / "Code_v5.25_붙여넣기용.gs.txt").read_text(encoding="utf-8"))["runAll"])
    new = steps(_fns(V6.read_text(encoding="utf-8"))["runAll"])
    assert [s for s in new if "runPortfolioViews_" not in s] == old
    i = next(n for n, s in enumerate(new) if "runPortfolioViews_" in s)
    assert "exportPositions_" in new[i - 1]        # 보유현황 · NAV가 만들어진 뒤
    body = _fns(V6.read_text(encoding="utf-8"))["runPortfolioViews_"]
    for fn in ("snapshotNav", "buildRiskMetrics", "computeRebalancing", "computeRegionAllocation", "buildBasketMapping"):
        assert fn in body, fn


def test_탭_순서와_숨김이_서로_맞다() -> None:
    t = V6.read_text(encoding="utf-8")
    order = re.findall(r"'([^']+)'", re.search(r"TAB_ORDER: \[(.*?)\]", t, re.S).group(1))
    hidden = re.findall(r"'([^']+)'", re.search(r"HIDDEN_TABS: \[(.*?)\]", t, re.S).group(1))
    assert len(order) == len(set(order))
    assert set(hidden) <= set(order)
    assert order[:4] == ["결정함", "지표", "투자대기", "채점초안"]
    assert "(CFG.HIDDEN_TABS || []).indexOf" in _fns(t)["arrangeTabs"]


def test_지표_탭_머리글이_전부_색_사전에_있다() -> None:
    """v6.0 사전 + v6.1 이후 패치의 METRIC_TIER_MAP_['열'] = … 줄 ⊇ sheet_export_generated.csv 머리글."""
    import csv

    keys = set(re.findall(r"'([^']+)':", re.search(r"var METRIC_TIER_MAP_ = \{(.*?)\n\};",
                                                   V6.read_text(encoding="utf-8"), re.S).group(1)))
    for p in sorted(GAS.glob("Code_v6.*_붙여넣기용.gs.txt")):
        keys |= set(re.findall(r"METRIC_TIER_MAP_\['([^']+)'\] = '", p.read_text(encoding="utf-8")))
    with (REPO / "ops" / "quant" / "sheet_export_generated.csv").open(encoding="utf-8-sig", newline="") as f:
        head = next(csv.reader(f))
    missing = [h for h in head if h not in keys]
    assert not missing, f"지표 탭 새 열이 머리글 색 사전에 없다 — gas 패치에 METRIC_TIER_MAP_ 줄을 더한다: {missing}"


# ── v6.2 AI 부대표의 눈(2026-10-10) ──
V62 = GAS / "Code_v6.2_붙여넣기용.gs.txt"


def test_v62_순수_함수를_node로_돌린다() -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    r = subprocess.run([node, str(REPO / "tests" / "gas_vp_check.js"), str(V62)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_v62_복사_대상이_레포에_있고_보유_파일은_없다() -> None:
    t = V62.read_text(encoding="utf-8")
    block = re.search(r"FILES: \[(.*?)\n  \]", t, re.S).group(1)
    pairs = re.findall(r"\['([^']+)', '([^']+)'\]", block)
    assert len(pairs) == 6
    for src, dst in pairs:
        assert (REPO / src).exists(), src
        assert dst.endswith("_latest.csv") or dst.endswith("_latest.json"), dst
    banned = ("positions", "ledger_export", "원장", "보유")
    assert not any(b in src for src, _ in pairs for b in banned)


def test_v62는_runAll을_다시_정의하지_않는다() -> None:
    assert "runAll" not in _fns(V62.read_text(encoding="utf-8"))


# ── v6.3 첫 실행 뒤 고친 것(2026-10-11) ──
V63 = GAS / "Code_v6.3_붙여넣기용.gs.txt"


def test_v63_순수_함수를_node로_돌린다() -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    r = subprocess.run([node, str(REPO / "tests" / "gas_vp63_check.js"), str(V62), str(V63)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_v63은_runAll을_다시_정의하지_않고_meta를_거른다() -> None:
    t = V63.read_text(encoding="utf-8")
    fns = _fns(t)
    assert "runAll" not in fns
    assert "vpSafeMeta_(raw)" in fns["writeVpStatus_"]
    assert "st.meta = {}" not in fns["writeVpStatus_"]


# ── v6.4 부대표 Drive 사본 목록을 레포 설정으로(2026-10-11) ──
V64 = GAS / "Code_v6.4_붙여넣기용.gs.txt"
VP_MIRROR_JSON = REPO / "ops" / "ledgers" / "vp_mirror.json"


def test_v64_순수_함수를_node로_돌린다() -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    r = subprocess.run([node, str(REPO / "tests" / "gas_vp64_check.js"), str(V62), str(V64), str(VP_MIRROR_JSON)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_vp_mirror_목록이_레포에_있고_보유_원장은_없다() -> None:
    import json
    import sys

    sys.path.insert(0, str(REPO / "tools"))
    import collect_headlines as ch

    items = json.loads(VP_MIRROR_JSON.read_text(encoding="utf-8"))
    assert isinstance(items, list) and items
    # 헤드라인 사본은 화요일 collect-headlines가 처음 돌 때 생긴다 — 그 파일만 「쓰는 코드가 있다」로 대신 확인한다
    headlines = f"ops/news/{ch.LATEST_NAME}"
    banned = ("positions", "ledger_export", "holdings", "nav", "원장", "보유", "평단", "섀넌")
    dsts = []
    for it in items:
        assert set(it) == {"src", "dst"}, it
        src, dst = it["src"], it["dst"]
        assert ".." not in src and not src.startswith("/"), src
        assert (REPO / src).exists() or src == headlines, f"레포에 없는 경로: {src}"
        assert re.fullmatch(r"[A-Za-z0-9_.-]+_latest\.(csv|json)", dst), dst
        assert not any(b in src.lower() or b in dst.lower() for b in banned), src
        dsts.append(dst)
    assert len(dsts) == len(set(dsts)), "dst 중복"
    assert headlines in [it["src"] for it in items] and "headlines_latest.csv" in dsts


def test_v64는_runAll을_다시_정의하지_않고_목록을_main에서_읽는다() -> None:
    t = V64.read_text(encoding="utf-8")
    fns = _fns(t)
    assert "runAll" not in fns
    assert "ops/ledgers/vp_mirror.json" in t
    assert "vpMirrorList_(got.ok ? got.text : null, VP_MIRROR.FILES)" in fns["mirrorVpInputs_"]
    v6 = (GAS / "Code_v6.0_전체교체용.gs.txt").read_text(encoding="utf-8")
    assert "GITHUB_SYNC_CONFIG.BRANCH = 'main';" in v6, "fetchGithubRaw_는 main을 읽는다"


# ── v6.5 섀넌의 도깨비 리밸런싱(2026-10-12) ──
V65 = GAS / "Code_v6.5_붙여넣기용.gs.txt"


def test_v65_순수_함수를_node로_돌린다() -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    r = subprocess.run([node, str(REPO / "tests" / "gas_shannon_check.js"), str(V65)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_v65는_runAll을_다시_정의하지_않고_시트_밖으로_내보내지_않는다() -> None:
    t = V65.read_text(encoding="utf-8")
    fns = _fns(t)
    assert "runAll" not in fns
    body = fns["shannonRefresh"]
    for banned in ("writeDriveText_", "writeDriveCsv_", "writeMeta_(", "UrlFetchApp.fetch"):
        assert banned not in body, banned
    assert "runAll()" in fns["vpRunAllDaily"] and "shannonRefresh()" in fns["vpRunAllDaily"]


# ── v6.6 작업별 시도/성공/오류 · Actions 감시 명단(2026-10-12) ──
V66 = GAS / "Code_v6.6_붙여넣기용.gs.txt"


def _node_run(script: str, *args: Path) -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    r = subprocess.run([node, str(REPO / "tests" / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_v66_순수_함수를_node로_돌린다() -> None:
    _node_run("gas_vp66_check.js", V62, V63, V66)


def test_v66_가짜_GAS로_트리거_흐름을_돌린다() -> None:
    _node_run("gas_vp66_flow_check.js", V62, V63, V64, V65, V66)


def test_v66은_감싸기만_하고_본체를_다시_정의하지_않는다() -> None:
    fns = _fns(V66.read_text(encoding="utf-8"))
    for name in ("runAll", "shannonRefresh", "mirrorSelfDiagnosis_", "mirrorVpInputs_"):
        assert name not in fns, name
    assert "vpJob_('runAll', runAll)" in fns["vpRunAllDaily"]
    assert "vpJob_('shannonRefresh', shannonRefresh)" in fns["vpRunAllDaily"]
    assert "vpJob_('mirrorSelfDiagnosis_', mirrorSelfDiagnosis_)" in fns["vpDaily"]
    assert "vpJob_('writeVpStatus_', writeVpStatus_)" in fns["vpDaily"]
    body = fns["writeVpStatus_"]
    assert "vpSafeMeta_(raw)" in body and "st.meta = {}" not in body
    assert "st.jobs = vpJobsList_(" in body and "vpActionsWatch_(pat)" in body
    assert "throw e;" in fns["vpJobRun_"]


def test_v66_감시_명단은_한_곳이고_실제_워크플로_이름이다() -> None:
    t = V66.read_text(encoding="utf-8")
    assert t.count("'Refresh daily prices'") == 1, "명단은 VP_WATCH.WORKFLOWS 한 곳에만"
    block = re.search(r"WORKFLOWS: \[(.*?)\]", t, re.DOTALL).group(1)
    watch = re.findall(r"'([^']+)'", block)
    assert watch == ["Refresh daily prices", "Run pipeline", "Condition cards daily", "Deploy web",
                     "Notify signals", "Verify tags", "Verify pipeline", "Rescan ledger"]
    names = set()
    for p in (REPO / ".github" / "workflows").glob("*.yml"):
        m = re.search(r"^name:\s*(.+?)\s*$", p.read_text(encoding="utf-8"), re.MULTILINE)
        if m:
            names.add(m.group(1).strip("'\""))
    assert set(watch) <= names, sorted(set(watch) - names)


def test_v66_주말_정책_기본값은_v63과_같다() -> None:
    t63 = V63.read_text(encoding="utf-8")
    t66 = V66.read_text(encoding="utf-8")
    assert re.search(r"STALE_HOURS: (\d+)", t63).group(1) == re.search(r"DEFAULT: (\d+)", t66).group(1)
    assert re.search(r"STALE_HOURS_SUN: (\d+)", t63).group(1) == re.search(r"BY_WEEKDAY: \{ Sun: (\d+) \}", t66).group(1)


# ── v6.7 섀넌 검토 브리프 · 보유 정합성 점검(2026-10-12) ──
V67 = GAS / "Code_v6.7_붙여넣기용.gs.txt"
# 시트에 붙어 있는 섀넌 v6.6(옮기기 · 관찰 · 이력) — 기기 파일 그대로, 레포 v6.6(작업 기록)과 이름만 구분했다
V66B = GAS / "Code_v6.6b_붙여넣기용.gs.txt"
V68 = GAS / "Code_v6.8_붙여넣기용.gs.txt"


def test_v67_가짜_GAS로_브리프와_정합성을_돌린다() -> None:
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — CI(ubuntu)에는 있다")
    r = subprocess.run([node, str(REPO / "tests" / "gas_v67_check.js"), str(V6), str(V63), str(V65), str(V66B), str(V66), str(V67), str(V68)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ng 0" in r.stdout


def test_v67_runChecks는_v60_본문에_정합성_한_덩어리만_더한다() -> None:
    old = _fns(V6.read_text(encoding="utf-8"))["runChecks"]
    new = _fns(V67.read_text(encoding="utf-8"))["runChecks"]
    i = new.index("  // ⑪ v6.7")
    j = new.index("  var cs = sheet_(CFG.SHEET_CHECK);")
    block = new[i:j]
    assert new[:i] + new[j:] == old
    assert "holdingConsistencyRows_()" in block and "writeMeta_({ '정합성 점검': hcCount_(hc) })" in block


def test_v67은_본체를_다시_정의하지_않고_시트_밖으로_내보내지_않는다() -> None:
    fns = _fns(V67.read_text(encoding="utf-8"))
    for name in ("runAll", "shannonRefresh", "rebuildPositions", "writeVpStatus_"):
        assert name not in fns, name
    for name in ("shannonReview_", "shReadConfig_", "shReadOutTab_", "holdingConsistencyRows_", "hcRows_"):
        for banned in ("writeDriveText_", "writeDriveCsv_", "writeMeta_(", "UrlFetchApp.fetch", "fetchGithubRaw_"):
            assert banned not in fns[name], (name, banned)
    # 섀넌설정(대표 소유)은 읽기만 — 그 탭을 여는 함수에 쓰기 호출이 없다
    assert "setValue" not in fns["shReadConfig_"] and "SHANNON.CFG_SHEET" not in fns["shannonReview_"]
    flow = fns["vpRunAllDaily"]
    assert flow.index("vpJob_('runAll', runAll)") < flow.index("vpJob_('shannonRefresh', shannonRefresh)") \
        < flow.index("vpJob_('shannonReview_', shannonReview_)")
    # v6.6 본문에서 브리프 줄(과 성공 플래그)만 더했다 — 나머지는 글자까지 같다
    old = _fns(V66.read_text(encoding="utf-8"))["vpRunAllDaily"]
    added = [ln for ln in flow.splitlines() if ln not in old.splitlines()]
    assert all("shannonReview_" in ln or "shOk" in ln or ln.strip() in ("}", "if (shOk) {") for ln in added), added
    assert [ln for ln in old.splitlines() if ln not in flow.splitlines()] == [
        "    var bad = [];", "    try { vpJob_('shannonRefresh', shannonRefresh); }"]
    assert "shannonRefresh();" in fns["shannonReview"] and "shannonReview_();" in fns["shannonReview"]


def test_v67_금지_목록에_섀넌_탭이_들어_있다() -> None:
    t = V67.read_text(encoding="utf-8")
    deny = re.search(r"VP_FIX\.META_DENY = /(.*?)/;", t).group(1)
    old = re.search(r"META_DENY: /(.*?)/,", V63.read_text(encoding="utf-8")).group(1)
    assert set(old.split("|")) <= set(deny.split("|")), "v6.3 거름망을 좁히지 않는다"
    assert {"섀넌", "수량", "금액"} <= set(deny.split("|"))
    import sys

    sys.path.insert(0, str(REPO / "tools"))
    import build_web_dash as bw

    for tab in ("섀넌검토", "섀넌리밸런싱", "섀넌설정"):
        assert bw.forbidden_findings({"index.html": f"<p>{tab}</p>"}), tab


def test_v67_검토_문구는_상태_어휘만() -> None:
    t = V67.read_text(encoding="utf-8")
    words = re.search(r"var SH_REVIEW = \{(.*?)\n\};", t, re.DOTALL).group(1)
    assert "밴드 이탈 · 정기 조정 대상" in words and "킬 발동 — 매수 쪽 보류" in words and "결정은 대표" in words
    assert not re.search(r"(사|팔|매수하|매도하)(세요|십시오)|추천|권유", words)


def test_v66b는_기기_파일_그대로이고_v67과_함수_이름이_겹치지_않는다() -> None:
    t = V66B.read_text(encoding="utf-8")
    assert "var SHANNON2 = {" in t and "function shStatus_(" in t
    b, r67, r66 = _fns(t), _fns(V67.read_text(encoding="utf-8")), _fns(V66.read_text(encoding="utf-8"))
    assert "runAll" not in b and "vpRunAllDaily" not in b, "v6.6b는 runAll · 트리거 흐름을 다시 정의하지 않는다"
    assert not set(b) & set(r67), sorted(set(b) & set(r67))
    assert not set(b) & set(r66), sorted(set(b) & set(r66))


# ── v6.8 옮겨 온 종목의 거래 집계 시작일(2026-10-12, #150 리뷰 P1) ──


def test_v68은_v66b_v65_본문을_그대로_두고_덧붙이기만_한다() -> None:
    f68, f66b, f65 = (_fns(p.read_text(encoding="utf-8")) for p in (V68, V66B, V65))
    for name in ("shannonRefresh", "runAll", "vpRunAllDaily", "runChecks", "shannonReview_"):
        assert name not in f68, name
    new, old = f68["shEnsureConfigV66_"].splitlines(), f66b["shEnsureConfigV66_"].splitlines()
    assert new[:len(old) - 1] == old[:-1], "v6.6b 본문이 앞에 그대로 있어야 한다"
    assert any("SH_ROWSTART.COL" in ln for ln in new[len(old) - 1:])
    # shSleeveCash_: v6.5 본문에서 「어느 거래부터 세나」 줄만 바뀌었다(현금 계산 줄은 그대로)
    a65 = [ln for ln in f65["shSleeveCash_"].splitlines()[1:] if "startDate" not in ln]
    a68 = [ln for ln in f68["shSleeveCash_"].splitlines()[1:]
           if not any(w in ln for w in ("startDate", "skip", "useSkip", "!== ticker"))]
    assert a65 == a68, (a65, a68)
    for name in ("shEnsureConfigV66_", "shRowStartOf_", "shSleeveCash_"):
        for banned in ("writeDriveText_", "writeMeta_(", "UrlFetchApp.fetch"):
            assert banned not in f68[name], (name, banned)
