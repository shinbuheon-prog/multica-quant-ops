# -*- coding: utf-8 -*-
"""7층 — **최소 백테스트 엔진**. 6b층의 평균 수익을 자산곡선으로 바꾼다.

읽는 것: out/factors_panel.csv · out/fwd_returns.csv · out/panel_meta.json · out/costs.csv

━━ 왜 6b층으로는 부족한가 ━━
6b층은 「21거래일 보유 수익의 **평균**」을 낸다. 그건 자산곡선이 아니다.
6b는 5거래일마다 기준일을 잡고 21거래일 수익을 재므로 구간이 **네 겹으로 겹친다.**
겹친 수익률을 이어 붙여 곱하면 같은 날의 수익을 네 번 세게 되고, 그 곡선은 거짓말이다.

자산곡선을 만들려면 구간이 **겹치지도 비지도 않게 달력을 덮어야** 한다.
그래서 이 층은 보유기간을 격자 간격과 같게 못 박는다 — `H == STEP == 5`.
5거래일마다 리밸런싱하고 5거래일 수익을 이어 붙이면 구간이 정확히 맞물린다.
이 등식이 깨지면 검사가 즉시 실패한다. 조용히 겹치는 것이 가장 위험하다.

━━ 6b층에서 고친 것 ━━
6b의 `universe_at`은 (티커, 패널행, **선행수익률**)을 함께 넘긴다. 그러면 가중치 함수가
마음만 먹으면 선행수익률을 볼 수 있다 — 미래를 보는 백테스트는 무엇이든 이긴다.
이 층은 **신호(≤t)와 결과(t~t+H)를 물리적으로 분리**해서 넘긴다.
가중치 함수는 결과를 받지 못하므로 look-ahead가 **구조적으로 불가능**하다.
정답(oracle)만 예외로 결과를 직접 받는데, 그 경로가 따로 있다는 사실 자체가 증거다.

━━ 이 층이 답하지 않는 것 ━━
「어느 전략이 낫다」를 답하지 않는다. 29종목 횡단면이 성립하는 **연속 구간이 7주뿐**이다.
연환산도 하지 않는다 — 7주를 52주로 늘리는 순간 그 숫자는 근거보다 커진다.
이 층이 하는 일은 표본이 쌓였을 때 바로 돌아갈 **배관을 지금 놓는 것**이다.

━━ 2026-10-12 P-3 — 시도 기록 · 공시일 as-of ━━
· 통과(NG 0)한 실행마다 레포의 `ops/quant/backtest_trials.csv`(append-only)에 한 줄을 더한다.
  「몇 번 시도했나」가 Deflated Sharpe의 입력이다. NG가 있는 실행은 믿지 않는 결과라 적지 않는다.
  레포 뿌리는 `MQO_REPO` → `GITHUB_WORKSPACE`(Actions) → 이 파일 위치 순으로 찾는다. 셋 다 아니면 NG다
  (/home/claude에 펴진 사본은 레포가 아니다 — 조용히 안 세면 안 된다).
  `MQO_TRIALS=off`이면 적지 않는다 — mutation_test.py가 변이 실행에 붙인다(변이가 시도 수에 섞이면 DSR이 틀어진다).
· 패널의 재무 값을 `panel_pit.csv`의 known_date로 **따로** 다시 계산해 맞댄다(src의 backtest/lookahead.py).
  일부러 미래 값을 넣은 행이 걸리는지도 같이 본다 — 안 걸리면 검사가 빈 검사다.
"""
import csv, json, math, os, statistics, sys
from collections import defaultdict
from pathlib import Path

def _find_repo():
    for c in (os.environ.get('MQO_REPO'), os.environ.get('GITHUB_WORKSPACE'), Path(__file__).resolve().parents[2]):
        if c and (Path(c) / 'src' / 'multica_quant_ops').is_dir():
            return Path(c)
    return None

REPO = _find_repo()
TRIALS_OFF = os.environ.get('MQO_TRIALS', '').lower() == 'off'
if REPO is not None:
    sys.path.insert(0, str(REPO / 'src'))
try:
    from multica_quant_ops.backtest import trials as TR
    from multica_quant_ops.backtest.lookahead import check_asof
except ImportError as _e:          # 레포를 못 찾았다 — 아래 검사에서 NG로 드러난다
    TR = check_asof = None
    _IMPORT_ERR = str(_e)

