# -*- coding: utf-8 -*-
"""6b층 — **고정 벤치마크**. 동일가중(EW)·역변동성(IV)과 팩터 포트폴리오를 나란히 놓는다.

읽는 것: out/factors_panel.csv · out/fwd_returns.csv · out/panel_meta.json · out/costs.csv

━━ 왜 이 층이 필요한가 ━━
6층이 낸 결론은 「검정 가능한 12개 조합 전부 유의하지 않다」였다. 그런데 그 문장만으로는
**두 가지 서로 다른 상황을 구분할 수 없다.**
  ① 팩터에 정보가 없다
  ② 팩터에 정보가 있지만 **아무것도 안 하는 것(동일가중)보다 낫지 않다**
①과 ②는 다른 진술이고 대응도 다르다. 구분하려면 **비교 대상이 고정돼 있어야** 한다.
동일가중과 역변동성은 신호를 하나도 쓰지 않는 포트폴리오라서 그 기준선 역할을 한다.

━━ 이 층이 답하지 않는 것 ━━
「어느 포트폴리오가 더 낫다」를 답하지 않는다. 넓은 구간 기준일이 21개뿐이라
그 판정을 할 표본이 없다(6층이 이미 검정력으로 보였다).
이 층이 하는 일은 **기준선을 만들어 두는 것**이다 — 표본이 쌓이면 그때 비교가 성립한다.

━━ 규칙 ━━
  · 가중치는 **기준일에 알 수 있는 것만** 쓴다. IV의 변동성은 패널의 vol(과거 63일)이다.
  · 비용은 5층 추정치를 **회전율에 곱해** 뺀다. 팩터 포트폴리오는 회전율이 높으므로
    비용을 빼지 않고 비교하면 팩터가 유리해진다.
  · 구간을 섞지 않는다. 얇은 구간(종목 8개)은 EW가 8종목 평균이라 의미가 다르다.
"""
import csv, json, math, statistics
from collections import defaultdict

OUT = '/home/claude/pipeline/out'
QN = 3                     # 분위수 — 29종목에 5분위는 조각이 너무 작다
MIN_NAMES = 8              # 이보다 얇은 횡단면에서는 어떤 포트폴리오도 만들지 않는다
OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    if isinstance(a,(int,float)) and isinstance(b,(int,float)) and not isinstance(a,bool):
        g = abs(a-b) <= tol; d = f"  ({a} vs {b}, 허용 {tol})"
    else:
        g = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if g else "  NG ")+n+("" if g else d)); OK += g; NG += (not g)

def f(v):
    try: return float(v) if str(v).strip() else None
    except ValueError: return None

M = json.load(open(f'{OUT}/panel_meta.json', encoding='utf-8'))
P = list(csv.DictReader(open(f'{OUT}/factors_panel.csv', encoding='utf-8-sig')))
FW = {(r['asof'], r['ticker']): r
      for r in csv.DictReader(open(f'{OUT}/fwd_returns.csv', encoding='utf-8-sig'))}
COST = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/costs.csv', encoding='utf-8-sig'))}
FACT, BREAK, STEP = M['factors'], M['thin_break'], M['step_trading_days']
H = 21                     # 보유기간 — 6층 분위수와 같은 기간을 쓴다

byd = defaultdict(list)
for r in P:
    byd[r['asof']].append(r)
ASOFS = sorted(byd)
WIDE = [a for a in ASOFS if a >= BREAK]

print("① 적재")
chk("패널과 선행수익률이 1:1", len(FW), len(P))
chk("넓은 구간 기준일이 메타와 일치", len(WIDE), M['n_asof_wide'])
# 5층의 편도 비용(bp) — $1M 주문 기준. 컬럼명이 바뀌면 여기서 바로 드러나야 한다.
COST_COL = 'cost_bps_1M'
assert COST_COL in next(iter(COST.values())), f'5층에 {COST_COL} 열이 없다'
_cbps = {t: f(COST[t][COST_COL]) for t in COST}
_have_cost = sum(1 for v in _cbps.values() if v is not None)
print(f"     비용 추정 보유 {_have_cost}/{len(COST)}종목 ({COST_COL}, 편도 bp)")

