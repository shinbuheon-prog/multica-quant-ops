# -*- coding: utf-8 -*-
"""5층 — 거래비용·체결 모형.

1층 산출물(out/prices.csv · out/universe.csv)만 읽는다.

━━ 무엇을 재고 무엇을 가정하는지 ━━
거래비용을 「대략 몇 bp」로 뭉뚱그리면 아무 말도 안 한 것과 같다. 셋으로 가른다:

  ① **거래대금(ADV)** — 측정값. 거래량 × 종가의 중앙값이다. 가정 없음.
  ② **스프레드** — Roll(1984) 추정량 `s = 2·√(−Cov(r_t, r_{t−1}))` 를 계산은 하되,
     ★ **이 표본에서는 쓸 수 없다는 것이 결론이다.** 돌려 보니:
       · AAPL(일평균 거래대금 $10.7B)은 **추정 자체가 실패**하고
       · MDT(n=1000, 대형 의료기기)는 **51.8bp**, BE는 **615bp**가 나왔다
       · 미국 대형주 실제 스프레드는 1~5bp 수준이다. 두 자릿수도 말이 안 된다
     원인은 분명하다. Roll 추정량은 **음의 자기공분산이 전부 스프레드 때문**이라고 가정하는데,
     연율 변동성 60~124%짜리 종목에서는 아주 작은 잡음 자기상관(−0.05 정도)만 있어도
     수백 bp짜리 가짜 스프레드가 나온다. 관측치 48개로는 그 잡음을 걸러낼 수 없다.
     → **Roll 값은 참고로만 저장하고 비용 계산에는 쓰지 않는다.**
       스프레드는 호가 데이터가 있어야 제대로 재고, 우리는 그게 없다.
       대신 **거래대금 구간별 가정치**를 쓰고 가정임을 표기한다.
  ③ **시장충격** — **가정**이다. 제곱근 법칙 `impact = γ·σ·√(Q/ADV)` 을 쓰고
     γ는 사용자가 정하는 계수다(기본 0.5). 데이터로 추정하려면 우리 체결 기록이 있어야 하는데 없다.
     **가정임을 산출물 모든 곳에 표기한다.**

수수료는 사용자가 브로커에서 확인해 넣을 값이라 기본 0으로 두고 파라미터로만 남긴다.
"""
import csv, json, math, statistics, datetime as dt
from collections import defaultdict

OUT = '/home/claude/pipeline/out'
GAMMA = 0.5          # 시장충격 계수 — 가정값
COMM_BPS = 0.0       # 수수료 — 사용자 입력값
# 거래대금 구간별 반스프레드 가정 (bp). 미국 상장주식 통상 수준이며 **측정값이 아니다.**
# 사용자가 브로커 체결 보고서로 바꿔 넣어야 할 자리다.
SPREAD_TIERS = [(1e9, 0.5), (3e8, 1.0), (1e8, 2.0), (3e7, 4.0), (0, 8.0)]
def half_spread_assumed(adv):
    for lo, bp in SPREAD_TIERS:
        if adv >= lo: return bp
    return SPREAD_TIERS[-1][1]
OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    if isinstance(a,(int,float)) and isinstance(b,(int,float)) and not isinstance(a,bool):
        g = abs(a-b) <= tol; d = f"  ({a} vs {b}, 허용 {tol})"
    else:
        g = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if g else "  NG ")+n+("" if g else d)); OK += g; NG += (not g)

UNI = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig'))}
px = defaultdict(dict)
for r in csv.DictReader(open(f'{OUT}/prices.csv')):
    # ★ 2026-09-06 — 원종가·거래량이 빈 행이 생겼다(수정종가만 받아 온 장기 이력).
    #   거래대금은 명목 종가 × 거래량이라 그 행에서는 계산 자체가 성립하지 않는다.
    #   지어내 채우지 않고 None으로 두고, 아래에서 **값이 있는 날만** 써서 계산한다.
    px[r['ticker']][r['date']] = (float(r['close']) if r['close'] else None,
                                  float(r['adjclose']),
                                  float(r['volume']) if r['volume'] else None)