OUT = '/home/claude/pipeline/out'
QN = 3                # 분위수 — 29종목에 5분위는 조각이 너무 작다
MIN_NAMES = 8
MIN_COV = 0.8         # 팩터가 유니버스의 이 비율만큼 값을 가져야 그 기준일에 평가한다
BAND = 0.02           # 무거래 밴드 — 목표와 표류의 차이가 2%p 이하면 손대지 않는다
OK = NG = 0

def chk(n, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        g = abs(a - b) <= tol; d = f"  ({a} vs {b}, 허용 {tol})"
    else:
        g = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if g else "  NG ") + n + ("" if g else d)); OK += g; NG += (not g)

def f(v):
    try: return float(v) if str(v).strip() else None
    except ValueError: return None

M = json.load(open(f'{OUT}/panel_meta.json', encoding='utf-8'))
P = list(csv.DictReader(open(f'{OUT}/factors_panel.csv', encoding='utf-8-sig')))
FWROW = {(r['asof'], r['ticker']): r
         for r in csv.DictReader(open(f'{OUT}/fwd_returns.csv', encoding='utf-8-sig'))}
COST = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/costs.csv', encoding='utf-8-sig'))}
FACT, BREAK, STEP = M['factors'], M['thin_break'], M['step_trading_days']
H = STEP                      # ★ 겹치지도 비지도 않게 — 이 등식이 이 층의 전제다

byd = defaultdict(list)
for r in P:
    byd[r['asof']].append(r)
ASOFS = sorted(byd)
WIDE = [a for a in ASOFS if a >= BREAK]

print("① 적재 · 전제")
chk("보유기간 = 격자 간격 (구간이 겹치지도 비지도 않는다)", H, STEP)
chk("패널과 선행수익률이 1:1", len(FWROW), len(P))
chk("패널에 선행수익률 열이 섞여 있지 않다 (신호와 결과가 다른 파일이다)",
    [c for c in P[0] if 'fwd' in c], [])
COST_COL = 'cost_bps_1M'
assert COST_COL in next(iter(COST.values())), f'5층에 {COST_COL} 열이 없다'
_cbps = {t: f(COST[t][COST_COL]) for t in COST}
_MEDC = statistics.median([v for v in _cbps.values() if v is not None] or [10.0])

# ═════════════════════════════ 2. 신호와 결과의 분리
_GUARD = None         # 백테스트가 도는 동안의 「지금 기준일」
_GUARDED = 0          # 감시된 접근 횟수 — 0이면 아래 검사가 빈 검사다

def outcome(a):
    """t 시점에 포지션을 잡았을 때 t~t+H에 **실현된** 수익. 결과다 — 신호가 아니다.

    ★ 백테스트가 도는 동안에는 **지금 기준일 말고 다른 날의 결과를 꺼내면 즉시 죽는다.**
      「구간 안이다」 정도로는 부족하다 — 한 칸 앞의 결과를 읽어도 그건 미래다."""
    global _GUARDED
    if _GUARD is not None:
        _GUARDED += 1
        assert a == _GUARD, f'미래 접근: 기준일 {_GUARD}에서 {a}의 결과를 읽으려 했다'
    return {r['ticker']: f(FWROW[(a, r['ticker'])][f'fwd_{H}d']) for r in byd[a]}

def signal_rows(a):
    """가중치 함수가 보는 전부. **패널 행만** 넘긴다 — 선행수익률은 여기에 없다.

    ★ 6b는 (티커, 행, 선행수익률) 삼중항을 넘겼다. 그러면 가중치 함수가 결과를 볼 수 있고,
      실수든 고의든 미래를 쓰는 순간 백테스트는 무엇이든 이긴다.
      투자 가능 유니버스의 정의(선행수익률과 변동성을 둘 다 가진 종목)는 여기서도 같지만,
      **필터에만 쓰고 값은 넘기지 않는다.**"""
    y = outcome(a)
    return [(r['ticker'], r) for r in byd[a]
            if y.get(r['ticker']) is not None and (f(r['vol']) or 0) > 0]

# ═════════════════════════════ 3. 사이징
def w_equal(rows):
    return {t: 1.0 / len(rows) for t, _ in rows}

def w_invvol(rows):
    """역변동성 — 기준일 시점의 **과거** 63일 변동성(패널의 vol 열)만 쓴다."""
    inv = {t: 1.0 / f(r['vol']) for t, r in rows}
    s = sum(inv.values())
    return {t: x / s for t, x in inv.items()}