# ═════════════════════════════ 2. 포트폴리오 구성기
def universe_at(a):
    """그 기준일의 **투자 가능 유니버스**.

    ★ 처음엔 「선행수익률이 있는 종목」으로 잡았는데, 그러면 역변동성(IV)만 변동성이 필요해
      EW와 **다른 종목 집합**을 담게 된다. 다른 집합끼리의 수익률 비교는 비교가 아니다.
      그래서 **모든 전략이 쓰는 것을 다 가진 종목**으로 유니버스를 정의한다 —
      선행수익률과 변동성 둘 다. 없는 걸 0으로 채우지 않는다.
      대가는 유니버스가 작아지는 것이고, 그 크기를 매 기준일 기록한다."""
    out = []
    for r in byd[a]:
        y = f(FW[(a, r['ticker'])][f'fwd_{H}d'])
        v = f(r['vol'])
        if y is not None and v and v > 0:
            out.append((r['ticker'], r, y))
    return out

def w_equal(rows):
    n = len(rows)
    return {t: 1.0 / n for t, _, _ in rows}

def w_invvol(rows):
    """역변동성 — 기준일 시점의 **과거** 63일 변동성만 쓴다(패널의 vol 열).
    유니버스 정의가 vol 보유를 이미 요구하므로 여기서 결측을 다시 걱정하지 않는다."""
    inv = {t: 1.0 / f(r['vol']) for t, r, _ in rows}
    s = sum(inv.values())
    return {t: x / s for t, x in inv.items()}

MIN_COV = 0.8      # 팩터가 유니버스의 이 비율만큼 값을 가져야 그 기준일에 평가한다

def w_factor(rows, fac, long_only=True):
    """팩터 상위 1/3 동일가중.

    ★ 여기서 한 번 걸렸다. 처음엔 「값이 있는 종목」만으로 상위 1/3을 뽑았는데,
      그러면 mom_126d·mom_252d가 **장기 이력 8종목 안에서만** 뽑혀 2종목 포트폴리오가 됐고
      두 팩터의 결과가 소수점까지 똑같이 나왔다(같은 2종목이었으니까).
      29종목 EW와 2종목 팩터를 같은 표에 놓으면 비교가 아니다.
      그래서 **유니버스의 80% 이상에 값이 있을 때만** 그 팩터를 평가한다."""
    v = [(t, f(r['z_' + fac])) for t, r, _ in rows]
    v = [(t, z) for t, z in v if z is not None]
    if len(v) < MIN_NAMES or len(v) < len(rows) * MIN_COV:
        return None
    v.sort(key=lambda x: x[1])
    cut = len(v) // QN
    top = [t for t, _ in v[-cut:]]
    if long_only:
        return {t: 1.0 / len(top) for t in top}
    bot = [t for t, _ in v[:cut]]
    w = {t: 1.0 / len(top) for t in top}
    for t in bot: w[t] = w.get(t, 0) - 1.0 / len(bot)
    return w

def ret_of(w, rows):
    y = {t: r for t, _, r in rows}
    return sum(wt * y[t] for t, wt in w.items() if t in y)

def turnover(prev, cur):
    """직전 비중에서 현재 비중으로 옮기는 데 필요한 **편도 회전율**."""
    if prev is None: return 1.0                     # 최초 진입은 전량 매수
    ks = set(prev) | set(cur)
    return sum(abs(cur.get(k, 0) - prev.get(k, 0)) for k in ks) / 2

def cost_of(w, prev):
    """회전율 × 종목별 편도 비용(bp). 비용을 모르는 종목은 유니버스 중앙값으로 채운다."""
    med = statistics.median([v for v in _cbps.values() if v is not None] or [10.0])
    ks = set(prev or {}) | set(w)
    c = 0.0
    for k in ks:
        d = abs(w.get(k, 0) - (prev or {}).get(k, 0))
        c += d * (_cbps.get(k) if _cbps.get(k) is not None else med)
    return c / 1e4 / 2                              # bp → 비율, 편도

# ═════════════════════════════ 3. 실행
STRATS = {'동일가중(EW)': lambda rows: w_equal(rows),
          '역변동성(IV)': lambda rows: w_invvol(rows)}
for k in FACT:
    STRATS[f'롱온리 {k}'] = (lambda rows, kk=k: w_factor(rows, kk, True))

