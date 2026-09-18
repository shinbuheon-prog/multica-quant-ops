# -*- coding: utf-8 -*-
"""6층 — 팩터 평가(IC·분위수). 「이 팩터가 작동하는가」에 **아직 답할 수 없다**를 수치로 만든다.

★ 2026-09-18 복원본 — 원본은 컨테이너 초기화로 유실됐다
  아래 규칙은 전부 살아남은 것에서 역산했다. 역산이 아니라 내가 고른 것은 그렇다고 적었다.

━━ 되찾은 근거 ━━
  · IC 정의 → `verify_pipeline.py` ④c가 한 조합을 손으로 다시 계산한다:
      기준일마다 (z_팩터, fwd_h일)의 **스피어만 상관**, 종목 8개 이상일 때만, 넓은 구간만.
  · NW 시차 → 통합 대시보드 「퀀트 기반」 7절: "처음에는 Newey-West 시차를 **12**로 넣었는데
    관측이 8개였습니다 … 지금은 시차를 **n/4**로 자르고, 독립 관측 **5개 미만**이면 아예
    검정하지 않습니다." 시차 12는 63거래일 ÷ 5거래일 격자 = 12.6 → ceil-1 = 12이다.
    5거래일은 "Newey-West 시차가 **0**이고, 표의 t(NW)는 단순 t와 **√(n/(n−1))배**만큼만
    다릅니다" — 시차 0에서 NW 분산이 1/n 정규화 분산이 되면 정확히 그 비율이 나온다.
    이 한 문장이 t 계산식을 통째로 고정한다.
  · 검정력(MDE) → 같은 절의 표가 식을 확정한다. (z(0.975)+z(0.80))·sd/√독립관측 로
    세 줄이 전부 맞는다: 0.266/√99→0.075 · 0.248/√22.6→0.146 · 0.250/√6.9→0.267.
  · 독립 관측 → n × 격자간격 ÷ 기간. 99×5/5=99.0 · 95×5/21=22.6 · 87×5/63=6.9. 전부 맞는다.
  · Bonferroni 분모 → `verify_pipeline.py`: "분모 = 넓은 구간 검정 수"(분모와 분자가 같은 집합).
  · 분위수 → 같은 절 「3분위 상위−하위 (21거래일)」 표: 팩터별 기준일 수·스프레드·양(+)비율.

━━ 역산이 아니라 내가 고른 것 (정직하게) ━━
  검정력 표의 「IC 표준편차」를 **그 기간 조합들의 중앙값**으로 잡았다. 살아남은 표는
  IR이 소수 둘째 자리까지만 실려 있어 중앙값인지 풀링인지 구분이 안 된다. 어느 쪽을
  골랐는지 `ic_meta.json['power_sd_rule']`에 적어 둔다 — 고른 것을 되찾은 것처럼 쓰지 않는다.

━━ 이 층이 하지 않는 것 ━━
  · 「효과가 없다」고 말하지 않는다. 검정력이 모자라면 「판정할 수 없다」다. 둘은 다르다.
  · 얇은 구간에서 나온 유의성은 판정에 쓰지 않는다. 그 구간의 횡단면은 나중에 고른 종목이다.
  · scipy가 없으면 스피어만을 직접 계산한다(동순위 평균순위까지 같게). 없다고 건너뛰지 않는다.
"""
import csv, json, math, statistics, sys
from collections import defaultdict

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'

MIN_NAMES = 8          # 이보다 얇은 횡단면에서는 그 기준일의 IC를 만들지 않는다
MIN_INDEP = 5          # 독립 관측이 이보다 적으면 아예 검정하지 않는다
Z_ALPHA = 1.959963985  # 양측 5%
Z_POWER = 0.841621234  # 검정력 80%
QN = 3                 # 분위수 — 얇은 횡단면에 5분위는 조각이 너무 작다
QUANT_H = 21           # 분위수 표를 내는 기간

