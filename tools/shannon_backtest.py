"""섀넌의 도깨비(종목별 주식:현금 고정 비율 재조정) 백테스트 — 2026-10-12.

코어 편입 종목(ops/ledgers/core_watch.csv의 status 편입·보유)을 ops/prices/prices_long_history.csv의
월말 수정종가로 돌려, 그냥 들고 있기(BH)와 주식 50·60·70% 재조정을 비교한다.
- 재조정: 월말마다 주식 비중이 목표에서 밴드(기본 5%p) 이상 벗어나면 목표로 되돌린다. 거래비용 0.25%.
- 현금 수익률: 연 3.5%(MMF · 단기채 가정) — 0%로도 돌려 볼 수 있다(--cash 0).
- 「도깨비 효과」 = 재조정 결과 ÷ 같은 비율로 처음 나누고 손대지 않은 결과 − 1. 양수면 변동성에서 이득을 본 것.
표준 출력에 마크다운 표. 쓰는 파일은 하나 — 실행마다 ops/quant/backtest_trials.csv(append-only)에 한 줄을 더한다
(2026-10-12 P-3: 「몇 번 시도했나」가 Deflated Sharpe의 입력이다. 요약은 종목별 50:50의 중앙값).
사용: python3 tools/shannon_backtest.py [--band 5] [--cash 3.5] [--fee 0.25] [--trials 경로]
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from multica_quant_ops.backtest import trials as T

PRICES = REPO / "ops/prices/prices_long_history.csv"
CORE = REPO / "ops/ledgers/core_watch.csv"
TRIALS = REPO / "ops/quant/backtest_trials.csv"


def month_ends(rows: list[tuple[str, float]]) -> list[tuple[str, float]]:
    last: dict[str, tuple[str, float]] = {}
    for d, c in sorted(rows):
        last[d[:7]] = (d, c)
    return [last[k] for k in sorted(last)]


def simulate(series: list[float], ratio: float, band: float, cash_yield: float, fee: float) -> tuple[list[float], int]:
    """시작 1원 → (월말 가치 경로 — 첫 값 1.0, 재조정 횟수)."""
    p0 = series[0]
    sh, cash = ratio / p0, 1 - ratio
    path, trades = [1.0], 0
    for p in series[1:]:
        cash *= 1 + cash_yield / 12
        v = sh * p + cash
        if abs(sh * p / v - ratio) >= band:
            tgt = v * ratio / p
            dq = tgt - sh
            cash -= dq * p + abs(dq) * p * fee
            sh = tgt
            trades += 1
        path.append(sh * p + cash)
    return path, trades


def rebalance(series: list[float], ratio: float, band: float, cash_yield: float, fee: float) -> tuple[float, float, int]:
    """시작 1원 → (최종 가치, 최대 낙폭, 재조정 횟수)."""
    path, trades = simulate(series, ratio, band, cash_yield, fee)
    peak, mdd = path[0], 0.0
    for v in path:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    return path[-1], mdd, trades


def monthly_returns(path: list[float]) -> list[float]:
    return [b / a - 1 for a, b in pairwise(path)]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--band", type=float, default=5.0)
    ap.add_argument("--cash", type=float, default=3.5)
    ap.add_argument("--fee", type=float, default=0.25)
    ap.add_argument("--trials", type=Path, default=TRIALS, help="시도 원장 (append-only)")
    a = ap.parse_args(argv)
    core = [r["ticker"] for r in csv.DictReader(CORE.open(encoding="utf-8-sig")) if r["status"] in ("편입", "보유")]
    px: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for r in csv.DictReader(PRICES.open(encoding="utf-8")):
        if r["ticker"] in core:
            try:
                px[r["ticker"]].append((r["timestamp"][:10], float(r["adj_close"] or r["close"])))
            except ValueError:
                pass
    cy, band, fee = a.cash / 100, a.band / 100, a.fee / 100
    print(T.DISCLAIMER + "\n")
    print("| 종목 | 시작 | 개월 | 그냥 보유 연%/최대낙폭 | 50:50 | 60:40 | 70:30 | 도깨비 효과(50) |")
    print("|---|---|---|---|---|---|---|---|")
    done: list[tuple[str, str, float, float, float | None, int]] = []   # 종목 · 시작 · 끝 · 50:50 연%·낙폭%·월샤프 · 개월
    ratio_srs: dict[float, list[float]] = {0.5: [], 0.6: [], 0.7: []}    # 비율별 종목 월샤프 — 시도는 비율 하나씩
    for t in core:
        me = month_ends(px.get(t, []))
        if len(me) < 24:
            print(f"| {t} | — | {len(me)} | 이력 부족 | | | | |")
            continue
        s = [c for _, c in me]
        n = len(s) - 1
        yrs = n / 12
        bh = s[-1] / s[0]
        pk, mbh = s[0], 0.0
        for p in s:
            pk = max(pk, p)
            mbh = min(mbh, p / pk - 1)
        cells = [f"{(bh ** (1 / yrs) - 1) * 100:.1f}%/{mbh * 100:.0f}%"]
        v50 = None
        for r in (0.5, 0.6, 0.7):
            v, mdd, tr = rebalance(s, r, band, cy, fee)
            sr = T.period_sharpe(monthly_returns(simulate(s, r, band, cy, fee)[0]))
            if sr is not None:
                ratio_srs[r].append(sr)
            if r == 0.5:
                v50 = v
                done.append((me[0][0], me[-1][0], (v ** (1 / yrs) - 1) * 100, mdd * 100, sr, n))
            cells.append(f"{(v ** (1 / yrs) - 1) * 100:.1f}%/{mdd * 100:.0f}% ({tr}회)")
        mix = 0.5 * bh + 0.5 * (1 + cy / 12) ** n
        cells.append(f"{(v50 / mix - 1) * 100:+.1f}%")
        print(f"| {t} | {me[0][0][:7]} | {n} | " + " | ".join(cells) + " |")
    print(f"\n조건: 월말 수정종가 · 밴드 {a.band}%p · 거래비용 {a.fee}% · 현금 연 {a.cash}% · 세금 미반영")
    if not done:
        print("시도 기록: 평가한 종목이 없어 적지 않았다")
        return
    srs = [d[4] for d in done if d[4] is not None]
    row = T.append_trial(a.trials, T.Trial(
        script="tools/shannon_backtest.py",
        params={"band_pct": a.band, "cash_pct": a.cash, "fee_pct": a.fee, "ratios": [0.5, 0.6, 0.7],
                "universe": "core_watch 편입·보유", "freq": "월말"},
        sample_start=min(d[0] for d in done), sample_end=max(d[1] for d in done),
        n_tickers=len(done), cost_assumption=f"거래비용 {a.fee}% · 현금 연 {a.cash}% · 세금 미반영",
        variants=3, summary_basis="50:50 · 종목별 값의 중앙값",
        ann_return_pct=statistics.median(d[2] for d in done),
        max_drawdown_pct=statistics.median(d[3] for d in done),
        sharpe_per_period=statistics.median(srs) if srs else None,
        n_obs=int(statistics.median(d[5] for d in done)), periods_per_year=12,
        note="종목마다 시작월이 다르다 — 표본 기간은 가장 이른 시작~가장 늦은 끝",
        variant_sharpes={f"{round(r * 100)}:{round((1 - r) * 100)}": (statistics.median(v) if v else None)
                         for r, v in ratio_srs.items()},
    ))
    print(f"시도 기록: {a.trials.name}에 한 줄 (params {row['params_hash']} · 이 스크립트 누적 "
          f"{T.trial_stats(T.read_trials(a.trials), 'tools/shannon_backtest.py').n_trials}회)")


if __name__ == "__main__":
    main()