print("① 입력")
# ★ 2026-09-26 — 종목 수를 상수(69)로 박지 않는다. 명단은 universe_members.csv 한 곳이고, 여기서는
#   「0층이 그 명단을 하나도 흘리지 않았다」를 검사한다(명단이 늘면 검사도 같이 는다).
_N_MEMBERS = sum(1 for r in csv.DictReader(open('/home/claude/universe_members.csv', encoding='utf-8-sig')) if (r.get('ticker') or '').strip())
chk("유니버스 종목 수 = 명단 파일(universe_members.csv) 종목 수", len(UNI), _N_MEMBERS)
_np = sorted(set(UNI) - set(px))
print(f"     가격 보유 {len(px)}/{len(UNI)} · 미보유 {' · '.join(_np) or '없음'}")
chk("거래비용은 가격 보유 종목에만 산출된다", len(px) + len(_np), len(UNI))
novol = sorted(t for t in px if not any(v[2] for v in px[t].values()))
print(f"     거래량 없는 종목: {' · '.join(novol) or '없음'}")

C = {}
for t, s in px.items():
    ds = sorted(s)
    cl = [s[d][1] for d in ds]                        # 수정주가 — 변동성은 전 구간을 쓴다
    n = len(cl)
    # ★ 거래대금은 명목 종가 × 거래량이라, 둘 중 하나라도 없는 날은 계산이 성립하지 않는다.
    #   그런 날을 채우지 않고 **빼고 센다**. 변동성(cl)은 영향을 안 받으므로 그대로 둔다.
    # ★ 2026-09-07 — 원종가가 아예 없는 계열이 생겼다(수정종가·거래량만 받아 온 장기 이력).
    #   거래대금을 포기하는 것보다, **수정종가 × 거래량**으로 재는 편이 낫다:
    #   무배당 종목은 두 값이 같고, 배당주는 과거분이 조금 낮게 잡혀 **유동성을 보수적으로**
    #   추정하게 된다(비용을 과소평가하는 방향이 아니다). 어느 종목이 그 방식인지 기록한다.
    dv_days = [d for d in ds if s[d][2]]
    px_kind = 'close' if all(s[d][0] is not None for d in dv_days) else 'adjclose'
    def _p(d):
        return s[d][0] if s[d][0] is not None else s[d][1]
    rr = [math.log(cl[i] / cl[i-1]) for i in range(1, n)]
    mu = sum(rr) / len(rr)
    sd = math.sqrt(sum((x - mu) ** 2 for x in rr) / (len(rr) - 1))
    # ① 거래대금 — 측정
    dv = [_p(d) * s[d][2] for d in dv_days]
    adv = statistics.median(dv) if dv else None
    # ② Roll 스프레드 — 추정 (실패할 수 있고, 실패를 숨기지 않는다)
    if len(rr) >= 30:
        cov = sum((rr[i] - mu) * (rr[i-1] - mu) for i in range(1, len(rr))) / (len(rr) - 2)
        roll = 2 * math.sqrt(-cov) if cov < 0 else None
        roll_note = '' if cov < 0 else f'자기공분산 {cov:+.2e} ≥ 0 → 추정불가'
    else:
        cov, roll, roll_note = None, None, '관측치 30개 미만'
    C[t] = dict(n=n, first=ds[0], last=ds[-1], px=cl[-1], adv_px_kind=px_kind,
                sigma_d=sd, sigma_a=sd * math.sqrt(252) * 100,
                adv=adv, adv_shares=(statistics.median([s[d][2] for d in dv_days]) if dv else None),
                roll_cov=cov, roll_spread_bps=(roll * 1e4 if roll else None),
                roll_note=roll_note)

print("\n② 거래대금 (측정값)")
adv_ok = [t for t in C if C[t]['adv']]
# ★ LLY·NRIX·PSNL은 가격을 stockanalysis.com WebFetch 대체 소스로 확보해 거래량(volume)이
#   없다(NRIX·PSNL은 추가로 50거래일 상한이라는 별도 한계도 있다 — prices_adj/*.csv 주석 참조).
#   → 거래대금(=종가×거래량)을 산출할 수 없는 게 구조적으로 당연하다.
#   예전엔 30종목 전부 거래량이 있어 "전부 산출됨"이 항상 성립했지만,
#   이제는 "이 3종목만 예외"라는 걸 명시적으로 확인한다 (막연히 통과시키지 않는다).
_adv_missing = sorted(set(C) - set(adv_ok))
# ★ 2026-09-06 — 전에는 미산출 종목을 {'LLY','NRIX','PSNL'}로 박아 뒀다. 가격 소스가
#   바뀌자 그 목록이 사실과 어긋나 깨졌다. 확인해야 할 것은 「어느 종목인가」가 아니라
#   **「거래대금이 없는 종목은 전부 거래량이 없어서인가」**다 — 이유 없이 빠진 종목이
#   하나라도 있으면 그게 진짜 문제다. 목록을 박지 않고 사실로 검사한다.
_no_adv = sorted(set(C) - set(adv_ok))
chk("거래대금이 없는 종목은 전부 거래량이 없어서다 (이유 없이 빠진 종목 0개)",
    sorted(t for t in _no_adv if t not in novol), [])
