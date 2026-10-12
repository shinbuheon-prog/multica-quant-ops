"""7층(s7_backtest.py)이 시도 원장에 적는 조건 — 통과한 실행만, 변이 실행(MQO_TRIALS=off)은 빼고 (2026-10-12 P-3).

s7은 OUT='/home/claude/pipeline/out'을 박고 있어 그대로는 못 돈다. 합성 입력을 임시 폴더에 만들고
OUT 한 줄만 바꾼 사본을 돌린다. 패널의 재무 값은 factorlib(파이프라인의 구현)로 만들어,
s7 안의 as-of 검사(src의 별도 구현)와 두 구현이 맞는지도 같이 본다.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
S7 = REPO / "fundamentals_pipeline/pipeline/s7_backtest.py"
sys.path.insert(0, str(REPO / "fundamentals_pipeline/pipeline"))
import factorlib as F


def _write(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _inputs(out: Path, leak: bool = False) -> None:
    rnd = random.Random(1)
    tickers = [f"T{i:02d}" for i in range(12)]
    pit = []
    for t in tickers:
        for k in range(12):
            pe = dt.date(2023, 3, 31) + dt.timedelta(days=91 * k)
            pit.append({"ticker": t, "period_end": pe.isoformat(), "period_type": "Q",
                        "known_date": (pe + dt.timedelta(days=30 + rnd.randint(0, 20))).isoformat(),
                        "revenue": str(rnd.randint(100, 200)), "net_income": str(rnd.randint(5, 20)),
                        "equity": str(rnd.randint(500, 900))})
    by: dict[str, list[dict[str, str]]] = {}
    for r in pit:
        by.setdefault(r["ticker"], []).append(r)
    asofs = [(dt.date(2024, 6, 7) + dt.timedelta(days=7 * i)).isoformat() for i in range(40)]
    panel, fwd = [], []
    for a in asofs:
        for t in tickers:
            qs = F.visible_quarters(by[t], a)
            if leak and t == "T03" and a == asofs[20]:
                qs = [r for r in by[t] if r["period_end"] <= a]      # 공시 전 분기까지 본다
            n6 = (lambda v: "" if v is None else f"{float(v):.6f}")
            panel.append({"ticker": t, "asof": a, "vol": str(rnd.uniform(10, 40)),
                          "n_visible_q": str(len(qs)), "ttm_rev": n6(F._ttm(qs, "revenue")),
                          "ttm_ni": n6(F._ttm(qs, "net_income")),
                          "equity": n6(F._latest_any(by[t], a, "equity")),
                          "z_mom_63d": str(rnd.gauss(0, 1)), "z_pb": str(rnd.gauss(0, 1))})
            fwd.append({"asof": a, "ticker": t, "fwd_5d": str(rnd.gauss(0.002, 0.03))})
    _write(out / "panel_pit.csv", pit)
    _write(out / "factors_panel.csv", panel)
    _write(out / "fwd_returns.csv", fwd)
    _write(out / "costs.csv", [{"ticker": t, "cost_bps_1M": str(5 + i)} for i, t in enumerate(tickers)])
    (out / "panel_meta.json").write_text(json.dumps({
        "factors": ["mom_63d", "pb"], "thin_break": asofs[0], "step_trading_days": 5,
        "generated": "synthetic"}), encoding="utf-8")


@pytest.fixture
def sandbox(tmp_path: Path) -> tuple[Path, Path, Path]:
    out = tmp_path / "out"
    out.mkdir()
    repo = tmp_path / "repo"        # 가짜 레포 뿌리 — 진짜 원장을 건드리지 않는다
    (repo / "ops/quant").mkdir(parents=True)
    (repo / "src").symlink_to(REPO / "src")
    code = tmp_path / "home/pipeline"   # /home/claude/pipeline처럼 레포 밖 사본
    code.mkdir(parents=True)
    src = S7.read_text(encoding="utf-8").replace("OUT = '/home/claude/pipeline/out'", f"OUT = {str(out)!r}")
    (code / "s7_backtest.py").write_text(src, encoding="utf-8")
    return out, repo, code / "s7_backtest.py"


def _run(script: Path, **env: str) -> subprocess.CompletedProcess[str]:
    e = {k: v for k, v in os.environ.items() if k not in ("MQO_REPO", "GITHUB_WORKSPACE", "MQO_TRIALS")}
    e.update(env)
    return subprocess.run([sys.executable, str(script)], capture_output=True, text=True, env=e, timeout=120, check=False)


def _ledger(repo: Path) -> list[dict[str, str]]:
    p = repo / "ops/quant/backtest_trials.csv"
    if not p.exists():
        return []
    with p.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_통과한_실행은_한_줄_변이_실행은_안_적는다(sandbox: tuple[Path, Path, Path]) -> None:
    out, repo, script = sandbox
    _inputs(out)
    r = _run(script, MQO_REPO=str(repo))
    assert r.returncode == 0, r.stdout[-2000:]
    assert "NG 0" in r.stdout
    rows = _ledger(repo)
    assert len(rows) == 1 and rows[0]["kind"] == "hypothetical" and rows[0]["sharpe_per_period"]
    v = json.loads(rows[0]["variant_sharpes_json"])                  # 전략마다 하나 — EW · IV · 랭크EW 2개
    assert sorted(v) == ["동일가중(EW)", "랭크EW mom_63d", "랭크EW pb", "역변동성(IV)"]
    assert rows[0]["variants"] == "4"

    r = _run(script, MQO_REPO=str(repo), MQO_TRIALS="off")
    assert r.returncode == 0 and "MQO_TRIALS=off" in r.stdout
    assert len(_ledger(repo)) == 1                       # 변이 실행은 시도 수에 안 섞인다


def test_Actions에서는_GITHUB_WORKSPACE로_레포를_찾는다(sandbox: tuple[Path, Path, Path]) -> None:
    out, repo, script = sandbox
    _inputs(out)
    r = _run(script, GITHUB_WORKSPACE=str(repo))
    assert r.returncode == 0, r.stdout[-2000:]
    assert len(_ledger(repo)) == 1


def test_레포를_못_찾으면_NG이고_안_적는다(sandbox: tuple[Path, Path, Path]) -> None:
    out, repo, script = sandbox
    _inputs(out)
    r = _run(script)
    assert r.returncode == 1 and "as-of 검사 모듈을 불러왔다" in r.stdout
    assert _ledger(repo) == []


def test_공시_전_값을_쓴_패널은_NG이고_안_적는다(sandbox: tuple[Path, Path, Path]) -> None:
    out, repo, script = sandbox
    _inputs(out, leak=True)
    r = _run(script, MQO_REPO=str(repo))
    assert r.returncode == 1 and "룩어헤드" in r.stdout
    assert _ledger(repo) == []


def test_mutation_test는_변이_실행에_MQO_TRIALS_off를_붙인다() -> None:
    src = (REPO / "fundamentals_pipeline/mutation_test.py").read_text(encoding="utf-8")
    assert "SANDBOX_ENV = {**os.environ, 'MQO_TRIALS': 'off'}" in src
    assert "env=SANDBOX_ENV" in src
    assert src.count("subprocess.run(") == 1             # 다른 실행 경로가 생기면 여기서 다시 본다


def test_원장은_union으로_병합된다() -> None:
    attrs = subprocess.run(["git", "check-attr", "merge", "text", "--", "ops/quant/backtest_trials.csv"],
                           cwd=REPO, capture_output=True, text=True, check=False).stdout
    assert "merge: union" in attrs and "text: unset" in attrs
