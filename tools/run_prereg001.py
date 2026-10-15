"""PREREG-001 실행기 — 설계 구간(IS)만 돈다. 보류 구간(HO)은 열지 않는다 (2026-10-15).

사전등록: docs/수익길게손실짧게_사전등록_20261015.md. 규칙 계산은 src/multica_quant_ops/backtest/rules_sim.py.
이 실행기는 **가정 수익**을 잰다 — 실적이 아니다. 결과를 보고 규칙 · 후보 값 · 통과 기준을 바꾸지 않는다(PREREG-002).

★ 단계
  --stage main      24개 설정(진입 3 × k 2 × 청산 4) 설계 구간 평가 + 무작위 진입 대조군 200회 → 결과 CSV
  --stage ablation  main 결과의 설계 구간 순기대값 상위 3개에만 시간 스톱 부가(사전등록 §3-4) → 결과 CSV
★ 시도 원장
  --append-ledger 를 주면 ops/quant/backtest_trials.csv에 **한 줄**을 더한다(설정마다 기간당 샤프 = variant_sharpes_json).
  같은 설정(params_hash)·같은 표본 끝·같은 스크립트가 이미 있으면 더하지 않는다 — 재실행이 시도 수를 부풀리지 않게.
★ 보류 구간
  IS_END 뒤의 봉은 읽은 뒤 버린다(cut). 이 파일에는 HO를 여는 경로가 없다. 열려면 대표 승인 뒤 별도 PR이다(사전등록 §8 P5).
"""
from __future__ import annotations

import argparse
import csv
import os
import random
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

import benchmarks

from multica_quant_ops.backtest import rules_sim as rs
from multica_quant_ops.backtest import trials as tl

PREREG = "PREREG-001"
IS_END = "2023-12-29"          # 설계 구간 끝(사전등록 §2)
CONTROL_DRAWS = 200
SEED = "PREREG-001-seed"       # 대조군 · 자리 다툼 시드 — 고정
DECLARED_TRIALS = 27           # 사전등록 §3-4 합계(24 + 3)
MIN_TRADES = 30
CTRL_PCTILE = 90.0
SCRIPT = "tools/run_prereg001.py"
COST_TEXT = "편도 0.25% · 세금 · 환율 미반영"
RESULT_COLS = ["setting_id", "entry", "k", "exit", "time_stop", "n", "n_forced", "win_rate", "avg_win_r", "avg_loss_r",
               "payoff", "expectancy_r", "median_r", "max_consec_loss", "avg_hold", "n_gap_loss",
               "n_2022", "expectancy_2022_r", "ctrl_mean_r", "ctrl_p90_r", "ctrl_pctile",
               "ann_return_pct", "max_dd_pct", "sharpe_per_period", "n_months", "n_taken", "n_skipped", "dsr",
               "c1_n30", "c2_positive", "c3_ctrl90", "c4_neighbors", "pass_is"]


