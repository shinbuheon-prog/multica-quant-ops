"""AV OVERVIEW · EARNINGS_ESTIMATES 수집기(tools/collect_overview.py) · 예산 블록 · 워크플로 시험 (2026-10-14, N1).

AV는 부르지 않는다 — 수집기 안의 FakeAV(형식을 맞춘 가짜 응답)만 쓴다. 세션은 AV에 못 닿고 실제 호출은 Actions에서만.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


co = _load("collect_overview")
SAT = date(2026, 10, 17)


def test_자체검사가_NG_0으로_끝난다(capsys):
    assert co.self_test() == 0
    assert "NG 0" in capsys.readouterr().out


def test_실제_예산_블록이_수집기_요구를_채운다():
    budget = json.loads((ROOT / "ops/ledgers/av_budget.json").read_text(encoding="utf-8"))
    b = co.block(budget)
    assert b["주_상한"] >= b["일_상한"] and b["일_상한"] <= 20
    assert set(b["엔드포인트"]) == {co.EP_EST, co.EP_OVW}
    assert b["시세수집일_호출"] is False
    assert "거시_월간" in budget and "엔드포인트" in budget          # 다른 블록은 그대로


def test_실제_저장소_드라이런은_아무것도_쓰지_않고_호출도_없다(tmp_path):
    # 레포 파일을 복사한 가짜 루트가 아니라 실제 루트로 dry-run — 쓰기가 없어야 한다
    before = {p: (ROOT / p).read_bytes() for p in ("ops/ledgers/av_budget.json", "ops/prices/alphavantage_usage.json")}
    calls: list[dict] = []
    rc = co.main(["--dry-run", "--today", SAT.isoformat()], get=lambda p: calls.append(p) or "")
    assert rc == 0 and calls == []
    for p, raw in before.items():
        assert (ROOT / p).read_bytes() == raw


def test_실제_명단에서_미국_심볼만_부르고_숫자_코드는_미지원():
    us, other = co.split_symbols(co.lineup_tickers(ROOT))
    assert us and all(co.US_SYMBOL.match(t) for t in us)
    assert all(not co.US_SYMBOL.match(t) for t in other)
    assert "7203" in other and "NVDA" in us


def test_산출물에_매매_낱말이_들어가면_멈춘다(tmp_path, monkeypatch):
    root = co._fake_repo(tmp_path)
    bad = dict(co.FAKE_OVW)
    bad["Currency"] = "매수 추천"
    monkeypatch.setattr(co, "FAKE_OVW", bad)
    try:
        co.collect(root, SAT, co.FakeAV(), secrets=[], sleep=lambda s: None)
    except Exception as e:                                   # noqa: BLE001 — ns.check_forbidden의 예외 종류에 묶지 않는다
        assert "매수" in str(e) or "금지" in str(e)
    else:
        raise AssertionError("금지 낱말이 산출물로 나갔다")


def test_워크플로는_주말에_돌고_Secrets만_쓴다():
    path = ROOT / ".github/workflows/collect-overview.yml"
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    assert wf["name"] == "Collect overview"
    dow = {c["cron"].split()[-1] for c in on["schedule"]}
    assert dow == {"0,6"}                                    # 평일은 시세 수집 몫
    assert on["workflow_dispatch"]["inputs"]["dry_run"]["type"] == "boolean"
    text = path.read_text(encoding="utf-8")
    assert "${{ secrets.ALPHAVANTAGE_API_KEY }}" in text and "apikey=" not in text
    assert "ops/ledgers/av_budget.json ops/prices/alphavantage_usage.json" in text
    rescan = yaml.safe_load((ROOT / ".github/workflows/rescan-ledger.yml").read_text(encoding="utf-8"))
    assert "Collect overview" in (rescan.get("on") or rescan.get(True))["workflow_run"]["workflows"]


def test_다른_AV_수집과_시각이_겹치지_않는다():
    def mins(name: str) -> set[tuple[str, str, str]]:
        wf = yaml.safe_load((ROOT / f".github/workflows/{name}").read_text(encoding="utf-8"))
        return {tuple(s["cron"].split()[:2]) + (s["cron"].split()[-1],) for s in (wf.get("on") or wf.get(True))["schedule"]}
    mine = mins("collect-overview.yml")
    for other in ("collect-earnings.yml", "collect-macro.yml", "refresh-daily-prices.yml"):
        assert not (mine & mins(other))


def test_채점_종목이_명단_앞에_선다_호출_횟수는_그대로():
    """실제 레포: 채점 21종목이 앞 21자리, 나머지는 명단 순서 그대로, 집합은 같다(순서만 바뀜)."""
    import csv
    us, _ = co.split_symbols(co.lineup_tickers(ROOT))
    ordered = co.scored_first(ROOT, us)
    with open(ROOT / "ops/quant/candidates.csv", encoding="utf-8-sig", newline="") as f:
        scored = {r["티커"] for r in csv.DictReader(f) if r["구분"] == "US"}
    n = len([t for t in us if t in scored])
    assert n >= 1 and sorted(ordered) == sorted(us) and len(ordered) == len(us)
    assert set(ordered[:n]) == scored & set(us)
    assert [t for t in ordered[n:]] == [t for t in us if t not in scored]
    assert [t for t in ordered[:n]] == [t for t in us if t in scored]            # 안쪽 순서도 명단 그대로
