"""「수익은 길게, 손실은 짧게」 규칙 시뮬레이터 — PREREG-001 (docs/수익길게손실짧게_사전등록_20261015.md).

사전등록의 규칙을 **그대로** 옮긴 순수 계산이다(입출력 · 원장 기록은 tools/run_prereg001.py).
이 파일의 값은 가정 수익이다 — 실적이 아니다. 결과를 보고 규칙 · 후보 값을 바꾸지 않는다(바꾸려면 PREREG-002).

규칙 요약 (사전등록 §3 · §4)
  신호 t일 종가 → 체결 t+1일 종가. 종목당 동시 1포지션, 청산 뒤 5거래일 재진입 금지.
  진입  E1a/E1b: 종가 > 50일선 > 200일선 이고 종가 ≥ 직전 N(55/100)일 종가 최고
        E2: 52주 낙폭 ≤ −25% 이고 200일선 대비 ≥ −5% 인 상태가 **새로 시작된 날**(전날은 아님) — 가격 부분만
  스톱  체결가 − k×ATR14(t일 Wilder), R = 체결가 − 스톱. 올리기만 한다. +1R 종가 이후 스톱 ≥ 체결가(본전).
        장중 저가 ≤ 스톱이면 스톱가 청산, 시가가 이미 스톱 이하면 시가 청산(갭).
  청산  X0 고정 +3R(같은 날 스톱도 닿으면 스톱이 먼저 — 보수적) · X1a/X1b 샹들리에 3/4×ATR ·
        X2 min(샹들리에 3×ATR, 50일선) — 모두 스톱은 올리기만. 트레일링은 체결 다음 날 종가부터 쓴다.
  시간 스톱(ablation): 체결 후 40거래일 안에 종가가 체결가+0.5R에 한 번도 못 닿으면 41번째 날 종가 청산.
  비용  체결마다 편도 COST(0.25%) — 순R = (청산가×(1−c) − 체결가×(1+c)) ÷ R.
  표본  입력 봉은 호출 쪽이 구간 끝까지 **잘라서** 준다. 끝 봉에서 열려 있으면 그 종가로 강제 청산(forced).

지표는 전부 인과적이다(t일 값이 t일까지의 봉만 쓴다) — 잘라서 다시 계산해도 같은 값이어야 한다(tests가 확인).
"""
from __future__ import annotations

import math
import random
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field

WARMUP = 252           # 종목별 첫 252봉은 지표 준비 구간 — 진입하지 않는다
ATR_N = 14
COOLDOWN = 5
COST = 0.0025          # 편도
TARGET_R = 3.0         # X0 고정 목표
BREAKEVEN_R = 1.0
TIME_STOP_DAYS = 40
TIME_STOP_R = 0.5
DD_WINDOW = 252
E2_DD, E2_MA200 = -25.0, -5.0

ENTRIES = ("E1a", "E1b", "E2")
EXITS = ("X0", "X1a", "X1b", "X2")
KS = (2, 3)
BREAKOUT_N = {"E1a": 55, "E1b": 100}
CHANDELIER_M = {"X1a": 3.0, "X1b": 4.0, "X2": 3.0}


@dataclass(frozen=True)
class Bars:
    """한 종목의 수정 OHLC(날짜 오름차순). 각 리스트 길이 같다."""
    ticker: str
    date: list[str]
    open: list[float]
    high: list[float]
    low: list[float]
    close: list[float]

    def __len__(self) -> int:
        return len(self.date)

    def cut(self, last_date: str) -> Bars:
        """date ≤ last_date 인 앞부분."""
        n = sum(1 for d in self.date if d <= last_date)
        return Bars(self.ticker, self.date[:n], self.open[:n], self.high[:n], self.low[:n], self.close[:n])


@dataclass
class Indicators:
    atr: list[float | None]       # Wilder ATR14, t일까지의 봉
    ma50: list[float | None]
    ma200: list[float | None]
    dd52: list[float | None]      # 52주 낙폭 % (≤ 0)
    ma200_pct: list[float | None]
    hi: dict[int, list[float | None]] = field(default_factory=dict)   # N → 직전 N일 종가 최고(t일 제외)


def indicators(b: Bars, breakouts: Sequence[int] = (55, 100)) -> Indicators:
    n = len(b)
    c = b.close
    tr = [0.0] * n
    for i in range(1, n):
        pc = c[i - 1]
        tr[i] = max(b.high[i] - b.low[i], abs(b.high[i] - pc), abs(b.low[i] - pc))
    atr: list[float | None] = [None] * n
    if n > ATR_N:
        a = sum(tr[1:ATR_N + 1]) / ATR_N
        atr[ATR_N] = a
        for i in range(ATR_N + 1, n):
            a = (a * (ATR_N - 1) + tr[i]) / ATR_N
            atr[i] = a

    def sma(w: int) -> list[float | None]:
        out: list[float | None] = [None] * n
        s = 0.0
        for i in range(n):
            s += c[i]
            if i >= w:
                s -= c[i - w]
            if i >= w - 1:
                out[i] = s / w
        return out

    ma50, ma200 = sma(50), sma(200)
    dd52: list[float | None] = [None] * n
    for i in range(DD_WINDOW - 1, n):
        dd52[i] = (c[i] / max(c[i - DD_WINDOW + 1:i + 1]) - 1) * 100
    m200p = [None if ma200[i] is None else (c[i] / ma200[i] - 1) * 100 for i in range(n)]  # type: ignore[operator]
    hi: dict[int, list[float | None]] = {}
    for N in breakouts:
        h: list[float | None] = [None] * n
        for i in range(N, n):
            h[i] = max(c[i - N:i])
        hi[N] = h
    return Indicators(atr, ma50, ma200, dd52, m200p, hi)