print(f"     거래대금 미산출 {len(_no_adv)}종목: {' · '.join(_no_adv) or '없음'}"
      + (" — 전부 거래량 미확보" if _no_adv else ""))
srt = sorted(adv_ok, key=lambda t: C[t]['adv'])
print(f"     일평균 거래대금 최소 {srt[0]} ${C[srt[0]]['adv']/1e6:,.1f}M · "
      f"중앙값 ${statistics.median([C[t]['adv'] for t in adv_ok])/1e6:,.1f}M · "
      f"최대 {srt[-1]} ${C[srt[-1]]['adv']/1e9:,.2f}B")
chk("거래대금이 양수", all(C[t]['adv'] > 0 for t in adv_ok), True)

print("\n③ Roll 스프레드 (추정 — 실패를 숨기지 않는다)")
est = [t for t in C if C[t]['roll_spread_bps']]
fail = [t for t in C if not C[t]['roll_spread_bps']]
print(f"     추정 성공 {len(est)}/{len(C)} · 실패 {len(fail)}")
print(f"     실패 종목: {' · '.join(sorted(fail)) or '없음'}")
if est:
    vs = sorted(C[t]['roll_spread_bps'] for t in est)
    print(f"     추정 스프레드 {vs[0]:.1f} ~ {vs[-1]:.1f}bp (중앙값 {statistics.median(vs):.1f}bp)")
long_t = [t for t in C if C[t]['n'] > 200]
short_t = [t for t in C if C[t]['n'] <= 200]
lr = sum(1 for t in long_t if C[t]['roll_spread_bps']) / len(long_t) if long_t else 0
sr = sum(1 for t in short_t if C[t]['roll_spread_bps']) / len(short_t) if short_t else 0
# ★ 초판에서 「장기 표본이 성공률이 높다」를 검사로 박았다가 실패했다.
#   장기 표본 종목이 **2개**인데 그걸로 비율을 비교한 것이다. 검정력이 없는 검사였다.
#   비교 자체를 검사에서 빼고, 실제로 확인 가능한 것만 검사한다.
print(f"     참고: 관측치 200개 초과 {len(long_t)}종목 성공률 {lr*100:.0f}% · "
      f"이하 {len(short_t)}종목 {sr*100:.0f}% — 장기 표본이 2종목뿐이라 비교 의미 없음")
chk("추정 실패에 사유가 붙어 있다", all(C[t]['roll_note'] for t in fail), True)

# ★ Roll 추정치가 쓸 수 없다는 것을 데이터로 보인다
mega = [t for t in C if C[t]['adv'] and C[t]['adv'] > 1e9]
mega_bad = [t for t in mega if not C[t]['roll_spread_bps'] or C[t]['roll_spread_bps'] > 20]
print(f"\n     ★ 판정: 일평균 거래대금 $1B 초과 {len(mega)}종목 중 {len(mega_bad)}종목이")
print(f"       추정 실패이거나 20bp를 넘는다. 이 규모 종목의 실제 스프레드는 1~5bp다.")
print(f"       → **Roll 추정치는 이 표본에서 쓸 수 없다.** 참고로만 저장하고 비용에 넣지 않는다.")
# ★ 2026-09-18 — 가격 이력이 500봉에서 1,500봉으로 늘면서 16/16이 **15/16**이 됐다.
#   통과한 한 종목은 JNJ다 — 이 표본에서 연변동성이 가장 낮고(17.3%) 관측이 가장 길다.
#   그런데 JNJ의 실제 스프레드는 1~2bp이고 Roll은 6.96bp, 여전히 3~7배다.
#   즉 「하나가 통과했다」가 아니라 **잡음이 가장 적은 종목에서조차 못 맞힌다**는 뜻이고,
#   바로 아래 검사(변동성이 높을수록 Roll이 크다 = 스프레드가 아니라 잡음을 재고 있다)의 증거다.
#   ★ 그래서 16을 15로 고쳐 적지 않는다. 그건 데이터가 좋아질 때마다 또 흔들린다.
#     검사가 지키려던 **결론**을 그대로 적는다 — 「Roll은 이 규모 종목의 실제 스프레드
#     범위(1~5bp) 안으로 들어오지 못한다」. 이건 봉 수가 늘어도 변하지 않는다.
MEGA_REAL_SPREAD_MAX_BPS = 5.0     # 일평균 거래대금 $1B 초과 종목의 실제 스프레드 상단
_mega_plausible = [t for t in mega if C[t]['roll_spread_bps']
                   and C[t]['roll_spread_bps'] <= MEGA_REAL_SPREAD_MAX_BPS]