def load_bars(prices_path: Path, bench_path: Path) -> dict[str, rs.Bars]:
    """수정 OHLC(open · high · low는 adj/close 비율로 맞춘다) → {티커: Bars}. 벤치마크 전용 티커는 뺀다. IS_END 뒤는 버린다."""
    skip = {b.key for b in benchmarks.load(bench_path)} if bench_path.exists() else set()
    raw: dict[str, dict[str, tuple[float, float, float, float]]] = {}
    with open(prices_path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            tk = r["ticker"].strip()
            if tk in skip:
                continue
            d = r["timestamp"].strip()[:10]
            if d > IS_END:                      # 보류 구간은 읽지 않은 것으로 한다
                continue
            try:
                o, h, lo, c, a = (float(r[k]) for k in ("open", "high", "low", "close", "adj_close"))
            except (TypeError, ValueError):
                continue
            if min(o, h, lo, c, a) <= 0:
                continue
            k = a / c
            raw.setdefault(tk, {})[d] = (o * k, h * k, lo * k, a)
    out: dict[str, rs.Bars] = {}
    for tk, dd in raw.items():
        ds = sorted(dd)
        if len(ds) < rs.WARMUP + 2:
            continue
        v = [dd[d] for d in ds]
        out[tk] = rs.Bars(tk, ds, [x[0] for x in v], [x[1] for x in v], [x[2] for x in v], [x[3] for x in v])
    return out


def setting_id(entry: str, k: int, exit_id: str, time_stop: bool = False) -> str:
    return f"{entry}|k{k}|{exit_id}" + ("|T40" if time_stop else "")


def grid() -> list[tuple[str, int, str]]:
    return [(e, k, x) for e in rs.ENTRIES for k in rs.KS for x in rs.EXITS]


def neighbors(entry: str, k: int, exit_id: str) -> list[tuple[str, int, str]]:
    out = [(entry, 5 - k, exit_id)]                                  # k 2 ↔ 3
    if entry in ("E1a", "E1b"):
        out.append(("E1b" if entry == "E1a" else "E1a", k, exit_id))  # N 55 ↔ 100
    if exit_id in ("X1a", "X1b"):
        out.append((entry, k, "X1b" if exit_id == "X1a" else "X1a"))  # 트레일링 3 ↔ 4
    return out


def build_tables(bars, inds, ks_exits, time_stop=False):
    """{(k, exit): {티커: {t: Outcome|None}}} — 모든 신호 가능일의 결과(대조군 추출 · 실제 거래가 같이 쓴다)."""
    tabs: dict = {}
    for k, x in ks_exits:
        per: dict[str, dict[int, rs.Outcome | None]] = {}
        for tk, b in bars.items():
            ind = inds[tk]
            per[tk] = {t: rs.simulate_trade(b, ind, t, k, x, time_stop) for t in rs.eligible_signal_days(b)}
        tabs[(k, x)] = per
    return tabs


def actual_trades(entry, k, x, bars, inds, tabs) -> list[rs.Trade]:
    out: list[rs.Trade] = []
    for tk, b in bars.items():
        for o in rs.run_ticker(entry, k, x, b, inds[tk], table=tabs[(k, x)][tk]):
            out.append(rs.Trade(tk, b.date[o.e], b.date[o.x], o))
    return sorted(out, key=lambda t: (t.entry_date, t.ticker))


def control_means(trades: list[rs.Trade], bars, table, draws: int, seed: str) -> list[float]:
    """같은 청산 · k 규칙에 진입일만 무작위. 종목별 · 진입 연도별 개수를 실제와 같게 뽑는다(겹침 허용 — 거래 단위 통계)."""
    need: dict[tuple[str, str], int] = {}
    for t in trades:
        need[(t.ticker, t.entry_date[:4])] = need.get((t.ticker, t.entry_date[:4]), 0) + 1
    pools: dict[tuple[str, str], list[float]] = {}
    for (tk, yr) in need:
        b = bars[tk]
        pools[(tk, yr)] = [o.net_r for t, o in table[tk].items() if o is not None and b.date[o.e][:4] == yr]
    rng = random.Random(seed)
    means: list[float] = []
    keys = sorted(need)
    for _ in range(draws):
        s, n = 0.0, 0
        for key in keys:
            pool = pools[key]
            m = min(need[key], len(pool))
            if m:
                s += sum(rng.sample(pool, m))
                n += m
        means.append(s / n if n else 0.0)
    return means


def pctile_of(value: float, dist: list[float]) -> float:
    return 100.0 * sum(1 for d in dist if d < value) / len(dist)


def evaluate(settings, bars, inds, tabs, time_stop=False) -> list[dict]:
    rows: list[dict] = []
    for e, k, x in settings:
        trades = actual_trades(e, k, x, bars, inds, tabs)
        st = rs.trade_stats(trades)
        y22 = [t for t in trades if t.entry_date[:4] == "2022"]
        s22 = rs.trade_stats(y22)
        ctrl = control_means(trades, bars, tabs[(k, x)], CONTROL_DRAWS, f"{SEED}-{setting_id(e, k, x, time_stop)}") if trades else []
        curve = rs.portfolio_curve(trades, bars, f"{SEED}-{setting_id(e, k, x, time_stop)}")
        shp = rs.sharpe_per_period(curve.monthly)
        rows.append({
            "setting_id": setting_id(e, k, x, time_stop), "entry": e, "k": k, "exit": x, "time_stop": int(time_stop),
            "n": st.n, "n_forced": st.n_forced, "win_rate": st.win_rate, "avg_win_r": st.avg_win_r,
            "avg_loss_r": st.avg_loss_r, "payoff": st.payoff, "expectancy_r": st.expectancy_r,
            "median_r": st.median_r, "max_consec_loss": st.max_consec_loss, "avg_hold": st.avg_hold,
            "n_gap_loss": st.n_gap_loss, "n_2022": s22.n, "expectancy_2022_r": s22.expectancy_r,
            "ctrl_mean_r": statistics.mean(ctrl) if ctrl else None,
            "ctrl_p90_r": sorted(ctrl)[int(0.9 * len(ctrl)) - 1] if ctrl else None,
            "ctrl_pctile": pctile_of(st.expectancy_r, ctrl) if ctrl and st.expectancy_r is not None else None,
            "ann_return_pct": rs.ann_return_pct(curve), "max_dd_pct": rs.max_drawdown_pct(curve.equity),
            "sharpe_per_period": shp, "n_months": len(curve.monthly), "n_taken": curve.n_taken,
            "n_skipped": curve.n_skipped, "dsr": None,
        })
    return rows


def judge(rows: list[dict], variance: float | None) -> None:
    """사전등록 §6 ①~④와 DSR(참고)을 행에 적는다. 판정 문턱은 사전등록 그대로."""
    by = {(r["entry"], r["k"], r["exit"]): r for r in rows}
    for r in rows:
        exp = r["expectancy_r"]
        r["c1_n30"] = int(r["n"] >= MIN_TRADES)
        r["c2_positive"] = int(exp is not None and exp > 0 and r["c1_n30"] == 1)
        r["c3_ctrl90"] = int(r["ctrl_pctile"] is not None and r["ctrl_pctile"] >= CTRL_PCTILE and r["c1_n30"] == 1)
        nb = [by[n] for n in neighbors(r["entry"], r["k"], r["exit"]) if n in by]
        ok = bool(nb) and exp is not None and exp > 0 and all(
            n["expectancy_r"] is not None and n["expectancy_r"] > 0 and n["expectancy_r"] >= 0.5 * exp for n in nb)
        r["c4_neighbors"] = int(ok)
        r["pass_is"] = int(r["c1_n30"] and r["c2_positive"] and r["c3_ctrl90"] and r["c4_neighbors"])
        if variance is not None and r["sharpe_per_period"] is not None and r["n_months"] >= 2:
            try:
                r["dsr"] = tl.deflated_sharpe(r["sharpe_per_period"], DECLARED_TRIALS, variance, r["n_months"])
            except ValueError:
                r["dsr"] = None


def fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.4f}"
    return str(v)