def signal(entry: str, ind: Indicators, b: Bars, t: int) -> bool:
    c = b.close[t]
    if entry in BREAKOUT_N:
        m50, m200, h = ind.ma50[t], ind.ma200[t], ind.hi[BREAKOUT_N[entry]][t]
        return None not in (m50, m200, h) and c > m50 > m200 and c >= h  # type: ignore[operator]
    if entry == "E2":
        def on(i: int) -> bool:
            d, m = ind.dd52[i], ind.ma200_pct[i]
            return d is not None and m is not None and d <= E2_DD and m >= E2_MA200
        return on(t) and t >= 1 and not on(t - 1)
    raise ValueError(entry)


@dataclass(frozen=True)
class Outcome:
    e: int             # 체결 봉 인덱스
    x: int             # 청산 봉 인덱스
    price_in: float
    price_out: float
    r_unit: float      # 1R (가격 단위)
    forced: bool
    reason: str        # stop · gap · target · time · forced

    @property
    def gross_r(self) -> float:
        return (self.price_out - self.price_in) / self.r_unit

    @property
    def net_r(self) -> float:
        return (self.price_out * (1 - COST) - self.price_in * (1 + COST)) / self.r_unit


def simulate_trade(b: Bars, ind: Indicators, t: int, k: float, exit_id: str, time_stop: bool = False) -> Outcome | None:
    """신호 t → 체결 t+1. 봉이 모자라거나 ATR이 없거나 R ≤ 0이면 None."""
    n = len(b)
    e = t + 1
    a = ind.atr[t]
    if e >= n or a is None or a <= 0:
        return None
    p = b.close[e]
    stop = p - k * a
    r = p - stop
    if r <= 0:
        return None
    target = p + TARGET_R * r
    hh = p
    touched_half = False
    for i in range(e + 1, n):
        o, lo, hi_, cl = b.open[i], b.low[i], b.high[i], b.close[i]
        if o <= stop:
            return Outcome(e, i, p, o, r, False, "gap")
        if lo <= stop:
            return Outcome(e, i, p, stop, r, False, "stop")
        if exit_id == "X0" and hi_ >= target:
            return Outcome(e, i, p, max(o, target) if o >= target else target, r, False, "target")
        if time_stop and i - e == TIME_STOP_DAYS + 1 and not touched_half:   # 40번째 날 종가까지의 기록으로 판정
            return Outcome(e, i, p, cl, r, False, "time")
        hh = max(hh, cl)
        if cl >= p + BREAKEVEN_R * r:
            stop = max(stop, p)
        if cl >= p + TIME_STOP_R * r:
            touched_half = True
        ai = ind.atr[i]
        if ai is not None and exit_id in CHANDELIER_M:
            ch = hh - CHANDELIER_M[exit_id] * ai
            if exit_id == "X2":
                m50 = ind.ma50[i]
                ch = min(ch, m50) if m50 is not None else ch
            stop = max(stop, ch)
    return Outcome(e, n - 1, p, b.close[n - 1], r, True, "forced")


def eligible_signal_days(b: Bars) -> range:
    """진입 신호를 볼 수 있는 t — 준비 구간 뒤부터 마지막 봉 직전까지."""
    return range(WARMUP, len(b) - 1)


def run_ticker(entry: str, k: float, exit_id: str, b: Bars, ind: Indicators, time_stop: bool = False,
               table: dict[int, Outcome | None] | None = None) -> list[Outcome]:
    """한 종목의 실제 거래 열. table이 있으면 (t → Outcome) 미리 잰 값을 쓴다(같은 값)."""
    out: list[Outcome] = []
    next_ok = WARMUP
    for t in eligible_signal_days(b):
        if t < next_ok or not signal(entry, ind, b, t):
            continue
        o = table[t] if table is not None and t in table else simulate_trade(b, ind, t, k, exit_id, time_stop)
        if o is None:
            continue
        out.append(o)
        next_ok = o.x + COOLDOWN
    return out


# ── 통계 ────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Trade:
    ticker: str
    entry_date: str
    exit_date: str
    out: Outcome


@dataclass(frozen=True)
class Stats:
    n: int
    n_forced: int
    win_rate: float | None
    avg_win_r: float | None
    avg_loss_r: float | None
    payoff: float | None
    expectancy_r: float | None
    median_r: float | None
    max_consec_loss: int
    avg_hold: float | None
    n_gap_loss: int