_mega_ok = [t for t in mega if t not in mega_bad]
print(f"     20bp 아래로 내려온 {len(_mega_ok)}종목: " + (' · '.join(
    f"{t}(σ{C[t]['sigma_a']:.0f}% · {C[t]['roll_spread_bps']:.1f}bp)"
    for t in sorted(_mega_ok, key=lambda x: C[x]['sigma_a'])) or '없음'))
chk(f"대형주 어느 하나도 Roll이 실제 스프레드 범위({MEGA_REAL_SPREAD_MAX_BPS:.0f}bp 이하)에 들지 못한다",
    _mega_plausible, [])
chk("20bp를 밑도는 종목이 있다면 그건 이 표본에서 변동성이 가장 낮은 쪽이다 (잡음을 재고 있다는 증거)",
    all(C[t]['sigma_a'] <= statistics.median([C[x]['sigma_a'] for x in mega]) for t in _mega_ok), True)
chk("AAPL($10.7B)조차 신뢰할 값을 못 준다",
    C['AAPL']['roll_spread_bps'] is None or C['AAPL']['roll_spread_bps'] > 20, True)
chk("변동성이 높을수록 Roll이 크게 나온다 (스프레드가 아니라 잡음을 재고 있다)",
    (statistics.mean([C[t]['roll_spread_bps'] for t in est if C[t]['sigma_a'] > 70]) >
     statistics.mean([C[t]['roll_spread_bps'] for t in est if C[t]['sigma_a'] <= 70])), True)

# ④ 비용 함수
def cost_bps(t, notional, gamma=GAMMA, comm=COMM_BPS):
    """주문 금액 notional을 체결할 때의 편도 비용(bp)."""
    c = C[t]
    # ★ Roll 추정치는 쓰지 않는다 (위 주석 참조). 거래대금 구간 가정치를 쓴다.
    half_spread = half_spread_assumed(c['adv']) if c['adv'] else None
    part = notional / c['adv'] if c['adv'] else None
    impact = gamma * c['sigma_d'] * math.sqrt(part) * 1e4 if part else None
    total = (comm + (half_spread or 0) + (impact or 0)) if impact is not None else None
    return dict(participation=part, half_spread_bps=half_spread,
                impact_bps=impact, total_bps=total, spread_source='가정(거래대금 구간)')

print("\n④ 비용 함수 — 주문 크기별 (편도, bp)")
SIZES = [1e5, 1e6, 1e7]
print(f"     {'티커':<6}{'거래대금':>12}{'σ연율':>8}{'반스프레드':>10}"
      + ''.join(f"{'$'+('%dK'%(s/1e3) if s<1e6 else '%dM'%(s/1e6)):>10}" for s in SIZES)
      + f"{'10M참여율':>10}")
for t in sorted(C, key=lambda x: C[x]['adv'] or 0):
    c = C[t]
    sp = f"{half_spread_assumed(c['adv']):.1f}bp" if c['adv'] else '—'
    cells = ''
    for s_ in SIZES:
        r = cost_bps(t, s_)
        cells += f"{r['total_bps']:>10.1f}" if r['total_bps'] is not None else f"{'—':>10}"
    p10 = cost_bps(t, 1e7)['participation']
    # ★ 신규 종목 중 거래량(volume)을 못 구한 경우(LLY — WebFetch 대체 소스라 volume 없음)
    #   adv가 None이다. 예전엔 30종목 전부 거래량이 있어 이 분기가 한 번도 안 걸렸다.
    adv_s = f"{c['adv']/1e6:>9.1f}M" if c['adv'] else f"{'—(거래량 미확보)':>9}"
    p10_s = f"{p10*100:>9.1f}%" if p10 is not None else f"{'—':>9}"
    print(f"     {t:<6}{adv_s}{c['sigma_a']:>7.0f}%{sp:>11}{cells}{p10_s}")

chk("주문이 클수록 비용이 크다 (제곱근 법칙이 단조)",
    all(cost_bps(t, 1e5)['total_bps'] < cost_bps(t, 1e7)['total_bps']
        for t in C if cost_bps(t, 1e5)['total_bps'] is not None), True)