SZ = {a: len(universe_at(a)) for a in WIDE}
_max = max(SZ.values())
# ★ 구간을 나누는 이유는 6층과 같다. 8종목 유니버스의 동일가중과 29종목 유니버스의 동일가중은
#   **다른 것**이고, 둘의 수익률을 한 평균에 넣으면 그 평균은 아무 의미가 없다.
FULL = [a for a in WIDE if SZ[a] >= _max * 0.8]
PART = [a for a in WIDE if MIN_NAMES <= SZ[a] < _max * 0.8]
NONE = [a for a in WIDE if SZ[a] < MIN_NAMES]
print(f"\n② 투자 가능 유니버스 (선행수익률 ∩ 변동성) — 모든 전략이 **같은 집합**을 본다")
print(f"     전체 유니버스({_max}종목) 기준일 {len(FULL)}개 · 축소 유니버스(8종목) {len(PART)}개 · "
      f"산출 불가 {len(NONE)}개")
print(f"     ※ 산출 불가 {len(NONE)}개는 21거래일 선행수익률이 아직 안 온 최근 기준일이다.")
chk("유니버스 크기가 기준일마다 다르다 (고정 목록을 쓰지 않았다)", len(set(SZ.values())) > 1, True)
chk("세 구간의 합이 넓은 구간 전체", len(FULL) + len(PART) + len(NONE), len(WIDE))
chk("전체 유니버스 구간이 존재한다", len(FULL) >= 1, True)

_skipped = []
for k in FACT:
    n_ok = sum(1 for a in WIDE
               if len(universe_at(a)) >= MIN_NAMES and w_factor(universe_at(a), k) is not None)
    if n_ok < 5: _skipped.append(k)
print(f"     유니버스 커버리지 {MIN_COV:.0%} 미달로 평가 제외한 팩터 {len(_skipped)}개: "
      f"{' · '.join(_skipped) or '없음'}")
print(f"       (장기 이력 8종목에만 값이 있는 팩터가 여기 걸린다 — 2종목 포트폴리오를 "
      f"29종목 EW와 비교할 수는 없다)")

def run(dates, min_n=1):
    """한 구간을 돈다. **구간 간에 절대 섞지 않는다.**"""
    out = {}
    for name, fn in STRATS.items():
        prev, gross, net, tos = None, [], [], []
        for a in dates:
            rows = universe_at(a)
            if len(rows) < MIN_NAMES: continue
            w = fn(rows)
            if not w: continue
            gross.append(ret_of(w, rows)); net.append(gross[-1] - cost_of(w, prev))
            tos.append(turnover(prev, w)); prev = w
        if len(gross) < min_n: continue
        out[name] = dict(n=len(gross), gross=statistics.mean(gross) * 100,
                         net=statistics.mean(net) * 100,
                         sd=statistics.stdev(gross) * 100 if len(gross) > 1 else None,
                         turnover=statistics.mean(tos) * 100,
                         hit=sum(1 for x in net if x > 0) / len(net) * 100)
    return out

def show(title, r):
    print(f"\n{title}")
    if not r:
        print("     산출된 포트폴리오 없음"); return
    print(f"     {'포트폴리오':<18}{'n':>4}{'총수익%':>9}{'비용후%':>9}{'표준편차':>9}{'회전율%':>9}{'양(+)%':>8}")
    for k in sorted(r, key=lambda k: -r[k]['net']):
        v = r[k]
        print(f"     {k:<18}{v['n']:>4}{v['gross']:>9.2f}{v['net']:>9.2f}"
              f"{(v['sd'] or 0):>9.2f}{v['turnover']:>9.1f}{v['hit']:>8.0f}")

res = run(FULL)
res_part = run(PART)
show(f"③ 전체 유니버스({_max}종목) 구간 — 기준일 {len(FULL)}개 · 21거래일 보유", res)
show(f"③b 축소 유니버스(8종목) 구간 — 기준일 {len(PART)}개 · **참고용, 위와 섞지 않는다**", res_part)

chk("EW·IV 둘 다 산출됐다", sorted(k for k in res if '가중' in k or '변동성' in k),
    ['동일가중(EW)', '역변동성(IV)'])
chk("EW와 IV가 같은 기준일 수를 쓴다 (같은 유니버스라는 증거)",
    res['동일가중(EW)']['n'], res['역변동성(IV)']['n'])
chk("IV가 EW와 다른 비중을 낸다 (변동성이 실제로 반영됐다)",
    abs(res['역변동성(IV)']['gross'] - res['동일가중(EW)']['gross']) > 1e-9, True)