OK = NG = 0
def chk(name, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        good = abs(a - b) <= tol; d = f"  (계산 {a} vs 기대 {b}, 허용 {tol})"
    else:
        good = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if good else "  NG ") + name + ("" if good else d))
    OK += good; NG += (not good)

def fl(v):
    try:
        return float(v) if str(v).strip() else None
    except ValueError:
        return None


# ═════════════════════════════ 통계 — 남의 라이브러리 없이, 같은 값으로
def _ranks(v):
    """동순위는 평균순위. scipy.stats.rankdata('average')와 같은 값을 낸다."""
    idx = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and v[idx[j + 1]] == v[idx[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[idx[k]] = avg
        i = j + 1
    return r

def pearson(x, y):
    n = len(x)
    if n < 2:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    if sx == 0 or sy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy)

def spearman(x, y):
    """순위 상관. 스피어만은 순위에 대한 피어슨이다 — 동순위 처리까지 같게 맞췄다."""
    return pearson(_ranks(x), _ranks(y))

def nw_var(x, lag):
    """Newey-West 장기분산. 시차 0이면 **1/n 정규화 분산**이 된다.

    ★ 그 성질이 이 층의 복원 열쇠였다 — 대시보드가 "시차가 0이면 t(NW)는 단순 t와
      √(n/(n−1))배만큼만 다르다"고 적어 뒀고, 그 비율은 1/n 정규화에서만 나온다."""
    n = len(x)
    m = sum(x) / n
    e = [v - m for v in x]
    s = sum(v * v for v in e) / n
    for l in range(1, lag + 1):
        g = sum(e[i] * e[i - l] for i in range(l, n)) / n
        s += 2.0 * (1.0 - l / (lag + 1.0)) * g
    return s

def phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))

def z_two_sided(alpha):
    """양측 alpha의 임계값. 역정규분포를 이분탐색으로 — 근사식을 외워 쓰지 않는다."""
    lo, hi = 0.0, 40.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if 2 * (1 - phi(mid)) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ═════════════════════════════ 1. 적재
PM = json.load(open(f'{OUT}/panel_meta.json', encoding='utf-8'))
FACT, BREAK, STEP = PM['factors'], PM['thin_break'], PM['step_trading_days']
HORIZONS = PM['horizons']
PAN = list(csv.DictReader(open(f'{OUT}/factors_panel.csv', encoding='utf-8-sig')))
FWD = {(r['asof'], r['ticker']): r
       for r in csv.DictReader(open(f'{OUT}/fwd_returns.csv', encoding='utf-8-sig'))}

byd = defaultdict(list)
for r in PAN:
    byd[r['asof']].append(r)
ASOFS = sorted(byd)
REGIME = {'wide': [a for a in ASOFS if a >= BREAK],
          'thin': [a for a in ASOFS if a < BREAK]}

print(f"① 적재 — 패널 {len(PAN)}행 · 기준일 {len(ASOFS)}개 · 팩터 {len(FACT)}종 "
      f"· 기간 {HORIZONS}")
print(f"     구간 경계 {BREAK} — 넓은 {len(REGIME['wide'])}개 · 얇은 {len(REGIME['thin'])}개")
chk("패널과 선행수익률이 1:1", len(FWD), len(PAN))
chk("팩터×기간 조합 수", len(FACT) * len(HORIZONS), 36)
chk("스피어만 자체 검사 — 완전 단조면 1", spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0, 1e-12)
chk("스피어만 자체 검사 — 완전 역단조면 -1", spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0, 1e-12)
chk("스피어만 자체 검사 — 손계산값", spearman([1, 2, 3, 4, 5], [2, 1, 4, 3, 5]), 0.8, 1e-12)
chk("동순위는 평균순위로 센다", _ranks([5, 5, 1]), [2.5, 2.5, 1.0])
chk("임계값 되찾기 — 양측 5%", z_two_sided(0.05), Z_ALPHA, 1e-6)