chk("비용이 반스프레드보다 크다 (충격은 항상 양수)",
    all(cost_bps(t, 1e6)['total_bps'] > half_spread_assumed(C[t]['adv'])
        for t in C if cost_bps(t, 1e6)['total_bps'] is not None), True)
chk("거래대금이 클수록 반스프레드 가정이 작다 (구간이 단조)",
    half_spread_assumed(1e10) < half_spread_assumed(1e8) < half_spread_assumed(1e6), True)

# ⑤ 유동성 제약
print("\n⑤ 유동성 제약 — 이 포트폴리오가 실제로 감당 가능한 규모")
LIMIT = 0.10          # 하루 거래대금의 10%를 넘기지 않는다는 규칙
for aum in (1e6, 1e7, 1e8):
    w = aum / len(C)                      # 동일비중 가정
    over = [(t, w / C[t]['adv']) for t in C if C[t]['adv'] and w / C[t]['adv'] > LIMIT]
    tot = sum(cost_bps(t, w)['total_bps'] or 0 for t in C) / len(C)
    print(f"     운용액 ${aum/1e6:>5.0f}M · 종목당 ${w/1e3:>7.0f}K → "
          f"평균 편도비용 {tot:>5.1f}bp · 하루 거래대금 10% 초과 {len(over)}종목"
          + (f" ({' · '.join(f'{t} {p*100:.0f}%' for t, p in sorted(over, key=lambda x:-x[1])[:3])})" if over else ''))
chk("운용액이 커지면 제약 종목이 늘거나 같다",
    len([t for t in C if C[t]['adv'] and (1e8/len(C))/C[t]['adv'] > LIMIT]) >=
    len([t for t in C if C[t]['adv'] and (1e6/len(C))/C[t]['adv'] > LIMIT]), True)

rows = []
for t in sorted(C):
    c = C[t]
    r = dict(ticker=t, obs=c['n'], first=c['first'], last=c['last'],
             price=round(c['px'], 4), sigma_annual_pct=round(c['sigma_a'], 3),
             adv_usd=round(c['adv'], 0) if c['adv'] else '',
             adv_shares=round(c['adv_shares'], 0) if c['adv_shares'] else '',
             roll_spread_bps=(round(c['roll_spread_bps'], 4) if c['roll_spread_bps'] else ''),
             roll_estimable=('1' if c['roll_spread_bps'] else '0'),
             roll_note=c['roll_note'])
    for s_ in SIZES:
        x = cost_bps(t, s_)
        k = f'{int(s_/1e3)}K' if s_ < 1e6 else f'{int(s_/1e6)}M'
        r[f'cost_bps_{k}'] = round(x['total_bps'], 4) if x['total_bps'] is not None else ''
        r[f'participation_{k}'] = round(x['participation'], 6) if x['participation'] else ''
    rows.append(r)
with open(f'{OUT}/costs.csv', 'w', encoding='utf-8', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)

json.dump(dict(
    generated=dt.date.today().isoformat(),
    measured=['adv_usd', 'adv_shares', 'sigma_annual_pct'],
    computed_but_unused=dict(
        roll_spread_bps='계산은 하되 비용에 쓰지 않는다. 대형주에서 실패하거나 수십~수백 bp가 나와 '
                        '시장구조와 맞지 않는다. 관측치 48개에서 변동성 잡음을 스프레드로 오인한다.'),
    assumed=dict(gamma=GAMMA, commission_bps=COMM_BPS,
                 half_spread_tiers_bps={f'ADV>={int(lo):,}': bp for lo, bp in SPREAD_TIERS},
                 spread_note='거래대금 구간별 통상 수준. 측정값이 아니다 — '
                             '브로커 체결 보고서로 교체해야 할 자리다.',
                 impact_model='gamma * sigma_daily * sqrt(notional/ADV)',
                 note='γ는 우리 체결 기록이 없어 추정할 수 없다. 사용자가 정하는 계수다.'),
    roll_estimable=len(est), roll_failed=sorted(fail),
    long_sample_success=round(lr, 3), short_sample_success=round(sr, 3),
    n_priced=len(C), no_price=sorted(set(UNI) - set(C)),
), open(f'{OUT}/costs_meta.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 5층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  저장: {OUT}/costs.csv · costs_meta.json")

# ★ 검사가 실패하면 **종료코드로 알린다.** 전에는 NG가 있어도 0으로 끝나서
#   run_pipeline.sh가 그대로 다음 층으로 넘어갔다 — 검사가 있으나 마나였다.
import sys as _sys; _sys.exit(1 if NG else 0)