def trade_stats(trades: Sequence[Trade]) -> Stats:
    n = len(trades)
    if n == 0:
        return Stats(0, 0, None, None, None, None, None, None, 0, None, 0)
    rs = [t.out.net_r for t in trades]
    wins = [r for r in rs if r > 0]
    losses = [-r for r in rs if r <= 0]
    aw = statistics.mean(wins) if wins else None
    al = statistics.mean(losses) if losses else None
    pay = aw / al if aw is not None and al not in (None, 0) else None
    run = best = 0
    for t in sorted(trades, key=lambda t: (t.exit_date, t.ticker)):
        run = run + 1 if t.out.net_r <= 0 else 0
        best = max(best, run)
    return Stats(n, sum(1 for t in trades if t.out.forced), len(wins) / n, aw, al, pay, statistics.mean(rs),
                 statistics.median(rs), best, statistics.mean(t.out.x - t.out.e for t in trades),
                 sum(1 for t in trades if t.out.gross_r < -1.0 - 1e-9))


# ── 포트폴리오 곡선 (2차) ────────────────────────────────────────────────────
R_PCT = 0.005          # 1R = NAV 0.5%
NAME_CAP = 0.05
MAX_OPEN = 20


@dataclass(frozen=True)
class Curve:
    dates: list[str]
    equity: list[float]
    monthly: list[float]       # 월간 수익률
    n_taken: int
    n_skipped: int


def portfolio_curve(trades: Sequence[Trade], bars: dict[str, Bars], seed: str) -> Curve:
    """거래 열 → NAV 곡선. 1R = NAV 0.5%, 종목 5% 상한, 동시 20종목, 자리가 모자라면 시드 고정 무작위 순서.
    체결 수량은 체결 때 정해 고정한다. 매일 종가로 평가하고 청산은 청산가로 닫는다(비용은 편도 COST)."""
    if not trades:
        return Curve([], [], [], 0, 0)
    by_entry: dict[str, list[Trade]] = {}
    for tr in trades:
        by_entry.setdefault(tr.entry_date, []).append(tr)
    first = min(by_entry)
    last = max(t.exit_date for t in trades)
    dates = sorted({d for b in bars.values() for d in b.date if first <= d <= last})
    didx = {tk: {d: i for i, d in enumerate(b.date)} for tk, b in bars.items()}
    cash, nav = 1.0, 1.0
    open_pos: list[tuple[Trade, float]] = []          # (거래, 수량)
    eq: list[float] = []
    taken = skipped = 0
    for d in dates:
        # 청산 먼저
        still: list[tuple[Trade, float]] = []
        for tr, sh in open_pos:
            if tr.exit_date == d:
                cash += sh * tr.out.price_out * (1 - COST)
            else:
                still.append((tr, sh))
        open_pos = still
        # 평가 → NAV
        def mark(tr: Trade, sh: float, d=d) -> float:
            i = didx[tr.ticker].get(d)
            if i is None:       # 그날 봉이 없으면 직전 종가
                dd = [x for x in bars[tr.ticker].date if x <= d]
                i = didx[tr.ticker][dd[-1]]
            return sh * bars[tr.ticker].close[i]
        nav = cash + sum(mark(tr, sh) for tr, sh in open_pos)
        # 체결
        cands = list(by_entry.get(d, []))
        if cands:
            random.Random(f"{seed}-{d}").shuffle(cands)
            for tr in cands:
                if len(open_pos) >= MAX_OPEN:
                    skipped += 1
                    continue
                w = min(R_PCT / (tr.out.r_unit / tr.out.price_in), NAME_CAP)
                value = min(w * nav, cash / (1 + COST))
                if value <= 0:
                    skipped += 1
                    continue
                sh = value / tr.out.price_in
                cash -= value * (1 + COST)
                open_pos.append((tr, sh))
                taken += 1
            nav = cash + sum(mark(tr, sh) for tr, sh in open_pos)
        eq.append(nav)
    # 월간 수익률(월말 NAV 기준, 첫 달은 1.0에서 시작)
    month_end: dict[str, float] = {}
    for d, v in zip(dates, eq, strict=True):
        month_end[d[:7]] = v
    vals = [1.0] + [month_end[m] for m in sorted(month_end)]
    monthly = [vals[i] / vals[i - 1] - 1 for i in range(1, len(vals))]
    return Curve(dates, eq, monthly, taken, skipped)


def max_drawdown_pct(equity: Sequence[float]) -> float | None:
    if not equity:
        return None
    peak, worst = equity[0], 0.0
    for v in equity:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst * 100


def ann_return_pct(curve: Curve) -> float | None:
    if not curve.dates or len(curve.monthly) < 2:
        return None
    total = curve.equity[-1]
    years = len(curve.monthly) / 12
    return (total ** (1 / years) - 1) * 100 if total > 0 else None


def sharpe_per_period(returns: Sequence[float]) -> float | None:
    if len(returns) < 2:
        return None
    sd = statistics.stdev(returns)
    return statistics.mean(returns) / sd if sd > 0 else None


def is_finite(x: float | None) -> bool:
    return x is not None and math.isfinite(x)
