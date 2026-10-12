"""섀넌의 도깨비(종목별 주식:현금 고정 비율 재조정) 백테스트 — 2026-10-12.

코어 편입 종목(ops/ledgers/core_watch.csv의 status 편입·보유)을 ops/prices/prices_long_history.csv의
월말 수정종가로 돌려, 그냥 들고 있기(BH)와 주식 50·60·70% 재조정을 비교한다.
- 재조정: 월말마다 주식 비중이 목표에서 밴드(기본 5%p) 이상 벗어나면 목표로 되돌린다. 거래비용 0.25%.
- 현금 수익률: 연 3.5%(MMF · 단기채 가정) — 0%로도 돌려 볼 수 있다(--cash 0).
- 「도깨비 효과」 = 재조정 결과 ÷ 같은 비율로 처음 나누고 손대지 않은 결과 − 1. 양수면 변동성에서 이득을 본 것.
읽기 전용 — 아무 파일도 쓰지 않는다(표준 출력에 마크다운 표).
사용: python3 tools/shannon_backtest.py [--band 5] [--cash 3.5] [--fee 0.25]
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PRICES = REPO / "ops/prices/prices_long_history.csv"
CORE = REPO / "ops/ledgers/core_watch.csv"


def month_ends(rows: list[tuple[str, float]]) -> list[tuple[str, float]]:
    last: dict[str, tuple[str, float]] = {}
    for d, c in sorted(rows):
        last[d[:7]] = (d, c)
    return [last[k] for k in sorted(last)]


def rebalance(series: list[float], ratio: float, band: float, cash_yield: float, fee: float) -> tuple[float, float, int]:
    """시작 1원 → (최종 가치, 최대 낙폭, 재조정 횟수)."""
    p0 = series[0]
    sh, cash = ratio / p0, 1 - ratio
    peak, mdd, trades = 1.0, 0.0, 0
    for p in series[1:]:
        cash *= 1 + cash_yield / 12
        v = sh * p + cash
        if abs(sh * p / v - ratio) >= band:
            tgt = v * ratio / p
            dq = tgt - sh
            cash -= dq * p + abs(dq) * p * fee
            sh = tgt
            trades += 1
        v = sh * p + cash
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    return sh * series[-1] + cash, mdd, trades


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--band", type=float, default=5.0)
    ap.add_argument("--cash", type=float, default=3.5)
    ap.add_argument("--fee", type=float, default=0.25)
    a = ap.parse_args()
    core = [r["ticker"] for r in csv.DictReader(CORE.open(encoding="utf-8-sig")) if r["status"] in ("편입", "보유")]
    px: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for r in csv.DictReader(PRICES.open(encoding="utf-8")):
        if r["ticker"] in core:
            try:
                px[r["ticker"]].append((r["timestamp"][:10], float(r["adj_close"] or r["close"])))
            except ValueError:
                pass
    cy, band, fee = a.cash / 100, a.band / 100, a.fee / 100
    print(f"| 종목 | 시작 | 개월 | 그냥 보유 연%/최대낙폭 | 50:50 | 60:40 | 70:30 | 도깨비 효과(50) |")
    print("|---|---|---|---|---|---|---|---|")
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
            v50 = v if r == 0.5 else v50
            cells.append(f"{(v ** (1 / yrs) - 1) * 100:.1f}%/{mdd * 100:.0f}% ({tr}회)")
        mix = 0.5 * bh + 0.5 * (1 + cy / 12) ** n
        cells.append(f"{(v50 / mix - 1) * 100:+.1f}%")
        print(f"| {t} | {me[0][0][:7]} | {n} | " + " | ".join(cells) + " |")
    print(f"\n조건: 월말 수정종가 · 밴드 {a.band}%p · 거래비용 {a.fee}% · 현금 연 {a.cash}% · 세금 미반영")


if __name__ == "__main__":
    main()