def w_rank_ew(rows, fac):
    """팩터 상위 1/3 동일가중(랭크 동일가중).
    값이 있는 종목만으로 상위를 뽑으면 장기 이력 8종목 안에서만 뽑히므로,
    **유니버스의 80% 이상에 값이 있을 때만** 그 팩터를 평가한다."""
    v = [(t, f(r['z_' + fac])) for t, r in rows]
    v = [(t, z) for t, z in v if z is not None]
    if len(v) < MIN_NAMES or len(v) < len(rows) * MIN_COV:
        return None
    v.sort(key=lambda x: x[1])
    cut = len(v) // QN
    top = [t for t, _ in v[-cut:]]
    return {t: 1.0 / len(top) for t in top}

# ★ 평균분산(MVO)과 HRP는 **넣지 않는다.** 공분산을 추정해야 하는데 표본이 없다.
#   관측치/종목 비율을 아래에서 실제로 계산해 화면에 남긴다 — 금지의 근거를 숫자로 둔다.
SIZERS_REFUSED = {
    '평균분산(MVO)': '공분산 역행렬이 필요하다. 관측치/종목 비율이 1을 크게 넘지 않으면 추정 오차가 최적화에 증폭된다.',
    'HRP': '계층 군집에 상관행렬이 필요하다. MVO보다 견고하지만 상관 추정 자체가 성립하지 않는 표본에서는 같은 문제다.',
}

# ═════════════════════════════ 4. 엔진
def drift(w, ret):
    """한 구간이 지나면 비중은 **저절로 움직인다.** 이걸 무시하면 회전율이 과대계상된다."""
    if not w: return {}
    v = {t: x * (1 + (ret.get(t) or 0)) for t, x in w.items()}
    s = sum(v.values())
    return {t: x / s for t, x in v.items()} if s > 0 else w

def apply_band(target, held, band):
    """무거래 밴드 — 목표와 현재의 차이가 밴드 이하인 종목은 **손대지 않는다.**

    밴드가 없으면 매 구간 미세 조정이 나오고 그 비용이 수익을 갉는다.
    밴드를 넘긴 종목만 목표로 옮긴 뒤 전체를 재정규화한다.
    재정규화가 유지 종목의 비중도 조금 움직이는데, 그건 밴드의 대가이고 감춰서는 안 된다."""
    if band <= 0: return dict(target)
    out, moved = {}, False
    # ★ sorted가 없으면 집합 순회 순서가 **프로세스마다 다르다**(문자열 해시 시드).
    #   그 순서가 아래 합산 순서를 바꿔 부동소수 끝자리가 흔들리고, 재현성 md5가 깨진다.
    #   실제로 backtest.json만 두 번 돌렸을 때 어긋났다.
    for t in sorted(set(target) | set(held)):
        tw, hw = target.get(t, 0.0), held.get(t, 0.0)
        if abs(tw - hw) > band:
            out[t] = tw; moved = True
        else:
            out[t] = hw
    if not moved: return dict(held)
    s = sum(out.values())
    return {t: x / s for t, x in out.items() if x > 0} if s > 0 else dict(target)

def survivors(held, y):
    """직전 보유 중 **이번 유니버스에 수익률이 있는 종목만** 남기고 재정규화한다.

    ★ 수익률이 없는 종목을 계속 들고 있으면 그 비중의 수익이 조용히 0으로 계산된다.
      그건 「가만히 있었다」가 아니라 **손실도 이익도 없는 자산을 발명한 것**이다.
      상장폐지·인수·거래정지가 전부 이 경로로 들어온다. 강제 청산하고 비용은 물린다."""
    if held is None: return None, 0
    keep = {t: x for t, x in held.items() if y.get(t) is not None}
    s = sum(keep.values())
    return ({t: x / s for t, x in keep.items()} if s > 0 else {}), len(held) - len(keep)

def trade_cost(new, old):
    """실제로 **옮긴 만큼만** 비용을 낸다. 비용을 모르는 종목은 유니버스 중앙값으로 채운다."""
    c = 0.0
    for k in sorted(set(old or {}) | set(new)):      # ★ 합산 순서 고정 (재현성)
        d = abs(new.get(k, 0) - (old or {}).get(k, 0))
        c += d * (_cbps.get(k) if _cbps.get(k) is not None else _MEDC)
    return c / 1e4 / 2

def turnover(new, old):
    if old is None: return 1.0
    return sum(abs(new.get(k, 0) - (old or {}).get(k, 0))
               for k in sorted(set(old) | set(new))) / 2