# ★ 두 구간을 섞지 않았다는 것을 검사로 박는다 — 섞으면 n이 합쳐진다.
chk("전체 구간과 축소 구간의 n이 합쳐지지 않았다",
    res['동일가중(EW)']['n'] + res_part.get('동일가중(EW)', {}).get('n', 0) <= len(WIDE), True)
chk("전체 구간 n이 그 구간 기준일 수를 넘지 않는다", res['동일가중(EW)']['n'] <= len(FULL), True)
# ★ 「EW 회전율이 가장 낮다」로 적었다가 틀렸다. EW도 **유니버스가 바뀌면** 비중이 움직인다.
#   실제로 EW 회전율이 모멘텀보다 높게 나왔고, 그건 버그가 아니라 유니버스 변화 때문이었다.
#   올바른 불변식은 「유니버스가 그대로인 기준일에는 EW 회전율이 0」이다.
_ew_to, _prev_u, _prev_w = [], None, None
for a in WIDE:
    rows = universe_at(a)
    if len(rows) < MIN_NAMES: continue
    u = frozenset(t for t, _, _ in rows); w = w_equal(rows)
    if _prev_u is not None:
        _ew_to.append((u == _prev_u, turnover(_prev_w, w)))
    _prev_u, _prev_w = u, w
_same = [to for same, to in _ew_to if same]
print(f"     유니버스가 그대로인 기준일 {len(_same)}개 · 그때 EW 회전율 최대 {max(_same or [0]):.4f}")
chk("유니버스가 안 바뀌면 EW 회전율이 0이다 (EW의 회전은 전부 유니버스 변화 때문)",
    max(_same or [0]), 0.0, 1e-12)
chk("유니버스가 바뀐 기준일이 실제로 있다 (위 검사가 빈 검사가 아니다)",
    sum(1 for same, _ in _ew_to if not same) > 0, True)
chk("비용후 수익이 총수익보다 크지 않다 (비용은 항상 뺀다)",
    [k for k, r in res.items() if r['net'] > r['gross'] + 1e-12], [])

# ═════════════════════════════ 4. 결론 — 이길 수 있는가
EW, IV = res['동일가중(EW)'], res['역변동성(IV)']
beat_ew = [k for k in res if k.startswith('롱온리') and res[k]['net'] > EW['net']]
n_ind = EW['n'] * STEP / H
print(f"\n④ 기준선 대비 — 전체 유니버스 구간")
print(f"     동일가중 비용후 {EW['net']:+.2f}% · 역변동성 {IV['net']:+.2f}% (21거래일 1회 보유 평균)")
print(f"     동일가중을 이긴 팩터 {len(beat_ew)}/{sum(1 for k in res if k.startswith('롱온리'))}개"
      + (f": {' · '.join(k.replace('롱온리 ', '') for k in beat_ew)}" if beat_ew else ""))
print(f"\n     ★ 이 표로 순위를 매기면 안 된다. 기준일이 **{EW['n']}개**(독립 관측 {n_ind:.1f}개)다.")
print(f"       {_max}종목 횡단면이 성립하는 기준일이 {len(FULL)}개뿐인 이유는 두 가지가 겹쳐서다 —")
print(f"       ① 21종목의 가격이 {BREAK}부터 시작해 변동성(63일)이 7월에야 찼고")
print(f"       ② 21거래일 선행수익률이 최근 {len(NONE)}개 기준일에는 아직 오지 않았다.")
print(f"       즉 **벤치마크를 만들어 두었을 뿐 아직 비교를 할 수는 없다.** 그게 이 층의 정직한 상태다.")
# ★ 2026-09-07 — 이 검사는 **깨지도록 설계돼 있었다.** 「표본이 쌓이면 깨진다」고 적어 뒀고,
#   장기 가격 이력이 들어오면서 실제로 깨졌다. 고칠 것은 데이터가 아니라 이 검사다.
#   다만 「이제 충분하다」로 뒤집지 않는다 — 팩터 유의성에 필요한 독립 관측은 통상 20개
#   이상이고, 지금은 그보다 적다. 그래서 **현재 수를 출력하고, 20개에 닿기 전까지는
#   여전히 순위를 매기면 안 된다는 사실**을 검사로 남긴다. 20을 넘으면 다시 깨질 것이고,
#   그때가 이 층을 실제로 쓰기 시작할 시점이다.
# ★ 2026-09-18 — 예고대로 닿았다. 독립 관측이 65.5개가 되면서 이 검사가 깨졌다.
#   **표본 부족이라는 차단 사유는 해소됐다.** 그렇다고 순위를 읽어도 된다는 뜻은 아니다.
#   7층이 같은 자리에서 이미 한 번 밟은 길이라, 그 선례를 그대로 따른다 —
#   「표본이 부족하다」가 아니라 **「차단 사유가 최소 하나는 남아 있다」**로 바꾼다.
#   전부 풀리면 이 검사가 다시 깨지고, 그때가 이 표로 순위를 매기기 시작할 시점이다.
#   숫자를 20에서 66으로 올려 적는 선택은 하지 않았다. 그건 「왜 아직 못 쓰는가」를
#   표본 크기 하나로 계속 설명하는 것이고, 지금 못 쓰는 이유는 더 이상 표본이 아니다.
IND_MIN = 20
_longs = {k: v for k, v in res.items() if k.startswith('롱온리')}
_ns = sorted({v['n'] for v in _longs.values()} | {EW['n']})
_blockers = []
if len(_ns) > 1:
    _blockers.append(f"전략별 기준일 수가 {_ns[0]}~{_ns[-1]}로 갈림 — 나란히 놓고 비교할 수 없다")
