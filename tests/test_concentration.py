"""R-2 집중도(가상) — tools/concentration.py (2026-10-12)."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import concentration as cc


def test_self_test_passes() -> None:
    assert cc.self_test()


def test_main_writes_csv_from_repo_inputs_and_flags_only_groups(tmp_path: Path) -> None:
    out = tmp_path / "c.csv"
    assert cc.main(["--out", str(out)]) == 0
    with open(out, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        assert rd.fieldnames == cc.COLS
        rows = list(rd)
    core = cc.load_core(str(REPO / "ops" / "ledgers" / "core_watch.csv"))
    names = [r for r in rows if r["단위"] == "종목"]
    assert sorted(r["이름"] for r in names) == sorted(core), "종목 줄은 코어 명단 그대로"
    assert {r["가상비중"] for r in names} == {f"{100 / len(core):.2f}"}, "동일가중"
    for unit in ("바구니", "섹터"):
        grp = [r for r in rows if r["단위"] == unit]
        assert sum(int(r["종목수"]) for r in grp) == len(core), f"{unit} 종목 수 합 = 코어 수"
        for r in grp:
            share = float(r["가상비중"])
            want = "매핑 없음" if r["이름"].startswith("(") else ("집중 주의" if share > 40 else "정상")
            assert r["상태"] == want, r
    assert all(r["상태"] != "집중 주의" for r in rows if r["단위"] in ("종목", "UCITS")), \
        "종목 단위(UCITS)는 동일가중이면 종목 수만으로 정해져 경고로 쓰지 않는다"


def test_core_is_only_편입_보유_same_as_pipeline_and_web() -> None:
    import build_web_dash as bwd

    assert set(cc.CORE_STATUS) == set(bwd.CORE_STATUS)
    src = (REPO / "fundamentals_pipeline" / "s9ac_core_screen.py").read_text(encoding="utf-8")
    assert "CORE_STATUS = {'편입', '보유'}" in src
    path = REPO / "ops" / "ledgers" / "core_watch.csv"
    with open(path, encoding="utf-8-sig", newline="") as f:
        want = [r["ticker"].strip() for r in csv.DictReader(f) if r["status"].strip() in ("편입", "보유")]
    assert cc.load_core(str(path)) == list(dict.fromkeys(want))


def test_committed_output_is_well_formed() -> None:
    """커밋된 산출물은 형식만 본다 — 코어 명단(사람 소유)이 바뀌면 다음 파이프라인 회차가 다시 쓴다.
    (바이트 대조를 걸면 사람이 명단을 고친 커밋마다 회차 전까지 CI가 빨갛게 된다.)"""
    with open(REPO / "ops" / "quant" / "concentration.csv", encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        assert rd.fieldnames == cc.COLS
        rows = list(rd)
    assert {r["단위"] for r in rows} >= {"UCITS", "바구니", "섹터", "종목"}
    assert {r["단위"] for r in rows} <= {"UCITS", "바구니", "섹터", "지역", "종목"}
    assert {r["상태"] for r in rows} <= {"정상", "집중 주의", "매핑 없음", "5% 초과", "10% 초과", cc.UCITS_OVER, cc.REGION_NOTE}


def test_no_holdings_or_nav_in_output_or_inputs() -> None:
    banned = ("보유", "평단", "nav", "평가", "손익", "position", "qty")
    text = (REPO / "ops" / "quant" / "concentration.csv").read_text(encoding="utf-8").splitlines()[0].lower()
    assert not any(b in text for b in banned)
    src = (REPO / "tools" / "concentration.py").read_text(encoding="utf-8")
    assert "positions" not in src and "ledger_export" not in src and "nav_history" not in src.lower()


def test_workflow_runs_it_and_vp_mirror_carries_it() -> None:
    import json

    wf = (REPO / ".github" / "workflows" / "run-pipeline.yml").read_text(encoding="utf-8")
    assert "python3 tools/concentration.py --self-test" in wf
    assert "python3 tools/concentration.py --out ops/quant/concentration.csv" in wf
    items = json.loads((REPO / "ops" / "ledgers" / "vp_mirror.json").read_text(encoding="utf-8"))
    assert {"src": "ops/quant/concentration.csv", "dst": "concentration_latest.csv"} in items


def test_region_rows_come_from_the_hq_ledger_and_never_warn(tmp_path: Path) -> None:
    out = tmp_path / "c.csv"
    assert cc.main(["--out", str(out)]) == 0
    with open(out, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    reg = [r for r in rows if r["단위"] == "지역"]
    assert reg, "본사 지역 대장이 있는데 지역 줄이 없다"
    assert {r["상태"] for r in reg} <= {cc.REGION_NOTE, "매핑 없음"}, "지역 줄은 경고를 내지 않는다"
    assert round(sum(float(r["가상비중"]) for r in reg)) == 100
    core = cc.load_core(str(REPO / "ops" / "ledgers" / "core_watch.csv"))
    in_regions = sorted(t for r in reg for t in r["종목"].split())
    assert in_regions == sorted(core), "코어 종목이 지역 줄에 빠짐없이 한 번씩 들어 있어야 한다"
    assert not any(r["이름"].startswith("(") for r in reg), "코어 종목이 본사 지역 대장에 없다 — add_ticker --check가 먼저 잡는다"


def test_without_the_hq_file_the_old_four_units_remain(tmp_path: Path) -> None:
    out = tmp_path / "c.csv"
    assert cc.main(["--out", str(out), "--hq", str(tmp_path / "없는파일.csv")]) == 0
    with open(out, encoding="utf-8", newline="") as f:
        assert {r["단위"] for r in csv.DictReader(f)} == {"UCITS", "바구니", "섹터", "종목"}