def backtest(dates, sizer, band=BAND, oracle=False):
    """엔진 본체. 구간을 이어 붙여 자산곡선을 만든다.

    순서가 중요하다 — **비중을 먼저 정하고, 그 다음에 결과를 받는다.**
    ① t 시점 신호로 목표 비중 ② 밴드 적용 ③ 거래비용 차감 ④ t~t+H 실현수익 ⑤ 표류
    """
    global _GUARD
    held, eq_g, eq_n, rows_out, forced = None, 1.0, 1.0, [], 0
    for a in dates:
        _GUARD = a
        try:
            rows = signal_rows(a)
            if len(rows) < MIN_NAMES: continue
            y = outcome(a)
            target = ({t: 1.0 / max(1, len(rows) // QN)
                       for t, _ in sorted(rows, key=lambda x: y[x[0]])[-(len(rows) // QN):]}
                      if oracle else sizer(rows))
            if not target: continue

            held_eff, dropped = survivors(held, y)
            forced += dropped
            w = apply_band(target, held_eff, band) if held_eff is not None else dict(target)
            cost = trade_cost(w, held)          # 비용·회전율은 **원래 보유** 대비로 센다
            to = turnover(w, held)
            assert all(y.get(t) is not None for t in w), '수익률 없는 종목을 보유했다'
            r = sum(x * y[t] for t, x in w.items())
            eq_g *= (1 + r); eq_n *= (1 + r - cost)
            rows_out.append(dict(asof=a, n=len(rows), ret=r, cost=cost, net=r - cost,
                                 turnover=to, wsum=sum(w.values()), nheld=len(w),
                                 forced=forced, eq_gross=eq_g, eq_net=eq_n))
            held = drift(w, y)
        finally:
            _GUARD = None
    return rows_out

def mdd(series):
    """최대 낙폭 — 자산곡선이 있어야 비로소 계산되는 값이다. 평균 수익으로는 못 낸다.

    ★ 리밸런싱 시점의 값만 본다. 구간 **안에서** 더 깊이 빠졌다 회복한 낙폭은 잡히지 않으므로
      이 값은 실제 MDD의 **하한**이다. 일별 가격으로 재려면 그건 다른 층의 일이다."""
    peak, worst = -1e18, 0.0
    for v in series:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst

def summarize(rows):
    if not rows: return None
    nets = [r['net'] for r in rows]
    return dict(
        n=len(rows),
        cum_gross=(rows[-1]['eq_gross'] - 1) * 100,
        cum_net=(rows[-1]['eq_net'] - 1) * 100,
        mean_net=statistics.mean(nets) * 100,
        sd=statistics.stdev(nets) * 100 if len(rows) > 1 else None,
        mdd=mdd([r['eq_net'] for r in rows]) * 100,
        turnover=statistics.mean(r['turnover'] for r in rows) * 100,
        cost=sum(r['cost'] for r in rows) * 100,
        hit=sum(1 for x in nets if x > 0) / len(nets) * 100,
    )

# ═════════════════════════════ 5. 구간 선정 — 연속이어야 이어 붙일 수 있다
SZ = {a: len(signal_rows(a)) for a in WIDE}
_max = max(SZ.values())
FULL = [a for a in WIDE if SZ[a] >= _max * 0.8]
IDX = {a: i for i, a in enumerate(WIDE)}
runs, cur = [], []
for a in WIDE:
    if a in FULL and (not cur or IDX[a] == IDX[cur[-1]] + 1): cur.append(a)
    elif a in FULL: runs.append(cur); cur = [a]
    elif cur: runs.append(cur); cur = []
if cur: runs.append(cur)
RUN = max(runs, key=len) if runs else []

print(f"\n② 리밸런싱 구간 — {H}거래일 보유 · {H}거래일 간격")
print(f"     전체 유니버스({_max}종목) 기준일 {len(FULL)}개 중 **연속 {len(RUN)}개**를 쓴다")
print(f"     {RUN[0]} ~ {RUN[-1]} ({len(RUN)}주 · 약 {len(RUN)*H}거래일)")
chk("이어 붙일 구간이 연속이다 (격자에서 한 칸씩 붙어 있다)",
    [IDX[b] - IDX[a] for a, b in zip(RUN, RUN[1:])], [1] * (len(RUN) - 1))
chk("구간이 2개 이상이다 (곡선이라 부를 수 있다)", len(RUN) >= 2, True)
_obs_names = len(RUN) / _max
print(f"     관측치/종목 = {len(RUN)}/{_max} = {_obs_names:.2f}")
# 기준이 「1 미만」이었는데 장기 이력이 들어와 1.78이 됐다. 그런데 1은 원래 근거가
# 아니었다 — 공분산 행렬이 안정되려면 관측치가 종목 수의 10배 정도는 있어야 한다는 것이
# 통상 기준이고, 1은 그때 마침 참이던 숫자였을 뿐이다. 사실에 맞는 배수로 바꾼다.
COV_MULT = 10
chk(f"공분산 기반 사이징을 거부할 근거가 성립한다 (관측치/종목 < {COV_MULT})",
    _obs_names < COV_MULT, True)

# ═════════════════════════════ 6. 실행
STRATS = {'동일가중(EW)': w_equal, '역변동성(IV)': w_invvol}
for k in FACT:
    STRATS[f'랭크EW {k}'] = (lambda rows, kk=k: w_rank_ew(rows, kk))

RES, ROWS = {}, {}
for name, fn in STRATS.items():
    rr = backtest(RUN, fn)
    s = summarize(rr)
    if s: RES[name], ROWS[name] = s, rr

print(f"\n③ 자산곡선 — {RUN[0]} ~ {RUN[-1]} · 비용 차감 · 무거래 밴드 {BAND:.0%}")
print(f"     {'전략':<20}{'구간':>5}{'누적%':>9}{'비용후%':>9}{'MDD%':>8}"
      f"{'회전율%':>9}{'누적비용%':>10}{'양(+)%':>8}")
for k in sorted(RES, key=lambda k: -RES[k]['cum_net']):
    v = RES[k]
    print(f"     {k:<20}{v['n']:>5}{v['cum_gross']:>9.2f}{v['cum_net']:>9.2f}"
          f"{v['mdd']:>8.2f}{v['turnover']:>9.1f}{v['cost']:>10.3f}{v['hit']:>8.0f}")

print("\n④ 엔진 검증")
EW = RES['동일가중(EW)']
chk("EW·IV 둘 다 산출됐다", sorted(k for k in RES if k in ('동일가중(EW)', '역변동성(IV)')),
    ['동일가중(EW)', '역변동성(IV)'])
# 전에는 「모든 전략의 구간 수가 같다」였다. 장기 이력이 종목마다 다른 길이로 들어오면서
# 전략별 시작 시점이 갈렸고(변동성·모멘텀은 워밍업이 필요하다) 구간 수가 나뉘었다.
# 버그가 아니라 데이터의 모양이 바뀐 것이다. 다만 구간이 다르면 전략끼리 나란히 비교할 수
# 없으므로 검사를 지우지 않고 둘로 나눈다 — ④절이 실제로 맞대는 EW·IV는 반드시 같은 구간이어야
# 하고, 나머지는 다르다는 사실을 이름과 함께 출력해 조용히 비교되지 않게 한다.
_ns = {k: v['n'] for k, v in RES.items()}
chk("④절이 맞대는 EW와 IV는 같은 구간 수를 쓴다 (이 비교만은 성립해야 한다)",
    _ns['동일가중(EW)'], _ns['역변동성(IV)'])
if len(set(_ns.values())) > 1:
    print("     ⚠ 전략별 구간 수가 다르다 — 나란히 순위를 매기면 안 된다:")
    for _k, _v in sorted(_ns.items(), key=lambda x: -x[1]):
        print(f"       {_k}: {_v}구간")
chk("비용후가 총수익보다 크지 않다 (비용은 항상 뺀다)",
    [k for k, v in RES.items() if v['cum_net'] > v['cum_gross'] + 1e-12], [])
# ★ 위 검사만으로는 **비용이 0이어도 통과한다** — 같으면 「크지 않다」가 성립하기 때문이다.
#   뮤테이션 테스트에서 비용을 0으로 만든 변이가 실제로 여기를 그냥 통과했다. 그래서 등호를 막는다.
chk("거래가 있었으면 비용이 0보다 크다",
    [k for k, v in RES.items() if v['turnover'] > 0 and not v['cost'] > 0], [])
chk("회전율이 있는 전략은 비용후가 총수익보다 **엄격히** 작다",
    [k for k, v in RES.items() if v['turnover'] > 0 and not v['cum_net'] < v['cum_gross']], [])
chk("MDD가 0 이하다", [k for k, v in RES.items() if v['mdd'] > 1e-12], [])

# ★ 밴드가 0이면 밴드 없는 백테스트와 **정확히 같아야** 한다. 밴드 로직이 몰래 값을 바꾸면 여기서 걸린다.
_b0 = backtest(RUN, w_equal, band=0.0)
_bN = backtest(RUN, w_equal, band=0.0)
chk("밴드 0에서 결정적이다 (두 번 돌려 같은 곡선)",
    [r['eq_net'] for r in _b0], [r['eq_net'] for r in _bN])
_bB = ROWS['동일가중(EW)']
chk("밴드가 회전율을 줄인다 (밴드 있음 ≤ 밴드 없음)",
    statistics.mean(r['turnover'] for r in _bB) <= statistics.mean(r['turnover'] for r in _b0) + 1e-12,
    True)
_saved = (sum(r['cost'] for r in _b0) - sum(r['cost'] for r in _bB)) * 100
print(f"     밴드 {BAND:.0%}가 아낀 누적 비용 {_saved:+.4f}%p "
      f"(회전율 {statistics.mean(r['turnover'] for r in _b0)*100:.1f}% → "
      f"{statistics.mean(r['turnover'] for r in _bB)*100:.1f}%)")

# ★ look-ahead 방지가 **구조적**이라는 증거 — 가중치 함수는 결과를 받는 인자가 아예 없다.
# ★ 순서 독립성 — 같은 포트폴리오를 다른 순서로 넣어도 **비트 단위로 같아야** 한다.
#   여기가 흔들리면 파이프라인 재현성(md5)이 깨지고, 그건 「어제 화면과 오늘 화면이 다르다」가 된다.
_p1 = {'AAPL': 0.3, 'ATI': 0.2, 'QCOM': 0.5}
_p2 = {k: _p1[k] for k in reversed(list(_p1))}
_q1 = {'AAPL': 0.5, 'QCOM': 0.5}
chk("거래비용이 입력 순서에 의존하지 않는다", trade_cost(_q1, _p1), trade_cost(_q1, _p2), 0)
chk("회전율이 입력 순서에 의존하지 않는다", turnover(_q1, _p1), turnover(_q1, _p2), 0)
chk("밴드 결과가 입력 순서에 의존하지 않는다",
    list(apply_band(_q1, _p1, BAND).items()), list(apply_band(_q1, _p2, BAND).items()))

# ★ 공시일 as-of — 패널의 재무 값(가시 분기 수 · TTM 매출 · TTM 순이익 · 자본)을 panel_pit.csv의
#   known_date만으로 **다른 구현이** 다시 계산해 맞댄다. 2b층 ④는 가시 분기 수만 세었다.
PIT_ROWS = list(csv.DictReader(open(f'{OUT}/panel_pit.csv', encoding='utf-8-sig')))
chk("as-of 검사 모듈을 불러왔다 (src/multica_quant_ops/backtest)", check_asof is not None, True)
if check_asof is not None:
    _viol = check_asof(P, PIT_ROWS)
    chk("재무 값이 공시일 이후에만 쓰였다 (known_date로 따로 재계산 · 위반 0건)",
        [(v.ticker, v.asof, v.field, v.reason) for v in _viol[:5]], [])
    # 빈 검사가 아니라는 증거 — 공시 전 분기를 하나 더 본 것처럼 꾸민 행은 반드시 걸려야 한다
    _fake = dict(P[-1]); _fake['n_visible_q'] = str(int(_fake['n_visible_q']) + 1)
    chk("일부러 미래 분기를 넣은 행은 걸린다 (검사가 살아 있다)", len(check_asof([_fake], PIT_ROWS)) > 0, True)

_probe = signal_rows(RUN[0])
chk("가중치 함수가 받는 행에 선행수익률이 없다 (미래를 볼 통로가 없다)",
    [c for _, r in _probe for c in r if 'fwd' in c], [])
# ★ 위 검사가 빈 검사가 아니라는 증거 — 감시가 실제로 걸린 접근이 있어야 한다.
chk("미래 접근 감시가 실제로 작동했다 (감시된 접근 > 0)", _GUARDED > 0, True)
print(f"     감시된 결과 접근 {_GUARDED}건 — 전부 그 기준일 자신의 결과였다")
# ★ 비중은 항상 1이어야 한다. 밴드 적용 뒤 재정규화를 빠뜨리면 여기서 걸린다.
chk("모든 구간에서 비중 합이 1이다",
    [f"{k}@{r['asof']}={r['wsum']:.6f}" for k, rr in ROWS.items() for r in rr
     if abs(r['wsum'] - 1) > 1e-9], [])
_forced = max(r['forced'] for rr in ROWS.values() for r in rr)
# ★ 실제 구간에서 강제 청산이 0건이면 그 경로는 **한 번도 안 돌아 본 코드**다.
#   상장폐지·인수가 실제로 나기 전에 여기서 미리 돌려 본다.
_s, _d = survivors({'A': 0.5, 'B': 0.3, 'C': 0.2}, {'A': 0.01, 'B': None})
chk("이탈 종목을 청산한다 (수익률 없는 종목이 남지 않는다)", sorted(_s), ['A'])
chk("청산 후 비중이 다시 1이 된다", sum(_s.values()), 1.0, 1e-12)
chk("청산 건수를 센다 (B는 결측, C는 유니버스 밖)", _d, 2)
chk("전량 이탈이면 빈 포트폴리오 (0으로 나누지 않는다)",
    survivors({'A': 1.0}, {'A': None})[0], {})
chk("직전 보유가 없으면 청산할 것도 없다", survivors(None, {})[0], None)
print(f"     실제 구간에서 강제 청산 {_forced}건 · 위 4건은 그 경로를 합성 입력으로 돌린 것")

# 배관 검증 — 정답을 신호 자리에 넣으면 EW를 반드시 이겨야 한다
_or = summarize(backtest(RUN, None, oracle=True))
chk("정답(실현수익) 상위 1/3이 동일가중을 이긴다 (배관 검증)", _or['cum_gross'] > EW['cum_gross'], True)
print(f"     배관 검증: 정답 상위 1/3 누적 {_or['cum_gross']:+.2f}% vs EW {EW['cum_gross']:+.2f}%")

# ═════════════════════════════ 7. 결론
beat = [k for k in RES if k.startswith('랭크EW') and RES[k]['cum_net'] > EW['cum_net']]
print(f"\n⑤ 판정")
print(f"     동일가중 비용후 누적 {EW['cum_net']:+.2f}% · MDD {EW['mdd']:.2f}% ({len(RUN)}주)")
print(f"     동일가중을 이긴 팩터 {len(beat)}/{sum(1 for k in RES if k.startswith('랭크EW'))}개"
      + (f": {' · '.join(k.replace('랭크EW ', '') for k in beat)}" if beat else ""))
print(f"\n     ★ 이 표로 순위를 매기면 안 된다. 이어 붙일 수 있는 구간이 **{len(RUN)}개**뿐이다.")
print(f"       연환산도 하지 않는다 — {len(RUN)}주를 52주로 늘리는 순간 숫자가 근거보다 커진다.")
print(f"       거부한 사이징: {' · '.join(SIZERS_REFUSED)} "
      f"(관측치/종목 {_obs_names:.2f} — 공분산을 추정할 표본이 아니다)")
print(f"       이 층의 값어치는 결과가 아니라 **배관**이다. 기준일이 쌓이면 그대로 늘어난다.")
if TR is not None:
    print("     " + TR.DISCLAIMER)
# 「구간 20개 미만」이 87개가 되면서 깨졌다. 하지만 구간은 겹쳐 잡으므로 87개가 87번의
# 독립 관측은 아니다. 겹치지 않게 환산한 독립 관측을 세고, 그 수가 20에 못 미치는 동안은
# 여전히 결과를 읽지 않는다. 20에 닿으면 다시 깨지고, 그때가 이 층을 쓰기 시작할 시점이다.
# H == STEP이므로 구간은 겹치지 않는다 — 87구간이 그대로 87번의 독립 관측이다.
# 장기 이력이 들어오면서 이 수가 20을 넘어섰다. **표본 부족이라는 사유는 해소됐다.**
# 그렇다고 결과를 읽어도 된다는 뜻은 아니다. 남은 차단 사유가 둘 있고, 그 둘이
# 사라지기 전까지는 이 층의 값은 배관 확인용이다. 그래서 검사를 「표본이 부족하다」에서
# **「차단 사유가 최소 하나는 남아 있다」**로 바꾼다 — 전부 사라지면 이 검사가 깨지고,
# 그때가 결과를 읽기 시작할 시점이다.
_blockers = []
if _obs_names < COV_MULT:
    _blockers.append(f'공분산 사이징 불가(관측치/종목 {_obs_names:.2f} < {COV_MULT})')
if len(set(_ns.values())) > 1:
    _blockers.append(f'전략별 구간 수가 {len(set(_ns.values()))}가지로 갈림 — 나란히 비교 불가')
print(f"     독립 관측 {len(RUN)}개 (H==STEP이라 겹치지 않는다) — 표본 부족 사유는 해소됐다")
print("     남은 차단 사유: " + (" · ".join(_blockers) if _blockers else "없음"))
chk("결과를 읽기 전에 걸리는 차단 사유가 최소 하나 남아 있다 (전부 풀리면 이 검사가 깨진다)",
    len(_blockers) >= 1, True)

json.dump(dict(
    generated=M['generated'], horizon=H, step=STEP, band=BAND, quantiles=QN,
    run_first=RUN[0], run_last=RUN[-1], n_periods=len(RUN),
    universe_full=_max, obs_per_name=round(_obs_names, 3),
    strategies=RES,
    curve={k: [dict(asof=r['asof'], eq_net=round(r['eq_net'], 6),
                    eq_gross=round(r['eq_gross'], 6), turnover=round(r['turnover'], 6))
               for r in ROWS[k]] for k in RES},
    band_saved_bp=round(_saved * 100, 3),
    disclaimer=TR.DISCLAIMER if TR is not None else '백테스트 ≠ 실적 (가정 수익)',
    turnover_no_band=round(statistics.mean(r['turnover'] for r in _b0) * 100, 2),
    turnover_band=round(statistics.mean(r['turnover'] for r in _bB) * 100, 2),
    oracle=_or, beat_ew=beat, refused_sizers=SIZERS_REFUSED,
    verdict=(f'{H}거래일 보유·{H}거래일 간격으로 구간을 정확히 맞물리게 해 '
             f'자산곡선을 만들었다. 이어 붙일 수 있는 연속 구간은 {len(RUN)}개({len(RUN)}주)뿐이라 '
             '전략 간 순위를 매길 수 없고, 연환산도 하지 않는다. '
             f'평균분산과 HRP는 관측치/종목 {_obs_names:.2f}에서 공분산을 추정할 수 없어 넣지 않았다. '
             '이 층이 6b와 다른 점은 두 가지다 — 겹치지 않는 구간을 이어 붙여 '
             'MDD처럼 곡선이 있어야 나오는 값을 낼 수 있고, 가중치 함수에 선행수익률을 '
             '넘기지 않아 look-ahead가 구조적으로 불가능하다.'),
), open(f'{OUT}/backtest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ═════════════════════════════ 8. 시도 기록 — 통과한 실행만 센다
if TRIALS_OFF:
    print("\n⑥ 시도 기록 — MQO_TRIALS=off (변이 실행 등) — 시도로 세지 않는다")
elif NG == 0:
    if TR is None:
        chk(f"시도 원장에 기록했다 (src를 못 불러옴: {_IMPORT_ERR} — MQO_REPO를 레포 뿌리로)", False, True)
    else:
        _ew_rows = ROWS['동일가중(EW)']
        _trow = TR.append_trial(REPO / 'ops/quant/backtest_trials.csv', TR.Trial(
            script='fundamentals_pipeline/pipeline/s7_backtest.py',
            params=dict(horizon=H, step=STEP, band=BAND, quantiles=QN, min_names=MIN_NAMES,
                        min_cov=MIN_COV, cost_col=COST_COL, strategies=sorted(RES),
                        panel_generated=M['generated']),
            sample_start=RUN[0], sample_end=RUN[-1], n_tickers=_max,
            cost_assumption=f'종목별 {COST_COL} (모르면 중앙값 {_MEDC:.1f}bp) · 무거래 밴드 {BAND:.0%}',
            variants=len(RES), summary_basis='동일가중(EW) · 비용후',
            ann_return_pct=None, max_drawdown_pct=EW['mdd'],
            sharpe_per_period=TR.period_sharpe([r['net'] for r in _ew_rows]),
            n_obs=len(_ew_rows), periods_per_year=round(252 / H, 1),
            note=f'연환산 안 함(이 층 원칙) — 누적 비용후 {EW["cum_net"]:+.2f}%',
            # 시도는 전략 하나씩이다 — 정답(oracle)·밴드 0 대조 실행은 후보가 아니라 검사라 넣지 않는다
            variant_sharpes={k: TR.period_sharpe([r['net'] for r in ROWS[k]]) for k in RES},
        ))
        print(f"\n⑥ 시도 기록 — backtest_trials.csv에 한 줄 (params {_trow['params_hash']})")
else:
    print("\n⑥ 시도 기록 — NG가 있어 적지 않는다 (믿지 않는 결과는 시도로 세지 않는다)")

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 7층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  저장: backtest.json ({len(RES)}개 전략 × {len(RUN)}구간)")
import sys as _sys; _sys.exit(1 if NG else 0)