def write_results(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(RESULT_COLS)
        for r in rows:
            w.writerow([fmt(r.get(c)) for c in RESULT_COLS])


def ledger_trial(rows, n_tickers, stage, ledger_path: Path):
    """원장에 더할 Trial과 중복 여부. 요약 = 설계 구간 순기대값이 가장 높은 설정의 포트폴리오 곡선(참고용)."""
    params = {"prereg": PREREG, "stage": stage, "is_end": IS_END, "cost": rs.COST, "seed": SEED,
              "settings": [r["setting_id"] for r in rows], "control_draws": CONTROL_DRAWS,
              "warmup": rs.WARMUP, "cooldown": rs.COOLDOWN, "r_pct": rs.R_PCT, "name_cap": rs.NAME_CAP,
              "max_open": rs.MAX_OPEN}
    best = max((r for r in rows if r["expectancy_r"] is not None), key=lambda r: r["expectancy_r"], default=None)
    sharpes = {r["setting_id"]: r["sharpe_per_period"] for r in rows}
    t = tl.Trial(
        script=SCRIPT, params=params, sample_start="종목별 첫 252봉 이후", sample_end=IS_END, n_tickers=n_tickers,
        cost_assumption=COST_TEXT, variants=len(rows), variant_sharpes=sharpes,
        summary_basis=f"{PREREG} {stage} · 설계 구간 · 순기대값 최고 설정 {best['setting_id'] if best else '-'}의 월간 포트폴리오 곡선 (참고)",
        ann_return_pct=best["ann_return_pct"] if best else None, max_drawdown_pct=best["max_dd_pct"] if best else None,
        sharpe_per_period=best["sharpe_per_period"] if best else None, n_obs=best["n_months"] if best else 0,
        periods_per_year=12, note="가정 수익 · 보류 구간 미개봉 · 생존 편향 · 강세장 편향")
    dup = any(r.get("script") == SCRIPT and r.get("params_hash") == tl.params_hash(params) and r.get("sample_end") == IS_END
              for r in tl.read_trials(ledger_path))
    return t, dup


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--stage", choices=("main", "ablation"), default="main")
    ap.add_argument("--prices", default=str(REPO / "ops/prices/prices_long_history.csv"))
    ap.add_argument("--bench", default=str(REPO / benchmarks.DEFAULT_PATH))
    ap.add_argument("--out", default=str(REPO / "ops/quant/prereg001_is_results.csv"))
    ap.add_argument("--ablation-out", default=str(REPO / "ops/quant/prereg001_is_ablation.csv"))
    ap.add_argument("--ledger", default=str(REPO / "ops/quant/backtest_trials.csv"))
    ap.add_argument("--append-ledger", action="store_true")
    a = ap.parse_args(argv)

    bars = load_bars(Path(a.prices), Path(a.bench))
    assert all(b.date[-1] <= IS_END for b in bars.values()), "보류 구간 봉이 들어왔다"
    inds = {tk: rs.indicators(b) for tk, b in bars.items()}
    ledger = Path(a.ledger)

    if a.stage == "main":
        tabs = build_tables(bars, inds, [(k, x) for k in rs.KS for x in rs.EXITS])
        rows = evaluate(grid(), bars, inds, tabs)
        sh = [r["sharpe_per_period"] for r in rows if r["sharpe_per_period"] is not None]
        judge(rows, statistics.variance(sh) if len(sh) > 1 else None)
        write_results(rows, Path(a.out))
        out = a.out
        stage_rows = rows
    else:
        with open(a.out, encoding="utf-8") as fh:
            main_rows = list(csv.DictReader(fh))
        top = sorted((r for r in main_rows if r["expectancy_r"]), key=lambda r: -float(r["expectancy_r"]))[:3]
        sel = [(r["entry"], int(r["k"]), r["exit"]) for r in top]
        tabs = build_tables(bars, inds, sorted({(k, x) for _, k, x in sel}), time_stop=True)
        rows = evaluate(sel, bars, inds, tabs, time_stop=True)
        sh = [r["sharpe_per_period"] for r in rows if r["sharpe_per_period"] is not None]
        judge(rows, statistics.variance(sh) if len(sh) > 1 else None)
        write_results(rows, Path(a.ablation_out))
        out = a.ablation_out
        stage_rows = rows

    msg = f"{out}: {len(stage_rows)}설정 · 종목 {len(bars)} · 설계 구간 끝 {IS_END}"
    if a.append_ledger:
        trial, dup = ledger_trial(stage_rows, len(bars), a.stage, ledger)
        if dup:
            msg += " · 원장: 같은 설정이 이미 있어 더하지 않음"
        else:
            tl.append_trial(ledger, trial)
            msg += " · 원장 한 줄 추가"
    print(msg, file=sys.stderr)
    return 0


if __name__ == "__main__":
    os.chdir(REPO)
    sys.exit(main())