# ═════════════════════════════ 2. IC 시계열
def ic_series(regime, fac, h):
    """그 구간의 기준일마다 IC 하나. 종목 8개 미만인 기준일은 만들지 않는다."""
    out = []
    for a in REGIME[regime]:
        xy = []
        for r in byd[a]:
            x = fl(r[f'z_{fac}'])
            y = fl(FWD[(a, r['ticker'])][f'fwd_{h}d'])
            if x is not None and y is not None:
                xy.append((x, y))
        if len(xy) >= MIN_NAMES:
            c = spearman([p[0] for p in xy], [p[1] for p in xy])
            if c is not None:
                out.append(c)
    return out

print("\n② IC 시계열 · ③ 검정")
ROWS = []
for regime in ('wide', 'thin'):
    for fac in FACT:
        for h in HORIZONS:
            ics = ic_series(regime, fac, h)
            n = len(ics)
            if n == 0:
                continue
            n_ind = n * STEP / h
            mean = statistics.mean(ics)
            sd = statistics.stdev(ics) if n >= 2 else None
            ir = (mean / sd) if (sd and sd > 0) else None
            # ★ 시차는 「요청값」이 아니라 **적용된 값**을 저장한다. 관측 8개에 시차 12를
            #   추정하면 분산이 무너져 "보정했더니 더 유의해졌다"가 나온다 — 실제로 그랬다.
            want = math.ceil(h / STEP) - 1
            lag = min(want, n // 4)
            testable = (n_ind >= MIN_INDEP) and n >= 2 and sd and sd > 0
            t_nw = None
            if testable:
                v = nw_var(ics, lag)
                t_nw = (mean / math.sqrt(v / n)) if v > 0 else None
            ROWS.append(dict(regime=regime, factor=fac, horizon=h, n=n,
                             n_indep=round(n_ind, 1), ic_mean=mean, ic_sd=sd, ir=ir,
                             nw_lag=lag, nw_lag_wanted=want,
                             t_nw=t_nw, testable=1 if testable else 0))

WIDE = [r for r in ROWS if r['regime'] == 'wide']
TEST = [r for r in WIDE if r['testable']]
print(f"     조합 {len(WIDE)}개(넓은 구간) 중 검정 가능 {len(TEST)}개 "
      f"— 나머지는 겹침 때문에 독립 관측 {MIN_INDEP}개 미만")
chk("검정 못 하는 조합에는 t값이 없다 (숫자를 만들어 두지 않는다)",
    [r for r in ROWS if not r['testable'] and r['t_nw'] is not None], [])
chk("저장된 NW 시차가 관측 수의 1/4을 넘지 않는다",
    [f"{r['factor']}@{r['horizon']}" for r in ROWS
     if r['t_nw'] is not None and r['nw_lag'] > r['n'] // 4], [])
chk("5거래일은 시차 0이다 (격자와 창이 정확히 맞닿는다)",
    sorted({r['nw_lag_wanted'] for r in ROWS if r['horizon'] == 5}), [0])
chk("63거래일의 요청 시차는 12다 (대시보드에 남은 그 숫자)",
    sorted({r['nw_lag_wanted'] for r in ROWS if r['horizon'] == 63}), [12])
# 시차 0에서 NW t가 단순 t의 √(n/(n−1))배인지 — 복원 열쇠였던 성질을 매 실행 확인한다
_z = next((r for r in ROWS if r['horizon'] == 5 and r['nw_lag'] == 0 and r['t_nw'] is not None), None)
if _z:
    _ics = ic_series(_z['regime'], _z['factor'], 5)
    _simple = statistics.mean(_ics) / (statistics.stdev(_ics) / math.sqrt(len(_ics)))
    chk("시차 0의 t(NW) = 단순 t × √(n/(n−1))",
        _z['t_nw'], _simple * math.sqrt(len(_ics) / (len(_ics) - 1)), 1e-9)
else:
    chk("시차 0인 검정 가능 조합이 하나는 있다 (위 성질 검사가 빈 검사가 아니다)", False, True)


# ═════════════════════════════ 4. 다중검정 — 분모와 분자를 같은 집합으로
N_TESTS = len(TEST)
T_BONF = z_two_sided(0.05 / N_TESTS) if N_TESTS else None
for r in ROWS:
    if not r['testable']:
        r['verdict'] = '검정 불가 (독립 관측 부족)'
    elif r['regime'] != 'wide':
        r['verdict'] = '얇은 구간 — 판정에 쓰지 않음'
    elif abs(r['t_nw']) > T_BONF:
        r['verdict'] = '유의 (다중검정 통과)'
    elif abs(r['t_nw']) > Z_ALPHA:
        r['verdict'] = '명목 유의 · 다중검정 미통과'
    else:
        r['verdict'] = '유의 아님'
N_NOM = sum(1 for r in TEST if abs(r['t_nw']) > Z_ALPHA)
N_BONF = sum(1 for r in TEST if abs(r['t_nw']) > T_BONF)
print(f"\n④ 다중검정 — 분모 {N_TESTS}건 · 임계 |t| {T_BONF:.3f}")
print(f"     명목 유의(|t|>1.96) {N_NOM}건 · Bonferroni 통과 {N_BONF}건")
chk("Bonferroni 분모 = 넓은 구간 검정 수 (분모에만 넣고 분자에서 빼지 않았다)",
    N_TESTS, sum(1 for r in ROWS if r['regime'] == 'wide' and r['testable'] == 1))
chk("Bonferroni 통과는 명목 유의의 부분집합", N_BONF <= N_NOM, True)


# ═════════════════════════════ 5. 검정력 — 이 표본으로 볼 수 있는 최소 |IC|
POWER_SD_RULE = ('그 기간 넓은 구간 조합들의 IC 표준편차 **중앙값**. ★ 살아남은 표는 IR이 '
                 '소수 둘째 자리까지만 실려 있어 중앙값인지 풀링인지 구분이 안 된다 — '
                 '역산이 아니라 고른 것이라 그대로 적어 둔다.')
POWER = {}
print("\n⑤ 검정력 — 이 표본으로 탐지 가능한 최소 |IC|")
for h in HORIZONS:
    rs = [r for r in WIDE if r['horizon'] == h and r['ic_sd']]
    if not rs:
        POWER[str(h)] = dict(n=0, n_indep=0.0, ic_sd=None, mde=None)
        continue
    n = max(r['n'] for r in rs)
    n_ind = n * STEP / h
    sd = statistics.median(r['ic_sd'] for r in rs)
    mde = ((Z_ALPHA + Z_POWER) * sd / math.sqrt(n_ind)) if n_ind >= 1 else None
    POWER[str(h)] = dict(n=n, n_indep=round(n_ind, 1), ic_sd=round(sd, 4),
                         mde=(round(mde, 4) if mde is not None else None))
    print(f"     {h:>2}거래일 — 관측 {n} · 독립 {n_ind:.1f} · IC 표준편차 {sd:.3f} "
          f"· 탐지 최소 |IC| {('%.3f' % mde) if mde else '—'}")
chk("독립 관측 1개 미만 기간은 MDE를 비웠다 (1로 올려 잡지 않았다)",
    all(v['mde'] is None for v in POWER.values() if v['n_indep'] < 1), True)
_mdes = [v['mde'] for v in POWER.values() if v['mde'] is not None]
chk("MDE가 하나 이상 계산됐다", len(_mdes) > 0, True)
# ★ verify_pipeline은 "min(mde) > 0.05"를 검사한다 — 표본이 늘면 **깨지도록** 돼 있다.
#   여기서는 그 수를 숨기지 않고 화면에 적고, 0.05를 밑돌면 그 사실을 말한다.
if _mdes and min(_mdes) <= 0.05:
    print(f"     ★ 탐지 최소 |IC| {min(_mdes):.3f} — 실제 팩터 IC(통상 0.02~0.05) 범위에 들어왔다. "
          f"verify_pipeline의 「검정력 부족」 검사는 이제 깨진다(그렇게 설계된 검사다).")


# ═════════════════════════════ 6. 분위수 — 상위 1/3 − 하위 1/3
print(f"\n⑥ 분위수 ({QUANT_H}거래일 · {QN}분위)")
QUANT = {}
for fac in FACT:
    sp = []
    for a in REGIME['wide']:
        xy = []
        for r in byd[a]:
            x = fl(r[f'z_{fac}'])
            y = fl(FWD[(a, r['ticker'])][f'fwd_{QUANT_H}d'])
            if x is not None and y is not None:
                xy.append((x, y))
        if len(xy) < MIN_NAMES:
            continue
        xy.sort(key=lambda p: p[0])
        cut = len(xy) // QN
        if cut == 0:
            continue
        sp.append(statistics.mean(p[1] for p in xy[-cut:])
                  - statistics.mean(p[1] for p in xy[:cut]))
    if sp:
        QUANT[fac] = dict(n_asof=len(sp), spread=round(statistics.mean(sp) * 100, 3),
                          positive_ratio=round(sum(1 for v in sp if v > 0) / len(sp) * 100, 1))
for fac, v in sorted(QUANT.items(), key=lambda kv: -kv[1]['spread'])[:4]:
    print(f"     {fac:<12} 기준일 {v['n_asof']:>3} · 스프레드 {v['spread']:+.2f}% "
          f"· 양(+)비율 {v['positive_ratio']:.0f}%")
chk("분위수를 낸 팩터가 있다", len(QUANT) > 0, True)
chk("분위수 기준일 수가 IC 관측 수를 넘지 않는다",
    [f for f in QUANT if QUANT[f]['n_asof'] >
     max((r['n'] for r in WIDE if r['factor'] == f and r['horizon'] == QUANT_H), default=0)], [])


# ═════════════════════════════ 7. 저장
def s(v, nd=6):
    return '' if v is None else f'{v:.{nd}f}'

HDR = ['regime', 'factor', 'horizon', 'n', 'n_indep', 'ic_mean', 'ic_sd', 'ir',
       'nw_lag', 't_nw', 'testable', 'verdict']
with open(f'{OUT}/ic.csv', 'w', encoding='utf-8', newline='') as fo:
    w = csv.DictWriter(fo, fieldnames=HDR); w.writeheader()
    for r in sorted(ROWS, key=lambda r: (r['regime'], -abs(r['ic_mean']))):
        w.writerow(dict(regime=r['regime'], factor=r['factor'], horizon=r['horizon'],
                        n=r['n'], n_indep=r['n_indep'], ic_mean=s(r['ic_mean']),
                        ic_sd=s(r['ic_sd']), ir=s(r['ir']), nw_lag=r['nw_lag'],
                        t_nw=s(r['t_nw'], 4), testable=r['testable'], verdict=r['verdict']))

CONTAM = PM['contamination']
json.dump(dict(
    generated=PM['generated'], factors=FACT, horizons=HORIZONS,
    step_trading_days=STEP, thin_break=BREAK,
    min_names=MIN_NAMES, min_indep=MIN_INDEP, quantiles_horizon=QUANT_H,
    n_rows=len(ROWS), n_wide=len(WIDE), n_tests=N_TESTS,
    t_bonferroni=(round(T_BONF, 4) if T_BONF else None),
    n_sig_nominal=N_NOM, n_sig_bonferroni=N_BONF,
    power=POWER, power_sd_rule=POWER_SD_RULE,
    quantiles=QUANT,
    contamination=CONTAM,
), open(f'{OUT}/ic_meta.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

chk("오염(생존편향) 사실이 IC 메타에도 적혀 있다", '생존편향' in CONTAM, True)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 6층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {OUT}/ic.csv · ic_meta.json")
sys.exit(1 if NG else 0)