if _skipped:
    _blockers.append(f"커버리지 미달로 평가에서 빠진 팩터 {len(_skipped)}개 — 표가 팩터 전체를 대표하지 않는다")
if n_ind < IND_MIN:
    _blockers.append(f"독립 관측 {n_ind:.1f}개 < {IND_MIN}개")
print(f"     독립 관측 {n_ind:.1f}개 — 순위에 필요한 {IND_MIN}개는 넘어섰다 (표본 부족 사유 해소)")
print("     남은 차단 사유: " + (" · ".join(_blockers) if _blockers else "없음"))
chk("순위를 읽기 전에 걸리는 차단 사유가 최소 하나 남아 있다 (전부 풀리면 이 검사가 깨진다)",
    len(_blockers) >= 1, True)

# 배관 검증 — 정답을 팩터 자리에 넣으면 EW를 반드시 이겨야 한다
_oracle = []
prev = None
for a in FULL:
    rows = universe_at(a)
    if len(rows) < MIN_NAMES: continue
    v = sorted(((t, y) for t, _, y in rows), key=lambda x: x[1])
    cut = len(v) // QN
    w = {t: 1.0 / cut for t, _ in v[-cut:]}
    _oracle.append(ret_of(w, rows))
    prev = w
chk("정답(선행수익률)으로 상위 1/3을 고르면 동일가중을 이긴다 (배관 검증)",
    statistics.mean(_oracle) * 100 > EW['gross'], True)
print(f"     배관 검증: 정답 상위 1/3 = {statistics.mean(_oracle)*100:+.2f}% vs EW {EW['gross']:+.2f}%")

json.dump(dict(generated=M['generated'], horizon=H, quantiles=QN,
               n_asof=EW['n'], n_independent=round(n_ind, 1),
               universe_full=_max, n_full=len(FULL), n_partial=len(PART), n_nofwd=len(NONE),
               benchmarks={k: res[k] for k in ('동일가중(EW)', '역변동성(IV)')},
               factors={k: v for k, v in res.items() if k.startswith('롱온리')},
               partial_regime={k: v for k, v in res_part.items()},
               beat_ew=beat_ew,
               oracle_gross=round(statistics.mean(_oracle) * 100, 3),
               verdict=(f'{_max}종목 횡단면이 성립하는 기준일이 **{len(FULL)}개**뿐이라 '
                        '이 표로는 순위를 매길 수 없다. 21종목의 변동성이 7월에야 찼고, '
                        f'최근 {len(NONE)}개 기준일은 21거래일 선행수익률이 아직 오지 않았다. '
                        '기준선을 지금 고정해 두는 이유는 표본이 쌓였을 때 「팩터에 정보가 없다」와 '
                        '「정보는 있지만 동일가중보다 낫지 않다」를 구분하기 위해서다 — '
                        '그 둘은 다른 진술이고 대응도 다르다.'),
               ), open(f'{OUT}/bench.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 6b층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  저장: bench.json ({len(res)}개 포트폴리오)")
import sys as _sys; _sys.exit(1 if NG else 0)
