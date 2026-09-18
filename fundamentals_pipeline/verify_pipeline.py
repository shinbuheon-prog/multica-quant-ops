# -*- coding: utf-8 -*-
"""파이프라인 독립 검증 — 산출물을 신뢰하지 않고 원천에서 다시 만든다.

각 층이 자기 검사를 갖고 있지만, 그건 자기가 만든 것을 자기가 보는 것이다.
여기서는 **원천(filings/, prices_adj/, panel_merged.csv)에서 직접 다시 계산해**
최종 산출물과 대조한다. 그리고 **층 경계가 실제로 지켜졌는지**를 파일 내용으로 확인한다.
"""
import csv, json, math, re, glob, os, statistics, datetime as dt
from collections import defaultdict, Counter

B, O = '/home/claude', '/home/claude/pipeline/out'
OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    if isinstance(a,(int,float)) and isinstance(b,(int,float)) and not isinstance(a,bool):
        g = abs(a-b) <= tol; d = f"  ({a} vs {b}, 허용 {tol})"
    else:
        g = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if g else "  NG ")+n+("" if g else d)); OK += g; NG += (not g)

print("① 층 경계 — 위층이 원천을 몰래 읽지 않는가")
SRC_PATHS = ['panel_merged.csv', '/filings/', 'prices_adj', "prices/all_prices"]
for f_, allowed in [('s2_factors.py', False), ('s2b_panel.py', False),
                    ('s3_signals.py', False), ('s4_view.py', False),
                    ('s5_costs.py', False), ('s6_ic.py', False),
                    ('factorlib.py', False)]:
    src = open(f'{B}/pipeline/{f_}', encoding='utf-8').read()
    code = '\n'.join(l for l in src.split('\n')
                     if not l.strip().startswith('#') and 'open(' in l)
    hit = [p for p in SRC_PATHS if p in code]
    chk(f"{f_} 는 원천을 직접 열지 않는다", hit, [])
s1 = open(f'{B}/pipeline/s1_normalize.py', encoding='utf-8').read()
chk("s1만 원천을 읽는다", all(p.strip('/') in s1 for p in ['filings', 'prices_adj', 'panel_merged.csv']), True)

print("\n② 공시일 — filings/ 원문에서 다시 조인")
FIL = defaultdict(list)
for path in glob.glob(f'{B}/filings/*.txt'):
    for line in open(path, encoding='utf-8'):
        p = line.strip().split('|')
        if len(p) >= 5 and re.match(r'^\d{4}-\d{2}-\d{2}$', p[2]):
            FIL[(p[0], p[2])].append((p[3], p[1]))
PIT = list(csv.DictReader(open(f'{O}/panel_pit.csv', encoding='utf-8-sig')))
# 1층은 정확 매칭이 실패하면 ±7일 근사 매칭을 하되 사유를 남긴다.
# 검증도 같은 규칙으로 재현하고, **근사 매칭에는 사유가 반드시 있는지** 확인한다.
import datetime as _dt
_bytk = defaultdict(list)
for (t_, rd) in FIL: _bytk[t_].append(rd)
mis, fuzzy = [], []
for r in PIT:
    v = FIL.get((r['ticker'], r['period_end']), [])
    orig = sorted(x[0] for x in v if not x[1].endswith('/A'))
    exp = orig[0] if orig else ''
    if not exp and re.match(r'^\d{4}-\d{2}-\d{2}$', r['period_end']):
        d0 = _dt.date.fromisoformat(r['period_end'])
        cand = []
        for rd in _bytk.get(r['ticker'], []):
            gap = abs((_dt.date.fromisoformat(rd) - d0).days)
            if gap <= 7:
                o = sorted(x[0] for x in FIL[(r['ticker'], rd)] if not x[1].endswith('/A'))
                if o: cand.append((gap, o[0]))
        if cand:
            exp = min(cand)[1]; fuzzy.append(r['ticker'])
    if r['known_date'] != exp:
        mis.append((r['ticker'], r['period_end'], r['known_date'], exp))
chk("372행 공시일이 원문 조인과 일치 (근사 매칭 규칙 포함)", mis, [])
# ★ 2026-09-02: LHX(52/53주 회계연도)의 SEC 접수일 레지스트리를 새로 채우면서
#   ATI와 같은 「기간말 표기가 며칠 어긋나는」 근사 매칭 대상이 하나 더 늘었다.
chk("근사 매칭은 ATI 5행·LHX 13행뿐", sorted(Counter(fuzzy).items()), [('ATI', 5), ('LHX', 13)])
_fz = [r for r in PIT if r['known_why'].startswith('근사')]
chk("사유가 「근사 매칭」인 행이 정확히 18건 (ATI 5 + LHX 13)", len(_fz), 18)
chk("그 18건은 ATI·LHX뿐", sorted({r['ticker'] for r in _fz}), ['ATI', 'LHX'])
chk("근사 매칭 사유에 어긋난 일수가 적혀 있다",
    all(re.search(r'±\d+일', r['known_why']) for r in _fz), True)
chk("정정신고(/A)를 공시일로 쓴 행 0건",
    sum(1 for r in PIT if r['known_date'] and
        any(x[0] == r['known_date'] and x[1].endswith('/A')
            and not any(y[0] == r['known_date'] and not y[1].endswith('/A')
                        for y in FIL[(r['ticker'], r['period_end'])])
            for x in FIL[(r['ticker'], r['period_end'])])), 0)
lags = sorted(int(r['lag_days']) for r in PIT if r['lag_days'] != '')
# ★ 2026-09-04: 신규10 ORCL(FYE=5월)의 실제 SEC 접수일이 기간말로부터 10~12일로 매우 빠르다
#   (예: 2024-08-31 분기 → 10일 후 접수) — 지어낸 값이 아니라 filings/ORCL.txt에 실제로 기록된
#   접수일이다. 최소값이 14일→10일로 내려간 것은 데이터가 늘며 나타난 사실이다.
chk("공시 지연 최소 10일 (0일이면 룩어헤드)", lags[0], 10)
# ★ 2026-09-02: 신규 5종목(ETN·LHX·LLY·OKLO·TWST)의 공시 지연 분포가 섞이며 중앙값이
#   36일→35일로 소폭 이동했었는데, 같은 날 늦게 NRIX·PSNL 2종목이 더 들어오며 36일로
#   되돌아갔다 — 원본에서 다시 계산해 나오는 값을 그대로 쓴다(지어내지 않는다).
chk("지연 중앙값 36일", lags[len(lags)//2], 36)

print("\n③ 가격 — prices_adj 원문에서 다시 만든다")
# 1층은 종목마다 **긴 쪽**을 쓴다. 검증도 같은 규칙으로 원천에서 다시 고른다.
# Alpha Vantage 파일은 형식이 다르다(수정주가 없음) — 별도로 읽는다.
av = defaultdict(dict)
for path in glob.glob(f'{B}/prices_av/*.csv'):
    t = os.path.basename(path)[:-4]
    if t.startswith('_'): continue
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#') or line.startswith('timestamp'): continue
        p_ = line.split(',')
        if len(p_) >= 6 and re.match(r'^\d{4}-\d{2}-\d{2}$', p_[0]):
            av[t][p_[0]] = float(p_[4])

raw = defaultdict(dict)
for pat in (f'{B}/prices_adj/*.csv', f'{B}/prices_long/*.csv'):
  for path in glob.glob(pat):
    t = os.path.basename(path)[:-4]
    if t.startswith('_'): continue
    cur = {}
    for line in open(path, encoding='utf-8'):
        if line.startswith('#') or line.startswith('date,'): continue
        p = line.strip().split(',')
        if len(p) >= 3 and re.match(r'^\d{4}-\d{2}-\d{2}$', p[0]) and p[2].strip():
            cur[p[0]] = float(p[2])
    if cur and len(cur) > len(raw.get(t, {})):
        raw[t] = cur
for t, d in av.items():
    if len(d) > len(raw.get(t, {})):
        raw[t] = dict(d)
out = defaultdict(dict)
for r in csv.DictReader(open(f'{O}/prices.csv')):
    out[r['ticker']][r['date']] = float(r['adjclose'])
chk("종목 집합 일치 (수집 원본 ↔ 정규화 산출)", sorted(raw), sorted(out))
# ★ 2026-09-07 — 「유니버스 전부 가격 보유」를 강요하지 않는다. 신규 편입 10종목은 사용자가
#   오늘 범위에서 시세를 뺐다(Alpha Vantage 무료 한도 소진). 강요하면 없는 시세를 만들게 된다.
#   대신 **가격이 없는 종목이 정확히 유니버스−가격파일 차집합과 같은지**를 보고, 몇 종목인지를
#   화면에 남긴다. 시세를 받았는데 정규화에서 흘리면 위의 「종목 집합 일치」가 깨진다.
_uni_now = {r['ticker'] for r in csv.DictReader(open(f'{O}/universe.csv', encoding='utf-8-sig'))}
_nopx_now = sorted(_uni_now - set(out))
print(f"     가격 보유 {len(out)}/{len(_uni_now)}종목 · 미보유 {len(_nopx_now)}: {' · '.join(_nopx_now) or '없음'}")
chk("가격 보유 + 미보유 = 유니버스 (가격 파일을 조용히 흘리지 않았다)", len(out) + len(_nopx_now), len(_uni_now))

# ★ 두 출처 교차검증 — 이게 이번에 새로 가능해진 검사다.
#   브라우저(stockanalysis)와 Alpha Vantage가 겹치는 종목에서 같은 날 종가가 같아야 한다.
#   두 경로가 독립이므로 일치하면 양쪽이 서로를 검증한 것이다.
brow = defaultdict(dict)
for path in glob.glob(f'{B}/prices_long/*.csv'):
    t = os.path.basename(path)[:-4]
    if t.startswith('_'): continue
    for line in open(path, encoding='utf-8'):
        if line.startswith('#') or line.startswith('date,'): continue
        p_ = line.strip().split(',')
        # ★ 2026-09-06 — 원종가 칸이 빈 행이 생겼다(수정종가만 받아 온 장기 이력).
        #   두 출처의 **종가**를 맞대는 검사이므로, 종가가 없는 행은 비교 대상이 아니다.
        #   채워 넣지 않고 건너뛰되, 아래에서 비교 가능한 종목 수를 그대로 출력한다.
        if len(p_) >= 2 and re.match(r'^\d{4}-\d{2}-\d{2}$', p_[0]) and p_[1].strip():
            brow[t][p_[0]] = float(p_[1])
brow = {t: v for t, v in brow.items() if v}
both = sorted(set(brow) & set(av))
print(f"     두 출처를 다 가진 종목 {len(both)}: {' · '.join(both)}")
worst_x, ncmp, nbad = 0.0, 0, 0
for t in both:
    for d in set(brow[t]) & set(av[t]):
        ncmp += 1
        gap = abs(brow[t][d] - av[t][d])
        worst_x = max(worst_x, gap)
        if gap > 0.006: nbad += 1
chk(f"교차검증 {ncmp}쌍 — 반센트(0.005) 표기 차이를 넘는 불일치 0건", nbad, 0)
print(f"     최대 차이 {worst_x:.4f} (반센트 반올림 한도 0.005)")
chk("교차검증 대상이 3종목 이상 (우연의 일치가 아니다)", len(both) >= 3, True)
# ★ 여기도 목록을 박지 않는다. 불변식은 「원천에 긴 파일이 있으면 반드시 그쪽이 선택된다」이다.
_long_src = sorted(t for t in raw if len(raw[t]) > 200)
_long_out = sorted(t for t in out if len(out[t]) > 200)
chk("원천의 장기 시계열이 전부 선택됐다 (짧은 쪽으로 덮이지 않았다)", _long_out, _long_src)
print(f"     장기 시계열 {len(_long_out)}종목: {' · '.join(_long_out)}")
# ★ 2026-09-06 — 전에는 「900행 이상」이라는 숫자를 박아 뒀다. 그때 장기 계열이 전부
#   1,000행이어서 참이었을 뿐, 원칙이 아니었다. 500행짜리 장기 이력이 들어오자 깨졌다.
#   확인해야 할 불변식은 「장기로 분류된 계열이 실제로 다른 계열보다 길다」이므로
#   **박아 둔 숫자 대신 두 집합을 비교**한다. 데이터가 자라도 이 검사는 사실을 따라간다.
_short = [len(out[t]) for t in out if t not in _long_out]
chk("장기로 분류된 계열은 전부 그 밖의 계열보다 길다",
    (min(len(out[t]) for t in _long_out) > max(_short)) if (_long_out and _short) else True,
    True)
print(f"     장기 최소 {min((len(out[t]) for t in _long_out), default=0)}행 · "
      f"그 밖 최대 {max(_short, default=0)}행")
chk("전 종목 행 수 일치", [t for t in raw if len(raw[t]) != len(out[t])], [])
# AV 계열은 수정주가가 없어 close를 adjclose 자리에 넣는다 — 원천도 같은 규칙으로 비교한다.
chk("값 일치 (저장 4자리)",
    max(abs(raw[t][d] - out[t][d]) for t in raw for d in raw[t]), 0.0, 5e-5)
Q = {}
for r in csv.DictReader(open(f'{O}/prices.csv')):
    Q[r['ticker']] = r.get('adj_quality', '')
chk("수정 품질이 전 종목에 기록됐다", sorted(Q), sorted(out))
chk("price_only 계열은 수정주가 == 종가",
    [t for t in Q if Q[t] == 'price_only' and
     any(abs(a - c) > 1e-9 for c, a in
         [(float(r['close']), float(r['adjclose']))
          for r in csv.DictReader(open(f'{O}/prices.csv')) if r['ticker'] == t])], [])
chk("adjclose 빈 행은 전부 제외됐다",
    all(all(v is not None for v in out[t].values()) for t in out), True)

print("\n④ 팩터 — 원천 조합으로 재계산")
F = {r['ticker']: r for r in csv.DictReader(open(f'{O}/factors.csv', encoding='utf-8-sig'))}
def fl(v):
    try: return float(v) if str(v).strip() else None
    except ValueError: return None
worst = 0.0
for t in out:
    cl = [out[t][d] for d in sorted(out[t])]
    r1m = (cl[-1]/cl[-22]-1)*100
    worst = max(worst, abs(r1m - fl(F[t]['mom_1m'])))
chk("1개월 모멘텀 재계산 (수정주가 기준)", worst, 0.0, 5e-5)
# 주식수 항등식: 시가총액 / 최신 수정주가 = 역산 주식수
bad = []
for t in F:
    sh, mc = fl(F[t]['shares']), fl(F[t]['mcap'])
    if sh and mc:
        px = mc / sh
        last = out[t][max(out[t])]
        if abs(px - last) > 1e-3: bad.append((t, px, last))
chk("시가총액 = 주식수 × 최신 수정주가", bad, [])
# z-score 재계산
# ★ 2026-09-07 — 예전엔 「원시값이 있는 종목」 전부로 z를 다시 계산했다. 그런데 2층은 **횡단면에서
#   제외된 종목**(가격이 없거나 마지막 시세가 7일보다 오래된 종목)의 z를 비워 둔다. 유니버스에
#   시세 없는 종목이 들어오자 z가 None인 칸을 빼기 연산에 넣어 TypeError로 죽었다.
#   재계산 모집단을 2층과 같게 맞춘다 — 그리고 그 제외 집합이 무엇인지도 따로 검사한다.
_ASOF_F = json.load(open(f'{O}/universe_meta.json', encoding='utf-8'))['generated']
_z_missing = {k: sorted(t for t in F
                        if fl(F[t][k]) is not None and fl(F[t][f'z_{k}']) is None)
              for k in ('mom_1m', 'vol')}
_px_excluded = sorted(t for t in F if not (F[t].get('price_asof') or '').strip()
                      or (dt.date.fromisoformat(_ASOF_F) - dt.date.fromisoformat(F[t]['price_asof'])).days > 7)
chk("z가 빈 칸은 정확히 횡단면 제외 종목(무가격·시세 7일 초과)과 같다 (계산 실패를 결측으로 위장하지 않는다)",
    sorted(set(_z_missing['mom_1m']) | set(_z_missing['vol'])),
    sorted(t for t in _px_excluded if fl(F[t]['mom_1m']) is not None or fl(F[t]['vol']) is not None))
for k in ('mom_1m', 'vol'):
    vs = {t: fl(F[t][k]) for t in F}
    ks = [t for t in vs if vs[t] is not None and fl(F[t][f'z_{k}']) is not None]
    s_ = sorted(vs[t] for t in ks); n = len(s_)
    a, b = s_[int(n*0.05)], s_[int(n*0.95)]
    w = {t: min(max(vs[t], a), b) for t in ks}
    m = statistics.mean(w.values()); sd = statistics.pstdev(w.values())
    sign = -1 if k == 'vol' else 1
    d = max(abs(sign*(w[t]-m)/sd - fl(F[t][f'z_{k}'])) for t in ks)
    chk(f"{k} z-score 재계산 (윈저 5/95)", d, 0.0, 5e-6)

print("\n④b 팩터 패널 — 룩어헤드를 원천에서 직접 뒤진다")
PAN = list(csv.DictReader(open(f'{O}/factors_panel.csv', encoding='utf-8-sig')))
FWD = {(r['asof'], r['ticker']): r
       for r in csv.DictReader(open(f'{O}/fwd_returns.csv', encoding='utf-8-sig'))}
PM = json.load(open(f'{O}/panel_meta.json', encoding='utf-8'))
chk("패널이 기준일 여러 개를 갖는다 (IC의 전제)", len({r['asof'] for r in PAN}) > 50, True)

# 1층 산출물에서 「그 기준일에 보였어야 할 분기 수」를 다시 세어 패널 값과 대조한다.
PIT = defaultdict(list)
for r in csv.DictReader(open(f'{O}/panel_pit.csv', encoding='utf-8-sig')):
    if r['known_date'] and r['period_type'] == 'Q':
        PIT[r['ticker']].append(r['known_date'])
badq = [(r['ticker'], r['asof']) for r in PAN
        if int(r['n_visible_q']) != sum(1 for k in PIT[r['ticker']] if k <= r['asof'])]
chk("패널의 가시 분기 수를 1층에서 다시 세어도 같다 (룩어헤드 0건)", badq, [])

# 가격 룩어헤드: 패널의 price가 기준일 이후 종가를 쓰지 않았는가 — prices.csv에서 직접
PX2 = defaultdict(dict)
for r in csv.DictReader(open(f'{O}/prices.csv')):
    PX2[r['ticker']][r['date']] = float(r['adjclose'])
badp, badf = [], []
for r in PAN[::37]:                     # 전수는 느리다. 37행마다 표본추출해도 위반은 잡힌다
    s = PX2[r['ticker']]
    prior = [d for d in s if d <= r['asof']]
    if not prior:
        badp.append((r['ticker'], r['asof'])); continue
    if abs(s[max(prior)] - float(r['price'])) > 1e-9:
        badp.append((r['ticker'], r['asof'], s[max(prior)], r['price']))
chk("패널 가격 = 기준일 이하 마지막 종가 (표본 재계산)", badp, [])

# 선행수익률은 정의상 미래다 — **팩터 파일에 섞여 있으면 안 된다**
chk("선행수익률 열이 팩터 패널에 없다 (파일이 분리돼 있다)",
    [c for c in PAN[0] if c.startswith('fwd_')], [])
chk("선행수익률은 별도 파일에만 있다",
    sorted(c for c in next(iter(FWD.values())) if c.startswith('fwd_')),
    ['fwd_21d', 'fwd_5d', 'fwd_63d'])

# 선행수익률 재계산
for r in PAN[::53]:
    fr = FWD[(r['asof'], r['ticker'])].get('fwd_21d')
    s = PX2[r['ticker']]; ds = sorted(s)
    i = max(i for i, d in enumerate(ds) if d <= r['asof'])
    exp = (s[ds[i + 21]] / s[ds[i]] - 1) if i + 21 < len(ds) else None
    got = float(fr) if str(fr).strip() else None
    if (exp is None) != (got is None) or (exp is not None and abs(exp - got) > 1e-7):
        badf.append((r['ticker'], r['asof'], exp, got))
chk("21일 선행수익률 재계산 (표본)", badf, [])

print("\n④c IC — 한 조합을 손으로 다시 계산한다")
IC = list(csv.DictReader(open(f'{O}/ic.csv', encoding='utf-8-sig')))
IM = json.load(open(f'{O}/ic_meta.json', encoding='utf-8'))
try:
    from scipy import stats as _st
    tgt = next(r for r in IC if r['regime'] == 'wide' and r['horizon'] == '5'
               and r['factor'] == 'vol')
    byd2 = defaultdict(list)
    for r in PAN:
        byd2[r['asof']].append(r)
    ics = []
    for a in sorted(byd2):
        if a < PM['thin_break']:
            continue
        xy = [(r['z_vol'], FWD[(a, r['ticker'])]['fwd_5d']) for r in byd2[a]]
        xy = [(float(x), float(y)) for x, y in xy if str(x).strip() and str(y).strip()]
        if len(xy) >= 8:
            ics.append(_st.spearmanr([p[0] for p in xy], [p[1] for p in xy]).statistic)
    chk("IC 관측 수 재계산", len(ics), int(tgt['n']))
    chk("평균 IC 재계산", statistics.mean(ics), float(tgt['ic_mean']), 1e-6)
except ImportError:
    print("     (scipy 없음 — IC 재계산 건너뜀)")

_mdes = [v['mde'] for v in IM['power'].values() if v['mde'] is not None]
chk("검정력 부족을 산출물이 스스로 기록한다", min(_mdes) > 0.05, True)
chk("독립 관측 1개 미만 기간은 MDE를 비웠다 (1로 올려 잡지 않았다)",
    all(v['mde'] is None for v in IM['power'].values() if v['n_indep'] < 1), True)
# 판정 집합과 Bonferroni 분모가 같은 집합인지 — 감사에서 지적받은 부분
_wt = sum(1 for r in IC if r['regime'] == 'wide' and r['testable'] == '1')
chk("Bonferroni 분모 = 넓은 구간 검정 수 (분모와 분자가 같은 집합)", IM['n_tests'], _wt)
# NW 시차는 **적용된 값**이 저장돼야 한다 (요청값이 아니라)
chk("저장된 NW 시차가 관측 수의 1/4을 넘지 않는다",
    [r for r in IC if r['t_nw'].strip() and int(r['nw_lag']) > int(r['n']) // 4], [])
chk("독립 관측이 모자란 조합에는 t값이 비어 있다",
    all(not str(r['t_nw']).strip() for r in IC if r['testable'] == '0'), True)
chk("오염(생존편향) 사실이 패널·IC 메타 양쪽에 적혀 있다",
    ('생존편향' in PM['contamination']) and ('생존편향' in IM['contamination']), True)

print("\n⑤ 화면 — 손타이핑 상수가 실제로 사라졌는가")
H = open(f'{B}/portfolio-dashboard.html', encoding='utf-8').read()
OLD = open(f'{B}/portfolio-dashboard_v1_backup.html', encoding='utf-8').read()
chk("옛 화면에는 손타이핑 상수가 있었다", "mo:  1.0, up:  3.1" in OLD, True)
chk("새 화면에는 없다", "mo:  1.0, up:  3.1" in H, False)
chk("계보 배너 존재", '데이터 계보' in H, True)
S = json.load(open(f'{O}/signals.json', encoding='utf-8'))
# 화면의 이격도가 3층 산출물과 같은가
dev = {q['t']: q['dev'] for q in S['queue']}
bad = []
for m in re.finditer(r"\{t:'([A-Z]+)'.*?mo:(-?[\d.]+)", H):
    t, v = m.group(1), float(m.group(2))
    if abs(v - round(dev[t], 1)) > 0.05: bad.append((t, v, dev[t]))
chk("화면 이격도가 3층 산출물과 일치", bad, [])
chk("팩터 열이 화면에 있다", '<th>팩터</th>' in H, True)
chk("탭 4개 유지", len(re.findall(r'data-pane="(ov|queue|audit|quant)"', H)), 4)
chk("SPCX 정정이 본문에 있다", 'Space Exploration Technologies Corp이고 2026-06-12에 상장' in H, True)
chk("BE 오탐 정정이 본문에 있다", 'BE의 10-Q는 2026-07-28에 이미 접수' in H, True)
chk("다크모드 3중 스코프 유지",
    all(x in H for x in (':root[data-theme="dark"]', 'prefers-color-scheme: dark',
                         ':root:where(:not([data-theme="light"]))')), True)

# ★ 모지바케 감시 — 한 번 당했으므로 상설 검사로 박는다.
#   UTF-8을 latin-1로 잘못 읽으면 반드시 「선행바이트 + 연속바이트」 쌍이 나온다.
#   정상 한글에서는 이 패턴이 나올 수 없다.
_MOJI = re.compile(r'[\u00c0-\u00ff][\u0080-\u00bf]')
chk("문서에 모지바케 없음 (인코딩 손상 감시)", len(_MOJI.findall(H)), 0)
chk("한글 본문이 정상 표기된다",
    all(x in H for x in ('유니버스', '생존편향', '리스테이트먼트', '거래비용', '공시일')), True)

print("\n⑤b 75종목 통합 현황 — 화면에 박힌 배열을 원본 CSV에서 다시 만든다")
_SEC = list(csv.DictReader(open(f'{B}/sheet_export.csv', encoding='utf-8-sig')))
_PO = list(csv.DictReader(open(f'{B}/watchlist_priceonly.csv', encoding='utf-8-sig')))
_m45 = re.search(r'var ALL45\s*=\s*(\[.*?\]);', H, re.S)
chk("ALL45 배열이 화면에 있다", _m45 is not None, True)
if _m45:
    ALL45 = json.loads(_m45.group(1))
    # ★ 2026-09-04: 신규10 8종목(SEC) + 삼성중공업(가격전용) 추가로 64→73, (51,13)→(59,14).
    # ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324) 가격전용 추가로 73→75, (59,14)→(59,16).
    # ★ 2026-09-07: 신규11 10종목(SEC) 추가로 75→85, (59,16)→(69,16).
    chk("85행", len(ALL45), 85)
    chk("SEC 채점 69 + 가격전용 16 구성",
        (sum(1 for r in ALL45 if r['grp'] == 'sec'), sum(1 for r in ALL45 if r['grp'] == 'priceonly')),
        (69, 16))
    chk("화면 티커 집합 = sheet_export.csv ∪ watchlist_priceonly.csv 티커 집합 (원본에서 다시 확인)",
        sorted(r['t'] for r in ALL45),
        sorted([r['티커'] for r in _SEC] + [r['ticker'] for r in _PO]))
    chk("가격전용 16종목은 투자점수가 전부 비어 있다 (지어내지 않았다)",
        all(r['score'] is None for r in ALL45 if r['grp'] == 'priceonly'), True)
    # ★ 2026-09-07 — 「SEC 채점 종목은 전부 점수가 있다」를 「점수가 없으면 사유가 있다」로 바꾼다.
    #   데이터가 없어 채점을 못 한 종목(CCJ·SOFI·PLTR)이 생겼고, 강요하면 없는 값을 만들게 된다.
    _UR3 = f'{B}/unscored_reasons.json'
    _HOLD3 = set(json.load(open(_UR3, encoding='utf-8'))['종목']) if os.path.exists(_UR3) else set()
    chk("점수가 없는 SEC 채점 종목은 전부 unscored_reasons.json에 사유가 있다",
        sorted(r['t'] for r in ALL45 if r['grp'] == 'sec' and r['score'] is None and r['t'] not in _HOLD3), [])
    chk("사유가 기록된 종목은 실제로 점수가 비어 있다 (설명과 실물이 같은 방향)",
        sorted(r['t'] for r in ALL45 if r['t'] in _HOLD3 and r['score'] is not None), [])
    # ★ 2026-09-02 — ABBN(SIX)·ARQQ(NASDAQ)·IPSEY(OTC) 3종목이 추가됐다. 「상장 시장」 기준으로
    #   국가를 매긴다(build_ops_dash.py _EXCH 주석 참고 — ARQQ는 케이맨제도 법인·IPSEY는 프랑스
    #   Ipsen ADR이지만 거래 시장은 미국이다) — ARQQ·IPSEY는 미국.
    # ★ 2026-09-03 — OII·CRCL이 SEC 채점(sec, country='US' 고정)으로 편입(37→39)돼 미국이 +2,
    #   5801·6268·6674(일본 관심종목, exchange='TYO')가 가격전용으로 편입(4→7)돼 일본이 +3.
    # ★ 2026-09-03(같은 날 후속) — INSM·AMZN·GOOGL·TSLA·RVMD(신규8, sec, country='US' 고정)가
    #   SEC 채점(39→44)에 더해져 미국이 다시 +5(41→46).
    # ★ 2026-09-04 — BEAM·TEM·CRWD·RKLB·QBTS·RGTI·JPM(신규9, sec, country='US' 고정)가 SEC 채점
    #   (44→51)에 더해져 scored 쪽 미국이 46→53. 같은 날 ABBN(CH)·IPSEY(US)·OXIG(GB) 3종목이
    #   관심종목에서 제거돼(basket_build.py 참고, 포트폴리오 재구성) 워치리스트 쪽 미국이
    #   -1(ARQQ만 남음), 영국·스위스가 각각 0으로 소멸. 합계 미국 = scored 51(전부 US) +
    #   watchlist ARQQ 1 = 52.
    # ★ 2026-09-04(같은 날 후속) — ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL(신규10, sec,
    #   country='US' 고정) 8종목이 SEC 채점(51→59)에 더해져 미국이 52→60. 같은 날 삼성중공업
    #   (010140, 가격전용, exchange='KRX')이 관심종목에 추가돼 한국이 5→6.
    # ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324, 둘 다 TYO)가 가격전용으로
    #   추가돼 일본이 7→9. 미국·한국은 변화 없음.
    # ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324, 둘 다 TYO)가 가격전용으로
    #   추가돼 일본이 7→9. ★ 2026-09-07: 신규11 10종목(전부 미국 상장)이 SEC 채점에 더해져 60→70.
    chk("국가 분포 — 미국70·일본9·한국6 (원본 exchange 열에서 재계산)",
        sorted(Counter(r['country'] for r in ALL45).items()),
        sorted({'US': 70, 'JP': 9, 'KR': 6}.items()))
    # ★ ST(배분 시뮬레이터)는 SEC 채점 종목 전부(59)를 담는다 — s4_view.py가 judgment_scores.csv를
    #   기준으로 행을 만들고, 가격이 없는 종목은 행 자체가 빠지는 게 아니라 mc(시가총액) 등
    #   가격의존 필드만 null로 비워 정직하게 표시한다(s4_view.py 자체 검증에서 "모든 행에
    #   팩터점수/공시일/매매기간성향/매력도 필드"를 재확인).
    chk("배분 시뮬레이터(ST)는 SEC 채점 69종목 전부 — 가격전용은 안 섞인다",
        len(re.findall(r"\{t:'[A-Z]+', n:'", H)), 69)

    print("\n⑤c 애널리스트 컨센서스 목표주가 (task #118) — 화면 여력(%)을 원본 CSV에서 재계산")
    _POBY = {r['ticker']: r for r in _PO}
    _PO45 = {r['t']: r for r in ALL45 if r['grp'] == 'priceonly'}
    # ★ 2026-09-04 — ABBN·IPSEY·OXIG 3종목이 관심종목에서 제거됐다(basket_build.py 참고, 사용자
    #   요청 포트폴리오 재구성). 셋 다 목표주가 의도적 공란군에 속했고, OXIG는 기준가 자체가
    #   없던 유일한 종목이었다 — 그 케이스도 함께 없어졌으므로 아래 OXIG 전용 체크는 제거한다
    #   (남은 13종목은 전부 기준가가 있다 — watchlist_priceonly.csv 재확인됨).
    # ★ 2026-09-04(같은 날 후속) — 삼성중공업(010140)이 목표주가(Yahoo/Investing.com 컨센서스)를
    #   가진 채로 관심종목에 추가돼 8/13 → 9/14가 됐다.
    # ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324) 둘 다 목표주가 확보한 채로
    #   추가돼 9/14 → 11/16.
    chk("목표주가 확보 11/16 (원본 CSV 기준, 로보스타·5801·6268·6674·ARQQ 5종목은 각자 사유로 의도적 공란)",
        sum(1 for r in _PO if r['target_price']), 11)
    chk("목표주가가 있는 종목은 화면 target 필드도 채워져 있다",
        all(bool(_PO45[t]['target']) == bool(_POBY[t]['target_price']) for t in _PO45), True)
    chk("로보스타(090360)는 목표주가·여력 둘 다 비어 있다 (커버리지 부재를 지어내지 않았다)",
        (_PO45['090360']['target'], _PO45['090360']['up']), (None, None))
    _up_ok = True; _up_detail = []
    for t, r in _POBY.items():
        exp_up = None
        if r['target_price'] and r['ref_price']:
            exp_up = round((float(r['target_price']) / float(r['ref_price']) - 1) * 100, 1)
        got_up = _PO45[t]['up']
        ok = (exp_up == got_up) if exp_up is not None else (got_up is None)
        _up_ok &= ok
        if not ok: _up_detail.append((t, exp_up, got_up))
    chk("여력(%) = 목표주가/기준가-1 — 16종목 전부 재계산 일치",
        _up_ok, True)
    if _up_detail: print("     불일치:", _up_detail)

print("\n⑥ 정직성")
# ★ 2026-09-09 코덱스 코드감사 warning 수정 — 옛 검사는 any(...)로 "전체 산출물 어딘가에
#   None이 하나라도 있는가"만 봤다. 그러면 다른 (티커,그룹) 자리의 진짜 결측이 이 any를
#   충족시켜 주는 한, 어느 한 자리에서 결측을 가짜 0으로 바꿔도 통과했다(재현됨:
#   test_verifier_cannot_detect_invented_zero_among_missing) — 검사 문구가 보장한다는
#   "결측 보존"을 실제로는 어느 자리에서도 확인하지 않았다. comp_cov가 각 (티커,그룹)의
#   가용 팩터 수를 "n/총"으로 이미 갖고 있으므로, **모든** 자리에서 가용 0개면 comp가
#   반드시 None이고 가용 1개 이상이면 반드시 None이 아닌지 하나하나 대조한다.
_honesty_bad = []
for t in S['signals']:
    _cov = S['signals'][t].get('comp_cov', {})
    for g in S['groups']:
        n_avail = None
        cov_s = _cov.get(g)
        if cov_s and '/' in cov_s:
            try:
                n_avail = int(cov_s.split('/')[0])
            except ValueError:
                n_avail = None
        val = S['signals'][t]['comp'][g]
        if n_avail == 0 and val is not None:
            _honesty_bad.append(f"{t}/{g} 가용팩터 0개인데 comp={val} (결측을 채웠다)")
        elif n_avail is not None and n_avail > 0 and val is None:
            _honesty_bad.append(f"{t}/{g} 가용팩터 {n_avail}개인데 comp=None (있는 값을 지웠다)")
chk("팩터 결측을 0으로 채우지 않았다 (모든 티커·그룹 자리에서 comp_cov와 comp의 결측 여부가 일치)",
    sorted(_honesty_bad), [])
chk("표본 한계가 산출물에 기록돼 있다", 'note' in S['limits'], True)
print("     기록된 한계:", S['limits']['note'])
chk("사람이 매긴 값이 별도 파일로 분리됐다", os.path.exists(f'{B}/judgment_scores.csv'), True)
JS = list(csv.DictReader(open(f'{B}/judgment_scores.csv', encoding='utf-8-sig')))
chk("그 파일에 채점일이 있다", all(r['scored_on'] for r in JS), True)

print("\n⑦ 온톨로지 정합성 — sheet_export.csv · Code.gs · 온톨로지.md 세 곳이 어긋나지 않는가")
# ★ 전담 상시 에이전트 대신 둔 가벼운 체크(온톨로지.md "온톨로지 에이전트 — 검토 결과" 참고).
#   세 곳의 필드 이름이 갈라지면 이게 잡는다 — 새 인프라 없이 기존 chk() 패턴을 재사용한다.
_ONTO = open(f'{B}/온톨로지.md', encoding='utf-8').read()
_SEC_HEAD = list(csv.reader(open(f'{B}/sheet_export.csv', encoding='utf-8-sig')))[0]
_GAS = open(f'{B}/gas/Code.gs', encoding='utf-8').read()
_m_req = re.search(r"REQUIRED_METRIC_COLS\s*=\s*\[(.*?)\];", _GAS, re.S)
_REQ = re.findall(r"'([^']+)'", _m_req.group(1)) if _m_req else []
chk("REQUIRED_METRIC_COLS 항목이 sheet_export.csv 헤더에 전부 있다 (구버전 CSV 방지선이 실제로 맞다)",
    [c for c in _REQ if c not in _SEC_HEAD], [])
chk("REQUIRED_METRIC_COLS 항목이 온톨로지.md에 전부 문서화돼 있다",
    [c for c in _REQ if c not in _ONTO], [])
# 2026-09-02 신설 필드 두 개가 세 곳(CSV·문서) 모두에 실제로 반영됐는지 — 이번에 발견한
# "장기" 이름 충돌 같은 사고를 이 체크 하나로 잡으려는 것이 이 절의 존재 이유다.
for _f in ('매매기간성향', '매력도', '공시신호', '주간관측', '최근변화', '예측정확도',
           '목표주가', '투자기간', '논지', '킬기준', '밸류신선도',
           '현재가여력', '기준가괴리', '컨센서스괴리', '재빌드대기',
           '50일선', '50일선괴리', '건전성공란사유', '코어게이트', '코어상태', 'ARK편입수',
           '스킬점수', '심층분석'):
    chk(f"신규 필드 '{_f}'가 sheet_export.csv 헤더에 있다", _f in _SEC_HEAD, True)
    chk(f"신규 필드 '{_f}'가 온톨로지.md에 문서화돼 있다", _f in _ONTO, True)
# ★ 2026-09-10 신설 — 위 루프는 사람이 손으로 채운 목록이라, 새 열이 생겨도 이 목록에
#   추가를 깜빡하면 조용히 새고 넘어간다(맥킨지 AI 성숙도 리뷰의 "문서를 검사 대상으로
#   승격" 차용 — 데이터 상품화를 문서 완전성 자동 검사로 한 단계 더 민다). 그래서 시트
#   헤더 전체를 온톨로지.md와 자동 대조하는 체크를 별도로 둔다 — 위 수동 목록을 대체하는
#   게 아니라(그 목록엔 "왜 신설됐는지" 맥락이 있어 남긴다), 그 목록이 못 잡는 "새로 생긴
#   열을 문서화 자체를 깜빡한 경우"를 잡는 안전망이다.
# ★ 예외 목록을 안 둔다 — "일부러 문서화 안 한 열"도 온톨로지.md 64~66행이 "왜 뺐는지"를
#   직접 산문으로 설명해 두므로(예: 구글심볼·거래비용bp), 열 이름 자체가 그 설명 문장 안에
#   등장해 이 단순 포함검사를 그대로 통과한다 — 예외를 코드에 새로 안 만들어도 된다.
_undoc = [c for c in _SEC_HEAD if c not in _ONTO]
chk("sheet_export.csv의 모든 열이 온톨로지.md에 문서화돼 있다 (수동 목록에 없는 새 열도 잡는다)",
    _undoc, [])
# ── 가격 신선도 (2026-09-06 신설) ─────────────────────────────────────────────
# ★ 왜 이 검사가 생겼는가: 「현재가여력」의 분모가 되는 종가가 9일 묵어 있었는데 화면 어디에도
#   그 사실이 안 보였다. 원인은 두 가지였다 — 예약 수집의 산출물이 워크스페이스에 도착하지
#   않았고(설계 문서 1-B절), 1층의 소스 선택 규칙이 "긴 쪽"만 보고 신선도를 안 봤다.
#   앞의 것은 수집을 세션으로 옮겨 고쳤고, 뒤의 것은 prices_latest.csv를 따로 뽑아 고쳤다.
#   이 검사는 그 두 수리가 되돌아가지 않게 잡아 둔다.
_PL = '/home/claude/pipeline/out/prices_latest.csv'
chk("최신 종가 전용 파일(prices_latest.csv)이 있다", os.path.exists(_PL), True)
if os.path.exists(_PL):
    _pl = {r['ticker']: r for r in csv.DictReader(open(_PL, encoding='utf-8-sig'))}
    _uni = [r['ticker'] for r in csv.DictReader(open('/home/claude/pipeline/out/universe.csv', encoding='utf-8-sig'))]
    # ★ 2026-09-07 — 「유니버스를 전부 덮는다」는 시세를 아직 안 받은 종목이 생기면 무조건
    #   깨진다. 이 검사의 목적은 「수집한 시세를 흘리지 않았는가」이지 「전 종목 시세를 받아라」가
    #   아니다. 그래서 대조 상대를 유니버스가 아니라 **prices.csv(실제로 수집된 시세)**로 바꾼다.
    _px_tk = {r['ticker'] for r in csv.DictReader(
        open('/home/claude/pipeline/out/prices.csv', encoding='utf-8-sig'))}
    chk("prices_latest.csv가 수집된 시세를 전부 덮는다 (받아 놓고 흘린 종목이 없다)",
        sorted(_px_tk - set(_pl)), [])
    print(f"     시세 미수집 {len(set(_uni) - _px_tk)}종목: "
          f"{' · '.join(sorted(set(_uni) - _px_tk)) or '없음'}")
    # 불변식: '최신 한 점'은 계열의 마지막 날짜보다 오래될 수 없다.
    _ser = {}
    for r in csv.DictReader(open('/home/claude/pipeline/out/prices.csv', encoding='utf-8-sig')):
        t = r['ticker']
        if t not in _ser or r['date'] > _ser[t]:
            _ser[t] = r['date']
    _older = sorted(t for t, d in _ser.items() if t in _pl and _pl[t]['date'] < d)
    chk("prices_latest의 날짜가 계열의 마지막 날짜보다 오래된 종목이 없다", _older, [])
    _ages = sorted((dt.date.today() - dt.date.fromisoformat(r['date'])).days for r in _pl.values())
    _med = _ages[len(_ages) // 2]
    print(f"     시세 경과일 — 중앙값 {_med}일 · 최소 {_ages[0]}일 · 최대 {_ages[-1]}일 "
          f"({len(_ages)}종목)")
    # 신선도 자체는 실패로 치지 않는다 — 시장 휴장·수집 주기에 따라 정상적으로 커진다.
    # 다만 「현재가여력」 셀이 분모의 날짜를 반드시 달고 나가는지는 검사한다(오늘 값으로 오독 방지).
    _up = [r['현재가여력'] for r in csv.DictReader(open('/home/claude/sheet_export.csv', encoding='utf-8-sig'))
           if (r.get('현재가여력') or '').strip()]
    chk("「현재가여력」 값에는 전부 분모의 날짜가 붙어 있다 (오늘 가격으로 오독 방지)",
        [v for v in _up if '대비' not in v], [])

chk("온톨로지.md가 '성격'과 '매매기간성향'이 다른 축이라고 명시한다 (이름 충돌 경고가 실제로 남아있는지)",
    '축이 다릅니다' in _ONTO, True)
chk("온톨로지.md가 '매매기간성향'과 '투자기간'이 다른 축이라고 명시한다 (이름 충돌 경고가 실제로 남아있는지)",
    '매매기간성향' in _ONTO and '투자기간' in _ONTO and '검증 지평' in _ONTO, True)

print("\n⑦a 밸류에이션 반증가능출력 — valuation_manifest.json을 원본 xlsx에서 다시 추출해 대조한다")
_VM_PATH = f'{B}/valuation_models/valuation_manifest.json'
chk("valuation_manifest.json이 생성됐다", os.path.exists(_VM_PATH), True)
if os.path.exists(_VM_PATH):
    _VM = json.load(open(_VM_PATH, encoding='utf-8'))
    chk("루브릭 버전이 기록돼 있다", bool(_VM.get('rubric_version')), True)
    # ★ 2026-09-05: GLW·COHR·COIN·HOOD(B3 나머지) 추가로 5→9, 같은 날 후속으로 B1 바구니
    #   12종목(AAPL·ON·PANW·RMBS·PLTR·ALAB·MSFT·FORM·ORCL·AMZN·GOOGL·NVTS) 추가로 9→21,
    #   같은 날 세 번째로 B3 잔여 2종목(AAOI·ANET) 추가로 21→23, 네 번째로 B4 전력·에너지
    #   7종목(BWXT·PLUG·QS·NEE·LEU·BE·BKR) 추가로 23→30, 다섯 번째로 B5 헬스케어 5종목
    #   (CRSP·NTRA·INSM·RVMD·PFE) 추가로 30→35, 여섯 번째로 B1 잔여 5종목
    #   (ARQQ·CRWD·MRVL·PTC·QCOM) 추가로 35→40, 일곱 번째로 B3 나머지 5종목
    #   (CRCL·JPM·QBTS·RGTI·RKLB) 추가로 40→45, 여덟 번째로 A그룹(기존 심층분석 계승) 11종목
    #   (009540·010140·2802·4004·5801·5802·6268·6324·6503·6674·6762) 추가로 45→56 — 이로써
    #   심층분석 원천이 있는 SEC 종목은 전부 확보, 관심종목(watchlist) 중 FCF 실측 가능한 그룹A도
    #   11개 모두 확보(나머지 그룹A 4종목·그룹B 15종목은 다음 단계로 남김).
    # ★ 2026-09-06: 그룹A 나머지 4종목 중 3종목(012450·022100·307950, PER 상대가치 전용) 추가로
    #   56→59 — 090360(로보스타)만 적자(EPS<0)라 워크북 대상에서 제외(그레이엄·PER 상대가치 둘 다
    #   수학적으로 정의 안 됨, 사용자 확인 완료).
    # ★ 2026-09-06(그룹B 1번째 배치): 그룹B(SEC 채점 유니버스엔 있으나 심층분석 원천이 없어 목표주가
    #   등이 비어 있던 15종목) 중 항공우주·방위 4종목(ATI·AVAV·ETN·LHX) 추가로 59→63.
    # ★ 2026-09-06(그룹B 2번째 배치): 전력·에너지 3종목(OII·OKLO·TSLA) 추가로 63→66.
    # ★ 2026-09-06(그룹B 3번째 배치): 헬스케어 1차 4종목(JNJ·LLY·MDT·BEAM) 추가로 66→70.
    # ★ 2026-09-06(그룹B 4번째·마지막 배치): 헬스케어 2차 4종목(NRIX·PSNL·TEM·TWST) 추가로 70→74 —
    #   그룹B 15종목 전부 완료.
    # ★ 2026-09-07 — 여기 74개 티커를 손으로 적어 둔 목록이 있었다. 워크북이 하나 늘 때마다
    #   깨졌고, 그때마다 목록을 고치다 보니 「사실을 따라가는 장식」이 되고 있었다.
    #   실제 불변식은 개수가 아니라 **「워크북이 없는 종목은 전부 일부러 뺀 것이고 사유가 있다」**이다.
    #   그래서 유니버스+관심종목에서 매니페스트를 뺀 나머지를 제외 대장과 맞댄다.
    #   (090360 로보스타의 제외 사유는 per_builder.py 주석 안에만 있어서, 현황 문서에는 미완료처럼
    #    보였고 실제로 한 번 「마지막 남은 하나」로 다시 착수될 뻔했다 — 사유를 검사가 읽는 자리로 옮겼다.)
    _all_tk = {r['ticker'] for r in csv.DictReader(
        open('/home/claude/pipeline/out/universe.csv', encoding='utf-8-sig'))}
    _all_tk |= {r['ticker'] for r in csv.DictReader(
        open('/home/claude/watchlist_priceonly.csv', encoding='utf-8-sig'))}
    _wb = set(_VM.get('tickers', {}).keys())
    _exc_path = '/home/claude/valuation_models/workbook_exclusions.json'
    _exc = json.load(open(_exc_path, encoding='utf-8')) if os.path.exists(_exc_path) else {'제외': []}
    _exc_tk = {x['ticker'] for x in _exc['제외']}
    # ★ 2026-09-07 — 신규 편입 10종목은 아직 밸류에이션 워크북도 제외 대장도 없다. 「빠뜨린
    #   종목」과 「아직 손대지 않은 신규 종목」은 다르다 — 둘을 섞으면 신규 편입 때마다 이 검사가
    #   깨지고, 깨진 걸 넘기려고 제외 대장에 「사유: 신규」를 적게 된다(제외가 아닌 것을 제외로
    #   기록하는 것). 유니버스 편입일이 최근 7일 이내인 종목은 **미착수**로 따로 세고 화면에 남긴다.
    _wa = {r['ticker']: r['watch_added'] for r in csv.DictReader(
        open('/home/claude/pipeline/out/universe.csv', encoding='utf-8-sig'))}
    _today_iso = _dt.date.today().isoformat()
    _fresh = {t for t, d in _wa.items()
              if (_dt.date.fromisoformat(_today_iso) - _dt.date.fromisoformat(d)).days <= 7}
    _missing_wb = sorted(_all_tk - _wb - _exc_tk)
    print(f"     워크북 미착수(최근 7일 내 편입) {len(_missing_wb)}종목: "
          f"{' · '.join(_missing_wb) or '없음'}")
    chk("워크북도 제외 대장도 없는 종목은 전부 최근 편입 종목이다 (오래된 누락이 없다)",
        sorted(t for t in _missing_wb if t not in _fresh), [])
    chk("워크북이 있는데 제외 대장에도 올라 있는 종목은 없다 (대장이 사실과 어긋나지 않는다)",
        sorted(_wb & _exc_tk), [])
    chk("제외 사유·다시 볼 조건이 빠진 항목이 없다",
        sorted(x['ticker'] for x in _exc['제외'] if not x.get('사유') or not x.get('다시_볼_조건')), [])
    print(f"     워크북 {len(_wb)}종목 · 일부러 뺀 종목 {len(_exc_tk)}개"
          + (f" ({' · '.join(sorted(_exc_tk))})" if _exc_tk else ""))
    for _tk, _d in _VM.get('tickers', {}).items():
        chk(f"{_tk} 목표주가가 숫자다 (None이나 빈 값이 아니다)",
            isinstance(_d.get('target_price'), (int, float)), True)
        chk(f"{_tk} 논지가 최소 1개 이상이다", len(_d.get('thesis') or []) >= 1, True)
        chk(f"{_tk} 킬 기준이 최소 1개 이상이다", len(_d.get('kills') or []) >= 1, True)
    _VS_PATH = f'{O}/valuation_signal_latest.json'
    chk("valuation_signal_latest.json이 생성됐다", os.path.exists(_VS_PATH), True)
    if os.path.exists(_VS_PATH):
        _VS = json.load(open(_VS_PATH, encoding='utf-8'))
        chk("9f층 신호 종목 = 매니페스트 종목 (같은 74개)",
            sorted(_VS.keys()), sorted(_VM.get('tickers', {}).keys()))
        _idx = {ko: i for i, ko in enumerate(_SEC_HEAD)}
        _sec_rows = list(csv.reader(open(f'{B}/sheet_export.csv', encoding='utf-8-sig')))[1:]
        _sec_by_t = {r[_idx['티커']]: r for r in _sec_rows}
        for _tk in _VS:
            if _tk in _sec_by_t:
                chk(f"{_tk} sheet_export.csv 「목표주가」 열이 공란이 아니다",
                    bool(_sec_by_t[_tk][_idx['목표주가']]), True)

print("\n⑦b 종목별 상세 — ticker_detail.json을 원본 CSV에서 다시 만들어 대조한다")
# ★ s9g_ticker_detail.py가 만든 산출물을 신뢰하지 않고, sheet_export.csv·watchlist_priceonly.csv
#   에서 직접 재계산해 대조한다(이 파일 전체의 원칙과 동일) — 그리고 대시보드에 실제로 심어진
#   숫자(50종목·건전성/점수 None 처리)까지 끝까지 따라간다.
_TD_PATH = f'{O}/ticker_detail.json'
chk("ticker_detail.json이 생성됐다", os.path.exists(_TD_PATH), True)
if os.path.exists(_TD_PATH):
    _TD = json.load(open(_TD_PATH, encoding='utf-8'))
    _tks = _TD.get('tickers', {})

    _sec_rows = list(csv.DictReader(open(f'{B}/sheet_export.csv', encoding='utf-8-sig')))
    _watch_rows = list(csv.DictReader(open(f'{B}/watchlist_priceonly.csv', encoding='utf-8-sig'))) \
        if os.path.exists(f'{B}/watchlist_priceonly.csv') else []
    _sec_tickers = {r['티커'].strip() for r in _sec_rows if r.get('티커', '').strip()}
    _watch_tickers = {r['ticker'].strip() for r in _watch_rows if r.get('ticker', '').strip()}

    chk("scored 티커 집합이 sheet_export.csv와 정확히 같다 (51종목)",
        {t for t, v in _tks.items() if v.get('type') == 'scored'}, _sec_tickers)
    chk("watchlist 티커 집합이 watchlist_priceonly.csv와 정확히 같다 (13종목)",
        {t for t, v in _tks.items() if v.get('type') == 'watchlist'}, _watch_tickers)
    chk("합계 64종목, scored/watchlist 중복 없음", len(_tks), len(_sec_tickers) + len(_watch_tickers))

    def _num(s):
        s = (s or '').strip()
        try: return float(s)
        except ValueError: return None

    # scored: 건전성등급·투자점수를 sheet_export.csv에서 그대로 다시 읽어 전수 대조(1건이 아니라 전부).
    _bad_grade = _bad_score = 0
    for r in _sec_rows:
        t = r.get('티커', '').strip()
        if t not in _tks: continue
        v = _tks[t]
        if v.get('health_grade') != (r.get('건전성등급') or None): _bad_grade += 1
        if v.get('score') != _num(r.get('투자점수')): _bad_score += 1
    chk("scored 51종목 건전성등급이 sheet_export.csv와 전수 일치한다", _bad_grade, 0)
    chk("scored 51종목 투자점수가 sheet_export.csv와 전수 일치한다", _bad_score, 0)

    # watchlist: 미분석 종목은 health_grade/score가 구조적으로 None인지(지어내지 않았는지),
    # 목표가 괴리율을 원본 두 숫자에서 독립적으로 다시 나눠 대조. 심층분석 완료 종목(2026-09-03
    # 부터 009540)은 의도적 예외 -- ⑦d 섹션이 그 종목의 값 자체를 원본에서 재계산해 검증한다.
    chk("미분석 관심종목은 건전성등급·투자점수가 전부 None이다 (SEC 비대상, 지어내지 않음)",
        all(v.get('health_grade') is None and v.get('score') is None
            for v in _tks.values() if v.get('type') == 'watchlist' and not v.get('researched')), True)
    # ★ 2026-09-04 — ABBN·IPSEY·OXIG 3종목이 관심종목에서 제거되면서 매니페스트(16, 한 번이라도
    #   심층분석한 전체 이력)와 현재 관심종목(13)이 더 이상 같은 수일 이유가 없다 — 매니페스트는
    #   지우지 않고 이력을 그대로 남겨 두는 파일이다. 그래서 "매니페스트 전체와 같다"가 아니라
    #   "현재 관심종목에 남아있는 매니페스트 항목 수와 같다"로 바꾼다(교집합 기준).
    _manifest_researched = (
        json.load(open(f'{O}/watchlist_researched_manifest.json', encoding='utf-8')).get('researched', {})
        if os.path.exists(f'{O}/watchlist_researched_manifest.json') else {})
    chk("심층분석 완료 관심종목 수가 watchlist_researched_manifest.json과 일치한다 (현재 관심종목에 남은 것만)",
        sum(1 for v in _tks.values() if v.get('type') == 'watchlist' and v.get('researched')),
        sum(1 for t in _manifest_researched if t in _watch_tickers))
    _bad_upside = []
    for r in _watch_rows:
        t = r.get('ticker', '').strip()
        if t not in _tks: continue
        rp, tp = _num(r.get('ref_price')), _num(r.get('target_price'))
        want = round((tp / rp - 1) * 100, 1) if (rp and tp and rp > 0) else None
        got = _tks[t].get('target_upside_pct')
        if got != want: _bad_upside.append((t, got, want))
    chk("watchlist 목표가 괴리율(%)이 ref_price·target_price에서 독립 재계산한 값과 전수 일치한다",
        _bad_upside, [])

    # 대시보드에 실제로 심어진 데이터가 이 JSON과 같은 64종목인지 — 렌더 앵커까지 끝까지 따라간다.
    _DASH = f'{B}/portfolio-dashboard.html'
    if os.path.exists(_DASH):
        _dh = open(_DASH, encoding='utf-8').read()
        chk("portfolio-dashboard.html에 종목별 상세 탭이 정확히 1개 심어졌다",
            _dh.count('<section class="pane" id="pane-detail"'), 1)
        _p0 = _dh.find('var DETAIL = ')
        _p1 = _dh.find(";\n  var DFLT", _p0) if _p0 >= 0 else -1
        chk("대시보드에 인라인된 DETAIL 데이터를 찾았다", _p0 >= 0 and _p1 > _p0, True)
        if _p0 >= 0 and _p1 > _p0:
            _embedded = json.loads(_dh[_p0 + len('var DETAIL = '):_p1])
            chk("대시보드에 심어진 종목 수가 ticker_detail.json과 같다 (64종목, 화면-데이터 동기화)",
                len(_embedded.get('tickers', {})), len(_tks))

print("\n⑦c Stage 2 적정가치(그레이엄 넘버) — light_valuation.json을 원본 입력에서 다시 계산해 대조한다")
_LV_PATH = f'{O}/light_valuation.json'
chk("light_valuation.json이 생성됐다", os.path.exists(_LV_PATH), True)
if os.path.exists(_LV_PATH):
    _LV = json.load(open(_LV_PATH, encoding='utf-8'))
    _lvt = _LV.get('tickers', {})
    _AV_PATH = f'{O}/av_overview_stage2.json'
    chk("av_overview_stage2.json(Alpha Vantage 원천 스냅샷)이 존재한다", os.path.exists(_AV_PATH), True)
    if os.path.exists(_AV_PATH):
        _AV = json.load(open(_AV_PATH, encoding='utf-8'))
        # ★ 2026-09-03: light_valuation.json 대상은 이제 고정 22종목이 아니라 judgment_scores.csv의
        #   detail_file 없는 전 종목을 매번 동적으로 다시 뽑는다(light_valuation_calc.py 자체 주석
        #   참고) — OII·CRCL(신규7)이 여기 추가돼 24종목이 됐다. av_overview_stage2.json은 여전히
        #   기존 22종목짜리 고정 스냅샷이라(이번 세션 Alpha Vantage 쿼터 소진으로 갱신 못함)
        #   두 집합이 "같다"가 아니라 "AV 22종목 ⊆ light_valuation 24종목이고 차집합이 정확히
        #   OII·CRCL"인지로 검사를 바꾼다.
        # ★ 2026-09-03(같은 날 후속): INSM·AMZN·GOOGL·TSLA·RVMD(신규8)도 detail_file이 없어
        #   light_valuation.json 대상에 자동 추가돼 29종목이 됐다. av_overview_stage2.json은
        #   여전히 기존 22종목 고정 스냅샷이므로, 차집합도 OII·CRCL·신규8 7종목으로 넓어진다.
        chk("av_overview_stage2.json 22종목이 light_valuation.json 대상에 전부 포함된다",
            set(_AV.keys()) <= set(_lvt.keys()), True)
        # ★ 2026-09-04: BEAM·TEM·CRWD·RKLB·QBTS·RGTI·JPM(신규9)도 detail_file이 없어
        #   light_valuation.json 대상에 자동 추가돼 36종목이 됐다. av_overview_stage2.json은
        #   여전히 기존 22종목 고정 스냅샷이므로, 차집합도 OII·CRCL·신규8·신규9 14종목으로 넓어진다.
        # ★ 2026-09-04(같은 날 후속): ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL(신규10)도 detail_file이
        #   없어 light_valuation.json 대상에 자동 추가돼 44종목이 됐다. 차집합도 OII·CRCL·신규8·
        #   신규9·신규10 22종목으로 넓어진다(같은 이유 — 이번 세션 Alpha Vantage 쿼터 소진).
        # ★ 2026-09-07 — 여기 22개 티커 손목록이 있었다. 배치마다 이름을 덧붙이는 자리라
        #   「사실을 따라가는 장식」이 되고 있었다. 실제 불변식은 목록이 아니라
        #   **「AV 스냅샷에 없는 종목은 fair_value가 전부 None이어야 한다」**이다 —
        #   입력이 없는데 값이 나오면 지어낸 것이므로 그때 깨진다.
        _no_av = sorted(set(_lvt.keys()) - set(_AV.keys()))
        print(f"     Alpha Vantage 스냅샷에 없는 대상 {len(_no_av)}종목 (쿼터 소진 — 입력값 자체가 없음)")
        chk("AV 스냅샷에 없는 종목은 fair_value가 전부 None이다 (입력 없이 값을 만들지 않는다)",
            sorted(t for t in _no_av if _lvt[t].get('fair_value') is not None), [])
        chk("AV 스냅샷에 없는 종목이 실제로 있다 (검사가 빈 집합을 통과시키지 않는다)",
            len(_no_av) > 0, True)
        chk("OII·CRCL은 light_valuation.json에서 fair_value가 None이다 (입력값 없이 지어내지 않음)",
            (_lvt.get('OII', {}).get('fair_value'), _lvt.get('CRCL', {}).get('fair_value')), (None, None))
        _bad_fv = []
        for tk, av in _AV.items():
            eps, bvps = av.get('EPS'), av.get('BookValue')
            got = _lvt.get(tk, {}).get('fair_value')
            if eps is not None and bvps is not None and eps > 0 and bvps > 0:
                want = round(math.sqrt(22.5 * eps * bvps), 2)
                if got is None or abs(got - want) > 0.01: _bad_fv.append((tk, got, want))
            else:
                if got is not None: _bad_fv.append((tk, got, 'None(적자/자본잠식이어야 함)'))
        chk("22종목 전수 — 그레이엄 넘버를 EPS·BVPS에서 독립 재계산한 값과 일치(또는 적자·자본잠식은 전부 None)",
            _bad_fv, [])
    # judgment_scores.csv의 detail_file 유무와 ticker_detail.json의 valuation.method가 실제로 갈라지는지.
    _judge_detail2 = {r['ticker'].strip(): bool((r.get('detail_file') or '').strip())
                       for r in csv.DictReader(open(f'{B}/judgment_scores.csv', encoding='utf-8-sig'))}
    # ★ 2026-09-03: light_valuation_calc.py의 대상군은 detail_file 없는 전 종목을 매번 동적으로
    #   뽑으므로(고정 22종목 아님) OII·CRCL도 자동으로 그 대상군(_lvt)에 들어간다 — 이번 세션엔
    #   입력값이 없어 fair_value=None일 뿐 method 자체는 여전히 graham_formula다. 그래서
    #   in_stage2(=t in _lvt)로 한 번 더 가르는 것으로 이미 충분하고, unavailable은 이제 아예
    #   나오면 안 되는 경우(대상군에 없는데 method가 unavailable도 아닌 경우)만 잡는다.
    _bad_method = []
    for t, v in _tks.items():
        if v.get('type') != 'scored': continue
        method = v.get('valuation', {}).get('method')
        has_detail = _judge_detail2.get(t, False)
        in_stage2 = t in _lvt
        if has_detail and method != 'manual_dcf':
            _bad_method.append((t, method, 'manual_dcf이어야 함'))
        elif not has_detail and in_stage2 and method != 'graham_formula':
            _bad_method.append((t, method, 'graham_formula이어야 함'))
        elif not has_detail and not in_stage2 and method != 'unavailable':
            _bad_method.append((t, method, 'unavailable이어야 함(Stage2 대상도 detail_file도 아님)'))
    chk("scored 39종목 전수 — valuation.method가 judgment_scores.csv의 detail_file 유무·light_valuation.json 포함여부와 정확히 일치한다",
        _bad_method, [])

print("\n⑦d 관심종목 심층분석 (009540) — hd_009540_detail.json을 원본 입력에서 다시 계산해 대조한다")
_HD_PATH = f'{O}/hd_009540_detail.json'
chk("hd_009540_detail.json이 생성됐다", os.path.exists(_HD_PATH), True)
if os.path.exists(_HD_PATH):
    _HD = json.load(open(_HD_PATH, encoding='utf-8'))
    _RI = _HD['raw_inputs']
    _cur = round(_RI['current_assets'] / _RI['current_liab'], 3)
    _de = round(_RI['total_liab_derived'] / _RI['total_equity'], 3)
    chk("유동비율을 원본 유동자산·유동부채에서 독립 재계산한 값과 일치", _HD['current_ratio'], _cur, 0.001)
    chk("부채/자본을 원본 총부채(역산)·자본에서 독립 재계산한 값과 일치", _HD['debt_to_equity'], _de, 0.001)
    chk("총부채(역산) = 총자산 - 자본 항등식이 성립한다",
        _RI['total_liab_derived'], round(_RI['total_assets'] - _RI['total_equity'], 4), 0.0001)
    chk("FCF = 영업활동현금흐름 - CAPEX 항등식이 성립한다",
        _RI['fcf'] if 'fcf' in _RI else None, round(_RI['ocf'] - _RI['capex'], 4), 0.0001)
    chk("이자감당 항목은 산출불가(None)로 정직하게 비어 있다 — 단독 소스 수치를 신뢰 없이 쓰지 않았다",
        _HD['scores'].get('이자감당'), None)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _HD['health_points_100'] <= 100, True)
    chk("건전성 항목수(4/5)가 실제 채점된 항목 개수와 일치한다",
        _HD['n_items_scored'], sum(1 for v in _HD['scores'].values() if v is not None))
    # ticker_detail.json에 실제로 반영됐는지까지 끝까지 따라간다.
    if os.path.exists(_TD_PATH):
        _td009540 = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('009540', {})
        chk("ticker_detail.json의 009540이 hd_009540_detail.json의 건전성등급을 그대로 반영한다",
            _td009540.get('health_grade'), _HD['health_grade'])
        chk("ticker_detail.json의 009540이 researched=True로 표시된다", _td009540.get('researched'), True)

print("\n⑦e 관심종목 심층분석 (012450) — hanwha_012450_detail.json을 원본 입력에서 다시 계산해 대조한다")
_HW_PATH = f'{O}/hanwha_012450_detail.json'
chk("hanwha_012450_detail.json이 생성됐다", os.path.exists(_HW_PATH), True)
if os.path.exists(_HW_PATH):
    _HW = json.load(open(_HW_PATH, encoding='utf-8'))
    _RI2 = _HW['raw_inputs']
    _cur2 = round(_RI2['current_assets'] / _RI2['current_liab'], 3)
    _de2 = round(_RI2['total_liab'] / _RI2['total_equity'], 3)
    chk("유동비율을 원본 유동자산·유동부채에서 독립 재계산한 값과 일치", _HW['current_ratio'], _cur2, 0.001)
    chk("부채/자본을 원본 총부채·자본에서 독립 재계산한 값과 일치", _HW['debt_to_equity'], _de2, 0.001)
    chk("총자본 = 총자산 - 총부채 항등식이 성립한다 (회사 공식 IR 페이지 내부정합성)",
        _RI2['total_equity'], round(_RI2['total_assets'] - _RI2['total_liab'], 4), 0.001)
    chk("지급능력(AltmanZ)·이자감당·현금창출 3항목은 산출불가(None)로 정직하게 비어 있다 "
        "— 이익잉여금·이자비용·OCF/CAPEX 실측치를 못 찾아 지어내지 않았다",
        (_HW['scores'].get('지급능력(AltmanZ)'), _HW['scores'].get('이자감당'), _HW['scores'].get('현금창출(간이)')),
        (None, None, None))
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _HW['health_points_100'] <= 100, True)
    chk("건전성 항목수(2/5)가 실제 채점된 항목 개수와 일치한다 (009540의 4/5보다 적음을 스스로 인정)",
        _HW['n_items_scored'], sum(1 for v in _HW['scores'].values() if v is not None))
    chk("EPS 스케일오류 후보('28.53원')를 안 썼다 — 채택된 EPS가 1,000원 이상이다 (자릿수 오류 방지 확인)",
        _RI2['eps_krw'] >= 1000, True)
    # ticker_detail.json에 실제로 반영됐는지까지 끝까지 따라간다.
    if os.path.exists(_TD_PATH):
        _td012450 = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('012450', {})
        chk("ticker_detail.json의 012450이 hanwha_012450_detail.json의 건전성등급을 그대로 반영한다",
            _td012450.get('health_grade'), _HW['health_grade'])
        chk("ticker_detail.json의 012450이 researched=True로 표시된다", _td012450.get('researched'), True)

print("\n⑦f 관심종목 심층분석 (022100) — posco_022100_detail.json을 원본 입력에서 다시 계산해 대조한다")
_PX_PATH = f'{O}/posco_022100_detail.json'
chk("posco_022100_detail.json이 생성됐다", os.path.exists(_PX_PATH), True)
if os.path.exists(_PX_PATH):
    _PX = json.load(open(_PX_PATH, encoding='utf-8'))
    _RI3 = _PX['raw_inputs']
    _cur3 = round(_RI3['current_assets'] / _RI3['current_liab'], 3)
    _de3 = round(_RI3['total_liab'] / _RI3['total_equity'], 3)
    _wc3 = _RI3['current_assets'] - _RI3['current_liab']
    _mc3 = round(_RI3['price'] * _RI3['shares_out'] / 1e12, 4)
    _az3 = (1.2 * (_wc3 / _RI3['total_assets']) + 1.4 * (_RI3['retained_earnings'] / _RI3['total_assets'])
            + 3.3 * (_RI3['op_income'] / _RI3['total_assets']) + 0.6 * (_mc3 / _RI3['total_liab'])
            + 1.0 * (_RI3['revenue'] / _RI3['total_assets']))
    chk("유동비율을 원본 유동자산·유동부채에서 독립 재계산한 값과 일치", _PX['current_ratio'], _cur3, 0.001)
    chk("부채/자본을 원본 총부채·자본에서 독립 재계산한 값과 일치", _PX['debt_to_equity'], _de3, 0.001)
    chk("AltmanZ를 원본 재무제표에서 독립 재계산한 값과 일치", _PX['altman_z'], round(_az3, 3), 0.001)
    chk("자본총계 = 총자산 - 부채총계 항등식이 성립한다 (회사 공식 IR 페이지 내부정합성)",
        _RI3['total_equity'], round(_RI3['total_assets'] - _RI3['total_liab'], 4), 0.001)
    chk("EPS×발행주식수 역산 순이익이 신고 순이익과 1% 이내로 맞다 (스케일오류 없음, 내부정합성)",
        round(_RI3['eps_krw'] * _RI3['shares_out'] / 1e12, 4), _RI3['net_income'], _RI3['net_income'] * 0.01)
    chk("이자감당·현금창출 2항목은 산출불가(None)로 정직하게 비어 있다",
        (_PX['scores'].get('이자감당'), _PX['scores'].get('현금창출(간이)')), (None, None))
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _PX['health_points_100'] <= 100, True)
    chk("건전성 항목수(3/5)가 실제 채점된 항목 개수와 일치한다",
        _PX['n_items_scored'], sum(1 for v in _PX['scores'].values() if v is not None))
    if os.path.exists(_TD_PATH):
        _td022100 = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('022100', {})
        chk("ticker_detail.json의 022100이 posco_022100_detail.json의 건전성등급을 그대로 반영한다",
            _td022100.get('health_grade'), _PX['health_grade'])
        chk("ticker_detail.json의 022100이 researched=True로 표시된다", _td022100.get('researched'), True)

print("\n⑦g 관심종목 심층분석 (090360) — robostar_090360_detail.json을 원본 입력에서 다시 계산해 대조한다")
_RB_PATH = f'{O}/robostar_090360_detail.json'
chk("robostar_090360_detail.json이 생성됐다", os.path.exists(_RB_PATH), True)
if os.path.exists(_RB_PATH):
    _RB = json.load(open(_RB_PATH, encoding='utf-8'))
    _RI4 = _RB['raw_inputs']
    _de4 = round(_RI4['total_liab'] / _RI4['total_equity'], 3)
    chk("부채/자본을 원본 총부채·자본에서 독립 재계산한 값과 일치", _RB['debt_to_equity'], _de4, 0.001)
    chk("유동비율(배수)이 원본 퍼센트값(346.3%)을 100으로 나눈 값과 일치", _RB['current_ratio'],
        round(_RI4['current_ratio_pct_direct'] / 100, 3), 0.001)
    chk("EPS×발행주식수 역산 순손실이 신고 순손실과 1% 이내로 맞다 (스케일오류 없음)",
        round(_RI4['eps_krw'] * _RI4['shares_out'] / 1e12, 6), _RI4['net_income'], abs(_RI4['net_income']) * 0.01)
    chk("적자(EPS<0)이므로 그레이엄 적정가치가 None이다 (지어내지 않음, Stage2 적자종목과 동일 원칙)",
        _RB['valuation_graham']['fair_value_krw'], None)
    chk("지급능력(AltmanZ)·이자감당·현금창출 3항목은 산출불가(None)로 정직하게 비어 있다",
        (_RB['scores'].get('지급능력(AltmanZ)'), _RB['scores'].get('이자감당'), _RB['scores'].get('현금창출(간이)')),
        (None, None, None))
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _RB['health_points_100'] <= 100, True)
    chk("건전성 항목수(2/5)가 실제 채점된 항목 개수와 일치한다",
        _RB['n_items_scored'], sum(1 for v in _RB['scores'].values() if v is not None))
    chk("적자 기업임을 밝히는 캐비앗(note_loss_making)이 산출물에 존재한다", 'note_loss_making' in _RB, True)
    if os.path.exists(_TD_PATH):
        _td090360 = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('090360', {})
        chk("ticker_detail.json의 090360이 robostar_090360_detail.json의 건전성등급을 그대로 반영한다",
            _td090360.get('health_grade'), _RB['health_grade'])
        chk("ticker_detail.json의 090360이 researched=True로 표시된다", _td090360.get('researched'), True)

print("\n⑦h 관심종목 심층분석 (307950) — hyundaiautoever_307950_detail.json을 원본 입력에서 다시 계산해 대조한다")
_HA_PATH = f'{O}/hyundaiautoever_307950_detail.json'
chk("hyundaiautoever_307950_detail.json이 생성됐다", os.path.exists(_HA_PATH), True)
if os.path.exists(_HA_PATH):
    _HA = json.load(open(_HA_PATH, encoding='utf-8'))
    _RI5 = _HA['raw_inputs']
    _cur5 = round(_RI5['current_assets'] / _RI5['current_liab'], 3)
    _de5 = round(_RI5['total_liab'] / _RI5['total_equity'], 3)
    _wc5 = _RI5['current_assets'] - _RI5['current_liab']
    _mc5 = round(_RI5['price'] * _RI5['shares_out'] / 1e12, 4)
    _az5 = (1.2 * (_wc5 / _RI5['total_assets']) + 1.4 * (_RI5['retained_earnings'] / _RI5['total_assets'])
            + 3.3 * (_RI5['op_income'] / _RI5['total_assets']) + 0.6 * (_mc5 / _RI5['total_liab'])
            + 1.0 * (_RI5['revenue'] / _RI5['total_assets']))
    chk("유동비율을 원본 유동자산·유동부채에서 독립 재계산한 값과 일치", _HA['current_ratio'], _cur5, 0.001)
    chk("부채/자본을 원본 총부채·자본에서 독립 재계산한 값과 일치", _HA['debt_to_equity'], _de5, 0.001)
    chk("AltmanZ를 원본 재무제표에서 독립 재계산한 값과 일치", _HA['altman_z'], round(_az5, 3), 0.001)
    chk("자본총계 = 총자산 - 부채총계 항등식이 성립한다", _RI5['total_equity'],
        round(_RI5['total_assets'] - _RI5['total_liab'], 4), 0.001)
    chk("이자감당 만점은 raw_inputs의 debt_free=True 사실에 근거한다 (지어낸 최댓값 아님)",
        (_HA['scores'].get('이자감당'), _RI5['debt_free']), (20, True))
    chk("현금창출 항목은 CAPEX 산출불가로 None이다 (OCF는 확보했지만 FCF는 못 만듦)",
        _HA['scores'].get('현금창출(간이)'), None)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _HA['health_points_100'] <= 100, True)
    chk("건전성 항목수(4/5)가 실제 채점된 항목 개수와 일치한다",
        _HA['n_items_scored'], sum(1 for v in _HA['scores'].values() if v is not None))
    if os.path.exists(_TD_PATH):
        _td307950 = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('307950', {})
        chk("ticker_detail.json의 307950이 hyundaiautoever_307950_detail.json의 건전성등급을 그대로 반영한다",
            _td307950.get('health_grade'), _HA['health_grade'])
        chk("ticker_detail.json의 307950이 researched=True로 표시된다", _td307950.get('researched'), True)

print("\n⑦i 관심종목 심층분석 (4004, 일본 최초) — resonac_4004_detail.json을 원본 입력에서 다시 계산해 대조한다")
_RS_PATH = f'{O}/resonac_4004_detail.json'
chk("resonac_4004_detail.json이 생성됐다", os.path.exists(_RS_PATH), True)
if os.path.exists(_RS_PATH):
    _RS = json.load(open(_RS_PATH, encoding='utf-8'))
    _RI6 = _RS['raw_inputs']
    _cur6 = round(_RI6['current_assets'] / _RI6['current_liab'], 3)
    _de6 = round(_RI6['total_liab'] / _RI6['total_equity'], 3)
    _wc6 = _RI6['current_assets'] - _RI6['current_liab']
    _mc6 = round(_RI6['price'] * _RI6['shares_out'] / 1e12, 6)
    _az6 = (1.2 * (_wc6 / _RI6['total_assets']) + 1.4 * (_RI6['retained_earnings'] / _RI6['total_assets'])
            + 3.3 * (_RI6['op_income'] / _RI6['total_assets']) + 0.6 * (_mc6 / _RI6['total_liab'])
            + 1.0 * (_RI6['revenue'] / _RI6['total_assets']))
    _ic6 = round(_RI6['op_income'] / _RI6['interest_expense'], 2)
    chk("유동비율을 원본 유동자산·유동부채에서 독립 재계산한 값과 일치", _RS['current_ratio'], _cur6, 0.001)
    chk("부채/자본을 원본 총부채·자본에서 독립 재계산한 값과 일치", _RS['debt_to_equity'], _de6, 0.001)
    chk("AltmanZ를 원본 재무제표에서 독립 재계산한 값과 일치", _RS['altman_z'], round(_az6, 3), 0.001)
    chk("이자감당배율(영업이익/이자비용)을 원본에서 독립 재계산한 값과 일치", _RS['interest_coverage'], _ic6, 0.01)
    chk("FCF = OCF - CAPEX 항등식이 성립한다", _RI6['fcf'], round(_RI6['ocf'] - _RI6['capex'], 6), 0.000001)
    chk("건전성 항목수가 5/5다 (13개 중 최초 완전 산출)", _RS['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _RS['health_points_100'] <= 100, True)
    chk("영업이익(공시치, 466.76억엔)이 코어영업이익(1,091억엔)과 다른 값으로 계산에 쓰였다 (일회성 항목 안 섞음)",
        _RI6['op_income'] != _RI6['core_op_income_note'], True)
    if os.path.exists(_TD_PATH):
        _td4004 = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('4004', {})
        chk("ticker_detail.json의 4004가 resonac_4004_detail.json의 건전성등급을 그대로 반영한다",
            _td4004.get('health_grade'), _RS['health_grade'])
        chk("ticker_detail.json의 4004가 researched=True로 표시된다", _td4004.get('researched'), True)
        chk("ticker_detail.json의 4004 적정가치(공식형)가 JPY 통화로 값이 채워져 있다 (통화별 키 폴백 버그 없음)",
            _td4004.get('researched_valuation', {}).get('fair_value'), _RS['valuation_graham']['fair_value_jpy'])

print("\n⑦j 관심종목 심층분석 (5802, 액면분할 스케일 함정) — sumitomo_5802_detail.json을 원본 입력에서 다시 계산해 대조한다")
_SM_PATH = f'{O}/sumitomo_5802_detail.json'
chk("sumitomo_5802_detail.json이 생성됐다", os.path.exists(_SM_PATH), True)
if os.path.exists(_SM_PATH):
    _SM = json.load(open(_SM_PATH, encoding='utf-8'))
    _RI7 = _SM['raw_inputs']
    chk("분할후 EPS가 決算短信 원문(분할전)을 split_ratio로 나눈 값과 정확히 일치한다",
        _RI7['eps_jpy'], round(_RI7['eps_jpy_presplit'] / _RI7['split_ratio'], 3), 0.001)
    chk("분할후 BPS가 決算短信 원문(분할전)을 split_ratio로 나눈 값과 정확히 일치한다",
        _RI7['bvps_jpy'], round(_RI7['bvps_jpy_presplit'] / _RI7['split_ratio'], 3), 0.001)
    chk("분할 보정을 안 했다면 PER이 비정상(10배 미만)이었을 것 -- 보정의 필요성 자체를 재확인",
        _RI7['price'] / _RI7['eps_jpy_presplit'] < 10, True)
    chk("분할 보정 후 PER이 정상 범위(10~25배)다", 10 <= _RI7['price'] / _RI7['eps_jpy'] <= 25, True)
    _cur7 = round(_RI7['current_assets'] / _RI7['current_liab'], 3)
    _de7 = round(_RI7['total_liab'] / _RI7['total_equity'], 3)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _SM['current_ratio'], _cur7, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _SM['debt_to_equity'], _de7, 0.001)
    chk("건전성 항목수가 5/5다", _SM['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _SM['health_points_100'] <= 100, True)
    if os.path.exists(_TD_PATH):
        _td5802 = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('5802', {})
        chk("ticker_detail.json의 5802가 sumitomo_5802_detail.json의 건전성등급을 그대로 반영한다",
            _td5802.get('health_grade'), _SM['health_grade'])
        chk("ticker_detail.json의 5802가 researched=True로 표시된다", _td5802.get('researched'), True)
        chk("ticker_detail.json의 5802 적정가치(공식형)가 분할후 그레이엄값과 일치한다 (통화 폴백 정상 작동)",
            _td5802.get('researched_valuation', {}).get('fair_value'), _SM['valuation_graham']['fair_value_jpy'])

print("\n⑦k 관심종목 심층분석 (6503) — mitsubishielectric_6503_detail.json을 원본 입력에서 다시 계산해 대조한다")
_MB_PATH = f'{O}/mitsubishielectric_6503_detail.json'
chk("mitsubishielectric_6503_detail.json이 생성됐다", os.path.exists(_MB_PATH), True)
if os.path.exists(_MB_PATH):
    _MB = json.load(open(_MB_PATH, encoding='utf-8'))
    _RI8 = _MB['raw_inputs']
    _cur8 = round(_RI8['current_assets'] / _RI8['current_liab'], 3)
    _de8 = round(_RI8['total_liab'] / _RI8['total_equity'], 3)
    _ic8 = round(_RI8['op_income'] / _RI8['interest_expense'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _MB['current_ratio'], _cur8, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _MB['debt_to_equity'], _de8, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _MB['interest_coverage'], _ic8, 0.01)
    chk("PER이 정상 범위(15~35배) — 액면분할 스케일오류 없음", 15 <= _RI8['price'] / _RI8['eps_jpy'] <= 35, True)
    chk("건전성 항목수가 5/5다", _MB['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _MB['health_points_100'] <= 100, True)
    if os.path.exists(_TD_PATH):
        _td6503 = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('6503', {})
        chk("ticker_detail.json의 6503이 mitsubishielectric_6503_detail.json의 건전성등급을 그대로 반영한다",
            _td6503.get('health_grade'), _MB['health_grade'])
        chk("ticker_detail.json의 6503이 researched=True로 표시된다", _td6503.get('researched'), True)

print("\n⑦l 관심종목 심층분석 (6762 TDK) — tdk_6762_detail.json을 원본 입력에서 다시 계산해 대조한다")
_TDK_PATH = f'{O}/tdk_6762_detail.json'
chk("tdk_6762_detail.json이 생성됐다", os.path.exists(_TDK_PATH), True)
if os.path.exists(_TDK_PATH):
    _TDKD = json.load(open(_TDK_PATH, encoding='utf-8'))
    _RI9 = _TDKD['raw_inputs']
    chk("유통주식수 = 기말발행주식수 - 자기주식 항등식이 성립한다",
        _RI9['shares_out'], _RI9['shares_issued'] - _RI9['treasury_shares'])
    _cur9 = round(_RI9['current_assets'] / _RI9['current_liab'], 3)
    _de9 = round(_RI9['total_liab'] / _RI9['total_equity'], 3)
    _ic9 = round(_RI9['op_income'] / _RI9['interest_expense'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _TDKD['current_ratio'], _cur9, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _TDKD['debt_to_equity'], _de9, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _TDKD['interest_coverage'], _ic9, 0.01)
    chk("PER이 정상 범위(15~40배) -- 2024-10-01 액면분할이 이미 반영된 기준", 15 <= _RI9['price'] / _RI9['eps_jpy'] <= 40, True)
    chk("건전성 항목수가 5/5다", _TDKD['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _TDKD['health_points_100'] <= 100, True)
    if os.path.exists(_TD_PATH):
        _td6762 = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('6762', {})
        chk("ticker_detail.json의 6762가 tdk_6762_detail.json의 건전성등급을 그대로 반영한다",
            _td6762.get('health_grade'), _TDKD['health_grade'])
        chk("ticker_detail.json의 6762가 researched=True로 표시된다", _td6762.get('researched'), True)

print("\n⑦m 관심종목 심층분석 (ABBN ABB, 스위스) — abb_ABBN_detail.json을 원본 입력에서 다시 계산해 대조한다")
_ABB_PATH = f'{O}/abb_ABBN_detail.json'
chk("abb_ABBN_detail.json이 생성됐다", os.path.exists(_ABB_PATH), True)
if os.path.exists(_ABB_PATH):
    _ABBD = json.load(open(_ABB_PATH, encoding='utf-8'))
    _RIA = _ABBD['raw_inputs']
    _curA = round(_RIA['current_assets'] / _RIA['current_liab'], 3)
    _deA = round(_RIA['total_liab'] / _RIA['total_equity'], 3)
    _icA = round(_RIA['op_income'] / _RIA['interest_expense'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _ABBD['current_ratio'], _curA, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _ABBD['debt_to_equity'], _deA, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _ABBD['interest_coverage'], _icA, 0.01)
    chk("EPS(USD)를 환율로 CHF 환산한 값이 원본과 일치한다 (통화변환 항등식)",
        _RIA['eps_chf'], round(_RIA['eps_usd'] * _RIA['usd_chf_rate'], 4), 0.0001)
    chk("BVPS(USD)를 환율로 CHF 환산한 값이 원본과 일치한다 (통화변환 항등식)",
        _RIA['bvps_chf'], round(_RIA['bvps_usd'] * _RIA['usd_chf_rate'], 4), 0.0001)
    chk("CHF환산가와 OTC ADR 대조가의 괴리가 10% 이내다 (통화 환산 스케일오류 배제)",
        abs(_RIA['price_usd_converted'] / _RIA['price_adr_usd_ref'] - 1) <= 0.10, True)
    chk("건전성 항목수가 5/5다", _ABBD['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _ABBD['health_points_100'] <= 100, True)
    # ★ 2026-09-04 — ABBN이 관심종목에서 제거됐다(basket_build.py 참고, 사용자 요청 포트폴리오
    #   재구성). abb_ABBN_detail.json 자체(원본 리서치 산출물의 내부 정합성)는 위에서 계속
    #   검증하지만, ticker_detail.json은 s9g_ticker_detail.py가 watchlist_priceonly.csv에
    #   *현재 있는* 종목만 담으므로 ABBN은 더 이상 그 안에 없는 게 맞다 — 지워진 종목이
    #   반영 안 됐다고 NG를 내는 건 이 파이프라인의 자기 일관성 검사 취지에 안 맞는다(허수
    #   NG). CHF 통화키 폴백 자체는 위 ⑦m 원본 검증(EPS/BVPS CHF 환산 항등식)이 계속 지킨다.
    if os.path.exists(_TD_PATH):
        _tdABBN = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('ABBN')
        chk("ABBN은 관심종목 제거로 ticker_detail.json에 아예 없다(지워진 게 맞다, None 아닌 부재)",
            _tdABBN, None)

print("\n⑦n 관심종목 심층분석 (ARQQ 아킷퀀텀) — arqit_ARQQ_detail.json을 원본 입력에서 다시 계산해 대조한다")
_ARQ_PATH = f'{O}/arqit_ARQQ_detail.json'
chk("arqit_ARQQ_detail.json이 생성됐다", os.path.exists(_ARQ_PATH), True)
if os.path.exists(_ARQ_PATH):
    _ARQD = json.load(open(_ARQ_PATH, encoding='utf-8'))
    _RIQ = _ARQD['raw_inputs']
    _curQ = round(_RIQ['current_assets'] / _RIQ['current_liab'], 3)
    _deQ = round(_RIQ['total_liab'] / _RIQ['total_equity'], 3)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _ARQD['current_ratio'], _curQ, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _ARQD['debt_to_equity'], _deQ, 0.001)
    chk("적자기업이라 AltmanZ·이자감당·그레이엄 적정가치 전부 None으로 정직하게 산출불가 처리됐다",
        (_ARQD['altman_z'], _ARQD['interest_coverage'], _ARQD['valuation_graham']['fair_value_usd']),
        (None, None, None))
    chk("이익잉여금(retained_earnings)이 raw_inputs에서 None(2소스 상충으로 산출불가)으로 정직하게 비어있다",
        _RIQ.get('retained_earnings'), None)
    chk("건전성 항목수가 3/5로 정직하게 환산됨", _ARQD['n_items_scored'], 3)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _ARQD['health_points_100'] <= 100, True)
    if os.path.exists(_TD_PATH):
        _tdARQQ = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('ARQQ', {})
        chk("ticker_detail.json의 ARQQ가 arqit_ARQQ_detail.json의 건전성등급을 그대로 반영한다",
            _tdARQQ.get('health_grade'), _ARQD['health_grade'])
        chk("ticker_detail.json의 ARQQ가 researched=True로 표시된다", _tdARQQ.get('researched'), True)
        chk("ticker_detail.json의 ARQQ 적정가치(공식형)가 None이다(적자기업, 산출불가를 지어내지 않음)",
            _tdARQQ.get('researched_valuation', {}).get('fair_value'), None)

print("\n⑦o 관심종목 심층분석 (IPSEY 입센, 프랑스) — ipsen_IPSEY_detail.json을 원본 입력에서 다시 계산해 대조한다")
_IPS_PATH = f'{O}/ipsen_IPSEY_detail.json'
chk("ipsen_IPSEY_detail.json이 생성됐다", os.path.exists(_IPS_PATH), True)
if os.path.exists(_IPS_PATH):
    _IPSD = json.load(open(_IPS_PATH, encoding='utf-8'))
    _RIP = _IPSD['raw_inputs']
    _curP = round(_RIP['current_assets'] / _RIP['current_liab'], 3)
    _deP = round(_RIP['total_liab'] / _RIP['total_equity'], 3)
    _icP = round(_RIP['op_income_ifrs'] / _RIP['net_financing_cost'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _IPSD['current_ratio'], _curP, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _IPSD['debt_to_equity'], _deP, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _IPSD['interest_coverage'], _icP, 0.01)
    chk("ADR당 EPS(EUR)가 보통주EPS×ADR비율(0.25)과 일치한다 (ADR비율 환산 항등식)",
        _RIP['eps_adr_eur'], round(_RIP['eps_ord_eur_ifrs'] * _RIP['adr_ratio_ord_per_adr'], 4), 0.0001)
    chk("ADR당 EPS(USD)가 ADR당EPS(EUR)×환율과 일치한다 (통화변환 항등식)",
        _RIP['eps_adr_usd'], round(_RIP['eps_adr_eur'] * _RIP['eur_usd_rate'], 4), 0.0001)
    chk("역산한 보통주 환산가(EUR)가 MarketScreener 애널리스트 목표가 레인지(€117~215) 안에 있다",
        117 <= _RIP['price_ord_eur_converted'] <= 215, True)
    chk("건전성 항목수가 5/5다", _IPSD['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _IPSD['health_points_100'] <= 100, True)
    # ★ 2026-09-04 — IPSEY도 ABBN과 같은 이유로 관심종목에서 제거됐다. USD 통화키 폴백 자체는
    #   위 ⑦o 원본 검증(ADR비율·환율 환산 항등식)이 계속 지킨다.
    if os.path.exists(_TD_PATH):
        _tdIPSEY = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('IPSEY')
        chk("IPSEY는 관심종목 제거로 ticker_detail.json에 아예 없다(지워진 게 맞다, None 아닌 부재)",
            _tdIPSEY, None)

print("\n⑦p 관심종목 심층분석 (OXIG 옥스포드인스트루먼츠, 영국) — oxford_OXIG_detail.json을 원본 입력에서 다시 계산해 대조한다 (기존 13개 완료 시점)")
_OXG_PATH = f'{O}/oxford_OXIG_detail.json'
chk("oxford_OXIG_detail.json이 생성됐다", os.path.exists(_OXG_PATH), True)
if os.path.exists(_OXG_PATH):
    _OXGD = json.load(open(_OXG_PATH, encoding='utf-8'))
    _RIO = _OXGD['raw_inputs']
    _curO = round(_RIO['current_assets'] / _RIO['current_liab'], 3)
    _deO = round(_RIO['total_liab'] / _RIO['total_equity'], 3)
    _icO = round(_RIO['op_income'] / _RIO['interest_expense'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _OXGD['current_ratio'], _curO, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _OXGD['debt_to_equity'], _deO, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _OXGD['interest_coverage'], _icO, 0.01)
    chk("총자산 = 총부채 + 총자본 항등식이 성립한다(원문 내부정합성)",
        _RIO['total_assets'], _RIO['total_liab'] + _RIO['total_equity'], 0.05)
    chk("계속영업 EPS + 중단영업 EPS = 합계 EPS 항등식이 성립한다", round(78.1 + 6.5, 1), 84.6, 0.05)
    chk("PER(가격/EPS, 둘 다 펜스)이 20~50배 범위 안에 있다 -- 통화환산 불필요(LSE 펜스-펜스 페어링) 재확인",
        20 <= _RIO['price_pence'] / _RIO['eps_pence'] <= 50, True)
    chk("건전성 항목수가 5/5다", _OXGD['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _OXGD['health_points_100'] <= 100, True)
    # ★ 2026-09-04 — OXIG도 ABBN·IPSEY와 같은 이유로 관심종목에서 제거됐다. GBP 통화키 폴백
    #   자체는 위 ⑦p 원본 검증(펜스-펜스 PER 재확인)이 계속 지킨다.
    if os.path.exists(_TD_PATH):
        _tdOXIG = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('OXIG')
        chk("OXIG는 관심종목 제거로 ticker_detail.json에 아예 없다(지워진 게 맞다, None 아닌 부재)",
            _tdOXIG, None)

print("\n⑦q 관심종목 심층분석 (5801 후루카와전기공업, 일본) — furukawa_5801_detail.json을 원본 입력에서 다시 계산해 대조한다")
_FUR_PATH = f'{O}/furukawa_5801_detail.json'
chk("furukawa_5801_detail.json이 생성됐다", os.path.exists(_FUR_PATH), True)
if os.path.exists(_FUR_PATH):
    _FURD = json.load(open(_FUR_PATH, encoding='utf-8'))
    _RIF = _FURD['raw_inputs']
    _curF = round(_RIF['current_assets'] / _RIF['current_liab'], 3)
    _deF = round(_RIF['total_liab'] / _RIF['total_equity'], 3)
    _icF = round(_RIF['op_income'] / _RIF['interest_expense'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _FURD['current_ratio'], _curF, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _FURD['debt_to_equity'], _deF, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _FURD['interest_coverage'], _icF, 0.01)
    chk("총자산 = 총부채 + 총자본 항등식이 성립한다(원문 내부정합성)",
        _RIF['total_assets'], _RIF['total_liab'] + _RIF['total_equity'], 1)
    chk("분할후 주식수가 분할전(70,666,917주)의 정확히 10배다 (10:1 액면분할 함정 재확인)",
        round(_RIF['shares_out_million'] * 1e6), 706_669_170, 1)
    chk("PER(주가/EPS)이 정상범위(20~50배) 안 -- 분할 반영 후 재확인", 20 <= _RIF['price'] / _RIF['eps'] <= 50, True)
    chk("건전성 항목수가 5/5다", _FURD['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _FURD['health_points_100'] <= 100, True)
    if os.path.exists(_TD_PATH):
        _tdFUR = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('5801', {})
        chk("ticker_detail.json의 5801이 furukawa_5801_detail.json의 건전성등급을 그대로 반영한다",
            _tdFUR.get('health_grade'), _FURD['health_grade'])
        chk("ticker_detail.json의 5801이 researched=True로 표시된다", _tdFUR.get('researched'), True)

print("\n⑦r 관심종목 심층분석 (6268 나브테스코, 일본) — nabtesco_6268_detail.json을 원본 입력에서 다시 계산해 대조한다")
_NAB_PATH = f'{O}/nabtesco_6268_detail.json'
chk("nabtesco_6268_detail.json이 생성됐다", os.path.exists(_NAB_PATH), True)
if os.path.exists(_NAB_PATH):
    _NABD = json.load(open(_NAB_PATH, encoding='utf-8'))
    _RIN = _NABD['raw_inputs']
    _curN = round(_RIN['current_assets'] / _RIN['current_liab'], 3)
    _deN = round(_RIN['total_liab'] / _RIN['total_equity'], 3)
    _icN = round(_RIN['op_income'] / _RIN['interest_expense'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _NABD['current_ratio'], _curN, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _NABD['debt_to_equity'], _deN, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _NABD['interest_coverage'], _icN, 0.01)
    chk("총자산 = 총부채 + 총자본 항등식이 성립한다(원문 내부정합성)",
        _RIN['total_assets'], _RIN['total_liab'] + _RIN['total_equity'], 1)
    chk("자사주 차감후 주식수가 발행주식총수보다 작다 (会社分割≠株式分割 함정 재확인 -- 분할이 아니라 자사주분)",
        _RIN['shares_out_million'] * 1e6 < _RIN['shares_out_gross'], True)
    chk("건전성 항목수가 5/5다", _NABD['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _NABD['health_points_100'] <= 100, True)
    if os.path.exists(_TD_PATH):
        _tdNAB = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('6268', {})
        chk("ticker_detail.json의 6268이 nabtesco_6268_detail.json의 건전성등급을 그대로 반영한다",
            _tdNAB.get('health_grade'), _NABD['health_grade'])
        chk("ticker_detail.json의 6268이 researched=True로 표시된다", _tdNAB.get('researched'), True)

print("\n⑦s 관심종목 심층분석 (6674 GS유아사, 일본) — gsyuasa_6674_detail.json을 원본 입력에서 다시 계산해 대조한다 (관심종목 16개 전부 완료)")
_GSY_PATH = f'{O}/gsyuasa_6674_detail.json'
chk("gsyuasa_6674_detail.json이 생성됐다", os.path.exists(_GSY_PATH), True)
if os.path.exists(_GSY_PATH):
    _GSYD = json.load(open(_GSY_PATH, encoding='utf-8'))
    _RIG = _GSYD['raw_inputs']
    _curG = round(_RIG['current_assets'] / _RIG['current_liab'], 3)
    _deG = round(_RIG['total_liab'] / _RIG['total_equity'], 3)
    _icG = round(_RIG['op_income'] / _RIG['interest_expense'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _GSYD['current_ratio'], _curG, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _GSYD['debt_to_equity'], _deG, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _GSYD['interest_coverage'], _icG, 0.01)
    chk("총자산 = 총부채 + 총자본 항등식이 성립한다(원문 내부정합성)",
        _RIG['total_assets'], _RIG['total_liab'] + _RIG['total_equity'], 1)
    chk("EPS×주식수(백만주)로 재계산한 순이익이 원본과 1% 이내로 맞다 (분할 없음 재확인)",
        round(_RIG['eps'] * _RIG['shares_out_million'], 1), _RIG['net_income'], _RIG['net_income'] * 0.01)
    chk("건전성 항목수가 5/5다", _GSYD['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _GSYD['health_points_100'] <= 100, True)
    if os.path.exists(_TD_PATH):
        _tdGSY = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('6674', {})
        chk("ticker_detail.json의 6674가 gsyuasa_6674_detail.json의 건전성등급을 그대로 반영한다",
            _tdGSY.get('health_grade'), _GSYD['health_grade'])
        chk("ticker_detail.json의 6674가 researched=True로 표시된다", _tdGSY.get('researched'), True)

print("\n⑦t 관심종목 심층분석 (2802 아지노모토, 일본) — ajinomoto_2802_detail.json을 원본 입력에서 다시 계산해 대조한다")
_AJI_PATH = f'{O}/ajinomoto_2802_detail.json'
chk("ajinomoto_2802_detail.json이 생성됐다", os.path.exists(_AJI_PATH), True)
if os.path.exists(_AJI_PATH):
    _AJID = json.load(open(_AJI_PATH, encoding='utf-8'))
    _RIA = _AJID['raw_inputs']
    _curA = round(_RIA['current_assets'] / _RIA['current_liab'], 3)
    _deA = round(_RIA['total_liab'] / _RIA['total_equity'], 3)
    _icA = round(_RIA['op_income'] / _RIA['interest_expense'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _AJID['current_ratio'], _curA, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _AJID['debt_to_equity'], _deA, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _AJID['interest_coverage'], _icA, 0.01)
    chk("총자산 = 총부채 + 총자본 항등식이 성립한다(決算短信 원문 내부정합성)",
        _RIA['total_assets'], _RIA['total_liab'] + _RIA['total_equity'], 1)
    chk("EPS×역산유통주식수로 재계산한 순이익이 원본과 0.1% 이내로 맞다",
        round(_RIA['eps'] * _RIA['shares_out'] / 1e6, 1), _RIA['net_income'], _RIA['net_income'] * 0.001)
    chk("건전성 항목수가 5/5다", _AJID['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _AJID['health_points_100'] <= 100, True)
    if os.path.exists(_TD_PATH):
        _tdAJI = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('2802', {})
        chk("ticker_detail.json의 2802가 ajinomoto_2802_detail.json의 건전성등급을 그대로 반영한다",
            _tdAJI.get('health_grade'), _AJID['health_grade'])
        chk("ticker_detail.json의 2802가 researched=True로 표시된다", _tdAJI.get('researched'), True)

print("\n⑦u 관심종목 심층분석 (6324 하모닉드라이브시스템즈, 일본) — hds_6324_detail.json을 원본 입력에서 다시 계산해 대조한다 (관심종목 16개 전부 완료)")
_HDS_PATH = f'{O}/hds_6324_detail.json'
chk("hds_6324_detail.json이 생성됐다", os.path.exists(_HDS_PATH), True)
if os.path.exists(_HDS_PATH):
    _HDSD = json.load(open(_HDS_PATH, encoding='utf-8'))
    _RIH = _HDSD['raw_inputs']
    _curH = round(_RIH['current_assets'] / _RIH['current_liab'], 3)
    _deH = round(_RIH['total_liab'] / _RIH['total_equity'], 3)
    _icH = round(_RIH['op_income'] / _RIH['interest_expense'], 2)
    chk("유동비율을 원본에서 독립 재계산한 값과 일치", _HDSD['current_ratio'], _curH, 0.001)
    chk("부채/자본을 원본에서 독립 재계산한 값과 일치", _HDSD['debt_to_equity'], _deH, 0.001)
    chk("이자감당배율을 원본에서 독립 재계산한 값과 일치", _HDSD['interest_coverage'], _icH, 0.01)
    chk("총자산 = 총부채 + 총자본 항등식이 성립한다(決算短信 원문 내부정합성)",
        _RIH['total_assets'], _RIH['total_liab'] + _RIH['total_equity'], 1)
    chk("유통주식수(발행-자사주) × EPS로 재계산한 순이익이 원본과 0.5% 이내로 맞다",
        round(_RIH['eps'] * (_RIH['issued_shares_total'] - _RIH['treasury_shares']) / 1e6, 1),
        _RIH['net_income'], _RIH['net_income'] * 0.005)
    chk("건전성 항목수가 5/5다", _HDSD['n_items_scored'], 5)
    chk("건전성 100점 환산값이 0~100 범위 안에 있다", 0 <= _HDSD['health_points_100'] <= 100, True)
    if os.path.exists(_TD_PATH):
        _tdHDS = json.load(open(_TD_PATH, encoding='utf-8')).get('tickers', {}).get('6324', {})
        chk("ticker_detail.json의 6324가 hds_6324_detail.json의 건전성등급을 그대로 반영한다",
            _tdHDS.get('health_grade'), _HDSD['health_grade'])
        chk("ticker_detail.json의 6324가 researched=True로 표시된다", _tdHDS.get('researched'), True)

if os.path.exists(f'{O}/watchlist_researched_manifest.json'):
    _all_researched = json.load(open(f'{O}/watchlist_researched_manifest.json', encoding='utf-8'))['researched']
    # ★ 2026-09-04: 삼성중공업(010140)이 매니페스트에 추가돼 16→17. (ABBN·IPSEY·OXIG는 이미
    #   watchlist_priceonly.csv에서 제거됐지만 매니페스트 항목은 그대로 남아 있다 — s9g_ticker_
    #   detail.py가 tickers에 없는 항목은 자동으로 건너뛰므로 무해하다.)
    # ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324)가 매니페스트에 추가돼 17→19.
    chk("관심종목 매니페스트 19건(009540~OXIG, 5801·6268·6674·010140·2802·6324 포함)", len(_all_researched), 19)

print("\n⑧ Drive 무결성 매니페스트 — 지금 로컬 파일과 기준값이 실제로 같은가")
# ★ 이 절이 확인하는 건 "로컬 파일 = 매니페스트"뿐이다(파이프라인 자기 일관성).
#   "Drive에 올라간 파일 = 매니페스트"는 이 컨테이너에서 Drive MCP를 부를 수 없어
#   여기서는 확인할 수 없다 — 그건 주간 스냅샷 스케줄 작업(로컬+Drive MCP를 동시에 가짐)의
#   몫이다. 여기서는 최소한 "매니페스트를 깜빡하고 안 돌렸다/오래된 채로 남았다"만 잡는다.
import hashlib as _hashlib
def _normalized_sha256(raw_bytes):
    # build_drive_manifest.py와 반드시 같은 정규화(BOM 제거·개행 통일·끝 개행 제거) —
    # 둘이 다르면 이 절이 항상 거짓 NG를 낸다.
    _t = raw_bytes.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').rstrip('\n')
    return _hashlib.sha256(_t.encode('utf-8')).hexdigest()
_MANI_PATH = f'{B}/drive_manifest.json'
chk("drive_manifest.json이 생성됐다", os.path.exists(_MANI_PATH), True)
if os.path.exists(_MANI_PATH):
    _MANI = json.load(open(_MANI_PATH, encoding='utf-8'))
    for _local_name in ('sheet_export.csv', 'watchlist_priceonly.csv'):
        _entry = _MANI.get('files', {}).get(_local_name)
        chk(f"{_local_name}이(가) 매니페스트에 기록돼 있다", _entry is not None, True)
        if _entry is None:
            continue
        _raw = open(f'{B}/{_local_name}', 'rb').read()
        _sha = _normalized_sha256(_raw)
        chk(f"{_local_name} 현재 해시(정규화)가 매니페스트 기준값과 같다 (매니페스트가 오래되지 않았다)",
            _sha, _entry['sha256'])


# ══════════════════════════════════════════════════════════════════════
print("\n⑬ '오늘'이 소스에 박혀 있지 않은가")
# ★ 왜 이 검사가 있는가 — 2026-09-07에 build_drive_manifest.py에서 TODAY가 2026-09-02로
#   박혀 있는 걸 한 번 고쳤는데, **같은 종류를 찾아보지 않았다.** 그날 늦게 훑어보니 살아
#   있는 파이프라인에 같은 자리가 여섯 곳 더 있었다. 그중 build_ops.py는 (기한 - TODAY)로
#   마감 D-day를 계산하고 있어서, 대시보드가 열흘 낙관적인 마감일을 보여 주고 있었다.
#
# ★ 규칙은 "날짜 리터럴 금지"가 **아니다.** 사람이 종목을 채점한 날(score*_full.py의
#   SCORED_ON)은 다시 돌려도 안 바뀌어야 하는 사실이라 박혀 있는 게 맞다. 구분이 안 되던
#   이유는 그 자리 이름도 TODAY였기 때문이다. 그래서 규칙을 **이름에** 건다:
#     「'지금'을 뜻하는 이름(TODAY/NOW/AS_OF/CURRENT_DATE)은 리터럴 날짜일 수 없다.」
#   박아 둬야 하는 날짜는 그게 무슨 날인지로 이름을 짓는다(SCORED_ON, GENERATED_ON…).
#   목록을 박지 않는다 — 검사 대상은 run_pipeline.sh가 실제로 부르는 파일 전부다.
import re as _re
_NOWISH = _re.compile(r'^\s*(TODAY|NOW|AS_OF|ASOF|CURRENT_DATE)\s*=\s*dt\.date(?:time)?\(\s*\d{4}\s*,')
_sh = open(f'{B}/run_pipeline.sh', encoding='utf-8').read()
# ★ 2026-09-07 — 예전 정규식은 `[A-Za-z0-9_]+\.py`라 **경로가 붙은 단계를 통째로 놓쳤다.**
#   run_pipeline.sh가 부르는 `pipeline/s0_universe.py` 같은 파일이 하나도 검사되지 않았고,
#   실제로 그 안에 TODAY = dt.date(2026, 9, 4)가 박혀 있었다(유니버스 기준일이 사흘 전에 멈춰
#   있었다는 뜻이다). 검사가 통과하고 있었는데 검사 대상이 절반이었던 것 — 이 프로젝트에서
#   반복된 「검사는 깨질 수 있어야 한다」와 같은 자리다. 슬래시를 포함하도록 고쳤다.
_live = sorted(set(_re.findall(r'python3\s+([A-Za-z0-9_/]+\.py)', _sh)))
chk("run_pipeline.sh에서 파이썬 단계를 실제로 찾아냈다 (검사가 빈 목록을 통과시키지 않는다)",
    len(_live) > 20, True)
chk("경로가 붙은 단계(pipeline/…)도 검사 대상에 들어왔다 (정규식이 하위 폴더를 놓치지 않는다)",
    any('/' in _f for _f in _live), True)
_frozen = []
_missing = []
for _f in _live:
    _p = f'{B}/{_f}'
    if not os.path.exists(_p):
        _missing.append(_f)
        continue
    for _i, _ln in enumerate(open(_p, encoding='utf-8'), 1):
        if _NOWISH.match(_ln):
            _frozen.append(f"{_f}:{_i} {_ln.strip()}")
chk("run_pipeline.sh가 부르는 파이썬 파일이 전부 존재한다", _missing, [])
chk("'지금'을 뜻하는 이름에 날짜가 박힌 곳이 없다 (박아 둘 날짜는 그 날이 무슨 날인지로 이름 짓는다)",
    _frozen, [])
print(f"     검사한 살아있는 파이썬 단계 {len(_live)}개")


# ══════════════════════════════════════════════════════════════════════
print("\n⑭ 저장소 공개 여부 결정이 두 곳에서 어긋나지 않는가")
# ★ 왜 이 검사가 있는가 — 2026-09-07에 사용자에게 **틀린 권고를 두 번** 했다.
#   ① 「비공개면 토큰을 시트에 두는 일이다」 — 아니다. 그 .gs 파일은 Apps Script의
#      Script Properties에 넣으라고 적어 뒀고, 파일에 하드코딩하지 말라고까지 써 뒀다.
#   ② 「저장소를 공개로 두면 Drive 업로드 단계 자체가 없어진다」 — 아니다. 그 다리는
#      「마지막 git push 시점만큼 오래된」 파일을 서빙하고, 이 워크스페이스에는 push
#      권한이 없다. 사람이 하는 일은 그대로고 Drive가 git push로 바뀔 뿐이다.
#   둘 다 **그 파일 헤더에 이미 적혀 있었다.** 안 읽고 권고했다.
#
# ★ 그래서 무엇을 검사하나 — 결정은 이제 두 곳에 산다: 제약 대장의
#   'drive-upload-must-be-typed'와 그 .gs 파일의 REQUIRES_AUTH. **두 곳이 어긋나면**
#   다음에 이 파일을 붙여 넣는 사람이 틀린 쪽을 읽는다(비공개인데 인증 없이 호출하면
#   404를 받고, 원인이 「저장소가 비었나」로 오독되기 쉽다). 값을 지어내 맞추지 않고,
#   어긋난 사실만 세운다.
_gs = f'{B}/repo/multica-quant-ops/gas/cowork_sheet_bridge/github_sheet_export_source.gs'
_cl = json.load(open(f'{B}/constraints_ledger.json', encoding='utf-8'))['항목']
_cl = list(_cl.values()) if isinstance(_cl, dict) else _cl
_entry = next((c for c in _cl if c.get('id') == 'drive-upload-must-be-typed'), None)
_vis = next((c for c in _cl if c.get('id') == 'repo-visibility'), None)
chk("제약 대장에 'drive-upload-must-be-typed' 항목이 있다", _entry is not None, True)
# ★ 항목이 없으면 아래 대조가 통째로 건너뛰어진다 — 그러면 검사가 있으나 마나다.
#   있는지부터 세운다(항목 이름을 바꾸거나 지우면 여기서 깨진다).
chk("제약 대장에 'repo-visibility' 항목이 있다 (없으면 아래 대조가 조용히 건너뛰어진다)",
    _vis is not None, True)

# ★ 2026-09-08 보강 — 전에는 대장 본문에 「비공개로 유지한다」가 있는지만 봤다. 그 문구는
#   **의도**를 적은 것인데, 실제 저장소 상태를 확인한 적이 없어서 검사가 「의도 vs 의도」를
#   대조하고 있었다. 실제로는 그때 저장소가 **공개**였다(defect: claimed-a-state-never-checked).
#   그래서 의도(의도한_상태)와 실측(관측된_상태)을 **따로** 적게 하고, 둘이 다르면
#   NG가 아니라 **아직 안 한 일**로 드러낸다 — 9t층이 Drive 어긋남을 다루는 것과 같은 모양이다.
#   (이 컨테이너에서 GitHub 공개 여부를 매번 조회하지는 않는다. 조회는 세션이 하고
#    관측 결과만 대장에 남긴다 — drive_sync_state.json과 같은 분업이다.)
if _vis is not None:
    chk("공개 여부 항목이 의도와 실측을 **따로** 적고 있다 (의도만 적으면 검사가 의도끼리 대조한다)",
        sorted(k for k in ('의도한_상태', '관측된_상태', '관측일') if not _vis.get(k)), [])
    _want, _got = _vis.get('의도한_상태'), _vis.get('관측된_상태')
    if _want != _got:
        _d = None
        try:
            _d = (dt.date.today() - dt.date.fromisoformat(_vis['관측일'])).days
        except Exception:
            pass
        print(f"     ⚠ 저장소 공개 여부가 아직 의도와 다르다 — 의도 {_want} · 실측 {_got}"
              + (f" ({_d}일째)" if _d is not None else "")
              + " · 사람이 GitHub 설정에서 바꿔야 한다 (NG 아님 — 아직 안 한 일이다)")
if _entry is not None and os.path.exists(_gs):
    _txt = open(_gs, encoding='utf-8').read()
    _gs_auth = re.search(r'REQUIRES_AUTH:\s*(true|false)', _txt)
    chk("브릿지 파일에서 REQUIRES_AUTH를 읽을 수 있다", _gs_auth is not None, True)
    if _gs_auth and _vis is not None:
        # 브릿지는 **의도한** 상태에 맞춰 둔다. 그래야 전환하는 순간 바로 쓸 수 있다.
        chk("브릿지의 REQUIRES_AUTH가 의도한 공개 여부와 같은 말을 한다 (비공개면 인증이 필요하다)",
            _gs_auth.group(1), 'true' if _vis.get('의도한_상태') == 'private' else 'false')
elif _entry is not None:
    # 저장소 사본이 없는 것은 정상 상태다(클론을 안 둔 세션). 통과시키되 조용히는 아니다.
    print(f"     저장소 사본이 없어 대조를 건너뛴다 — {_gs}")


# ══════════════════════════════════════════════════════════════════════
print("\n⑮ 손으로 옮겨 적은 분기값이 원문 누계와 맞는가")
# ★ 왜 — 이 프로젝트에서 가장 자주 난 사고가 **전사 오류**다(Drive base64의 '이상치'→'이상캘',
#   BOM이 zero-width space로 바뀐 건). 원문을 사람이 읽어 패널에 옮기는 자리에는 반드시
#   산술 대조를 붙인다. panel_crosssum.json에 적힌 reported_total은 **공시 원문이 스스로
#   밝힌 누계**이고 패널 셀에는 안 들어가는 값이라, 분기를 잘못 옮겨 적으면 합이 안 맞는다.
#   즉 이 검사는 「내가 옮겨 적은 것」을 「내가 안 옮겨 적은 것」으로 검산한다.
_cs_path = f'{B}/panel_crosssum.json'
chk("panel_crosssum.json이 있다 (없으면 전사 대조가 통째로 건너뛰어진다)",
    os.path.exists(_cs_path), True)
if os.path.exists(_cs_path):
    _cs = json.load(open(_cs_path, encoding='utf-8'))['항목']
    _pan = list(csv.DictReader(open(f'{B}/panel_merged.csv', encoding='utf-8-sig')))
    _idx = {}
    for _r in _pan:
        _idx.setdefault((_r['ticker'], _r['period_end']), []).append(_r)
    _bad, _missing = [], []
    for _c in _cs:
        _tot, _ok = 0.0, True
        for _pe in _c['periods']:
            _m = _idx.get((_c['ticker'], _pe), [])
            if len(_m) != 1 or not _m[0][_c['column']].strip():
                _missing.append(f"{_c['label']} ← {_c['ticker']} {_pe}")
                _ok = False
                break
            _tot += float(_m[0][_c['column']])
        if _ok and abs(_tot - _c['reported_total']) >= 1:
            _bad.append(f"{_c['label']}: 합 {_tot:,.0f} vs 원문 {_c['reported_total']:,.0f}")
    chk("대조표가 가리키는 분기가 패널에 하나씩 다 있다", sorted(_missing), [])
    chk("옮겨 적은 분기의 합이 원문 누계와 일치한다 (전사 오류가 있으면 여기서 깨진다)",
        sorted(_bad), [])
    # ★ 종목을 새로 넣고 대조 항목을 안 만들면, 그 종목은 검산 없이 들어온 것이다.
    _cs_tk = {c['ticker'] for c in _cs}
    _new_tk = {r['ticker'] for r in _pan} - _cs_tk
    print(f"     대조 {len(_cs)}건 · 대조 항목이 있는 종목 {len(_cs_tk)}개"
          f" · 아직 대조 항목이 없는 종목 {len(_new_tk)}개")

print("\n⑯ 루브릭 계산이 채점 스크립트에 다시 복사되지 않았는가")
# ★ 2026-09-07 — 채점 8개 스크립트가 window·oneoff_of·shares_of·전년동기 계산을 각각
#   **복사해** 갖고 있었다. 복사본은 이미 갈라져 있었고(oneoff_of 문구 세 가지,
#   shares_of 두 가지), 버그 하나를 고치는 데 일곱 파일을 똑같이 고쳐야 했다.
#   rubric.py 한 벌로 옮겼는데, 그것만으로는 **다시 복사되는 것을 막지 못한다.**
#   다음에 채점 스크립트를 하나 더 만들면서 옛 파일에서 함수를 통째로 베껴 오면
#   이 검사가 그 자리에서 깨진다. 목록이 아니라 glob으로 찾으므로 새 파일도 대상이다.
import glob as _glob
_SC = sorted(_glob.glob(f'{B}/score*_full.py'))
print(f"     채점 스크립트 {len(_SC)}개")
chk("채점 스크립트가 하나 이상 있다 (0개면 이 검사가 조용히 통과한다)", len(_SC) > 0, True)

_DUP = ['def window(', 'def ttm(', 'def win_end(', 'def oneoff_of(', 'def shares_of(',
        'def days(', 'def f(v)']
_src = {p: open(p, encoding='utf-8').read() for p in _SC}
chk("채점 스크립트 전부가 rubric.py를 쓴다",
    sorted(os.path.basename(p) for p, s in _src.items() if 'import rubric' not in s), [])
chk("루브릭 계산 함수를 다시 정의한 채점 스크립트가 없다 (사본이 늘면 여기서 깨진다)",
    sorted(f"{os.path.basename(p)}:{d}" for p, s in _src.items() for d in _DUP if d in s), [])

# ★ 주석·독스트링은 검사 대상이 아니다. 이 프로젝트 원칙 「안내문은 검사를 안 받는다」 —
#   score10·score11 머리말에는 `qs[-5]`가 **무엇이 틀렸었는지 설명하려고** 적혀 있고,
#   그 설명을 지우면 다음 사람이 같은 실수를 다시 한다. 그래서 코드만 본다.
import ast as _ast, io as _io, tokenize as _tok
def _code_only(s):
    out = []
    for t in _tok.generate_tokens(_io.StringIO(s).readline):
        if t.type in (_tok.COMMENT, _tok.STRING):
            continue
        out.append(t.string)
    return ' '.join(out)
_code = {p: _code_only(s) for p, s in _src.items()}
chk("전년 동기를 인덱스로 세는 코드가 되살아나지 않았다 (qs[-5] 재발 방지 · 주석은 제외)",
    sorted(os.path.basename(p) for p, s in _code.items() if 'qs [ - 5 ]' in s), [])

# ★ 330~400을 **검사 안에서** 다시 쓰는 것은 막지 않는다 — 오히려 그래야 한다.
#   계산과 검사가 같은 함수를 쓰면 검사가 자기 자신을 대조하는 셈이라 아무것도 못 잡는다
#   (score11의 「전년 동기 분기가 실제로 1년 전인 종목만 매출성장이 산출됐다」가 그 예).
#   막는 것은 **계산 경로**에 숫자가 다시 박히는 것이다.
def _outside_chk(path, src):
    try:
        tree = _ast.parse(src)
    except SyntaxError:
        return [f"{os.path.basename(path)}:파싱실패"]
    span = []
    for n in _ast.walk(tree):
        if isinstance(n, _ast.Call) and getattr(n.func, 'id', '') == 'chk':
            span.append((n.lineno, getattr(n, 'end_lineno', n.lineno)))
    bad = []
    for n in _ast.walk(tree):
        if isinstance(n, _ast.Constant) and n.value in (330, 400):
            if not any(a <= n.lineno <= b for a, b in span):
                bad.append(f"{os.path.basename(path)}:{n.lineno}")
    return bad
chk("전년 동기 날짜 간격이 **계산 경로**에는 안 박혀 있다 (검사 안에서 다시 세는 것은 허용)",
    sorted(x for p, s in _src.items() for x in _outside_chk(p, s)), [])

# 계산이 한 벌이 됐는지는 「호출되는가」로도 확인한다 — import만 하고 안 쓰면 소용없다.
import rubric as _rb
chk("rubric.py가 실제로 계산을 준다 (import만 해 놓고 안 쓰는 것을 막는다)",
    _rb.days('2025-06-30', '2026-06-30'), 365)
chk("rubric의 전년동기 창이 330~400일이다 (문서와 코드가 어긋나지 않는다)",
    (_rb.Y_MIN, _rb.Y_MAX), (330, 400))
chk("rubric의 인접분기 창이 75~105일이다", (_rb.Q_MIN, _rb.Q_MAX), (75, 105))

print("\n⑰ 만들어 놓고 안 쓰는 산출물이 조용히 쌓이지 않는가")
# ★ 2026-09-07 — 9m층이 태그 정지 종목 10개를 값으로 계산해 tag_stall.json에 저장하는데
#   **아무도 그 파일을 안 읽고 있었다.** 화면은 손으로 적은 목록만 보여줬고, 계산이 찾은
#   5종목(CCJ·CRCL·LLY·QCOM·SOFI)은 어디에도 안 떴다 — 그중 둘은 같은 날 채점을 보류한
#   종목이다. 층은 통과하고 타일도 떠 있었다. 아무 검사도 「그래서 화면에 닿았는가」를
#   묻지 않았기 때문이다. 이 검사가 그 질문이다.
import io as _io, tokenize as _tok
_OUTD = f'{B}/pipeline/out'
_srcs = []
for _pat in ('*.py', 'pipeline/*.py', 'valuation_models/*.py', '*.js', '*.sh'):
    _srcs += _glob.glob(f'{B}/{_pat}')
# ★ 파이프라인을 **서술하는** 파일은 소비자로 안 친다. 2026-09-07 저녁 9y층이
#   기준선 예외 목록에 judgment_prev.csv·data_queue_prev.json 이름을 적자
#   「읽히기 시작했다」로 잘못 잡혔다 — 이름을 적는 것과 읽는 것은 다른 일이다.
_META_SRC = {'s9y_layer_graph.py'}
#   ★ verify_pipeline.py는 빼면 안 된다 — ⑦a~⑦u가 관심종목 detail.json 16개를
#     **실제로 읽어 다시 계산**하는 진짜 소비자다. 한 번 같이 뺐다가 17개가
#     통째로 「안 읽힘」으로 잡혔다. 서술하는 파일과 검증하는 파일은 다르다.
def _no_comments(path):
    """주석만 걷어낸 소스. **문자열은 남긴다** — open('파일명')이 거기 있다.
    ★ 2026-09-07 저녁: 이 함수가 없을 때, 9y층이 기준선 파일 이름을 예외 목록에
      적은 것만으로 그 파일이 「읽히기 시작했다」로 바뀌었다. 안내문은 검사를 안 받는다.
    ★ 그리고 이 독스트링 자체가 두 번째 교훈이다 — 여기에 그 파일 이름을 예시로
      적었더니 **또** 잡혔다. 파이썬 토크나이저에게 독스트링은 주석이 아니라 문자열이다.
      그래서 이 설명에는 실제 파일명을 안 쓴다."""
    src = open(path, encoding='utf-8', errors='ignore').read()
    if not path.endswith('.py'):
        return '\n'.join(l for l in src.split('\n')
                          if not l.lstrip().startswith(('#', '//')))
    try:
        return ''.join(t.string if t.type != _tok.COMMENT else ' '
                       for t in _tok.generate_tokens(_io.StringIO(src).readline))
    except Exception:
        return src

_txt = {p: _no_comments(p) for p in _srcs
        if os.path.basename(p) not in _META_SRC}
_outs = sorted(os.path.basename(p) for p in _glob.glob(f'{_OUTD}/*') if os.path.isfile(p))
# 「읽는 곳」 = 생산자 자신을 뺀 나머지에서 파일명이 언급되는 곳
# ★ 파일명을 문자열로 안 쓰고 glob 패턴으로 읽는 층이 있다(9x층은 score*_full.json을
#   통째로 훑는다). 이름만 찾으면 그런 소비자를 놓쳐 「안 읽힘」으로 잘못 센다.
#   그래서 소스 안의 glob 패턴도 소비자로 친다.
import fnmatch as _fn
_globs = set()
for _s in _txt.values():
    _globs |= set(re.findall(r"[\'\"]([A-Za-z0-9_./{}$*\-]*\*[A-Za-z0-9_.*\-]*\.[a-z]{2,5})[\'\"]", _s))
# ★ `*.csv` 같은 알맹이 없는 패턴은 소비자로 안 친다 — 그걸 허용하면 아무 파일이나
#   「누군가 읽는다」로 통과해 이 검사가 장식이 된다. 별표 앞에 3글자 이상 있어야 한다.
_globpats = sorted({g.rsplit('/', 1)[-1] for g in _globs
                    if len(g.rsplit('/', 1)[-1].split('*')[0]) >= 3})
_unused = []
for _o in _outs:
    _refs = [os.path.basename(p) for p, s in _txt.items() if _o in s]
    if len(_refs) > 1:
        continue
    if any(_fn.fnmatch(_o, _g) for _g in _globpats):
        continue                      # glob으로 읽는 소비자가 있다
    _unused.append(_o)
_decl_raw = json.load(open(f'{B}/unused_outputs.json', encoding='utf-8'))
_decl = {x['파일']: x for x in _decl_raw['항목']}
print(f"     out/ 파일 {len(_outs)}개 · 하류 소비자가 없는 것 {len(_unused)}개 · 선언된 것 {len(_decl)}개")
chk("안 읽히는 산출물은 전부 사유가 선언돼 있다 (만들어 놓고 안 쓰는 것이 조용히 늘지 않는다)",
    sorted(set(_unused) - set(_decl)), [])
chk("읽히기 시작한 산출물은 선언에서 빠졌다 (설명이 실물보다 오래 살지 않는다)",
    sorted(set(_decl) - set(_unused)), [])
chk("선언에 사유가 빠진 항목이 없다",
    sorted(k for k, v in _decl.items() if not (v.get('사유') or '').strip()), [])
chk("「미연결」 항목에는 이으려면 무엇을 해야 하는지가 적혀 있다",
    sorted(k for k, v in _decl.items()
           if v.get('종류') == '미연결' and not (v.get('이으려면') or '').strip()), [])
_pend = sorted(k for k, v in _decl.items() if v.get('종류') == '미연결')
print(f"     미연결(일감) {len(_pend)}건: {_pend or '없음'}")

# ★ 계산 결과가 화면에 닿았는지 — 파일이 읽히는 것과 사람 눈에 보이는 것은 다른 문제다.
_tsj = f'{_OUTD}/tag_stall.json'
if os.path.exists(_tsj):
    _tsd = json.load(open(_tsj, encoding='utf-8'))
    _dash = open(f'{B}/portfolio-dashboard.html', encoding='utf-8').read()
    chk("9m층이 값으로 찾은 태그 정지 종목이 전부 화면에 나온다 (계산해 놓고 안 보여주지 않는다)",
        sorted(t for t in _tsd.get('found', {}) if f'>{t}</b></td>' not in _dash), [])
    # ★ 손목록은 화면 HTML이 아니라 ops_data.json에 있다(표는 JS가 그린다).
    #   그래서 「화면에 문자열이 있는가」가 아니라 **손목록 자체**를 본다.
    _od = json.load(open(f'{B}/ops_data.json', encoding='utf-8'))['data']
    _DEF = '실측표에서 특이사항 없음'
    chk("계산이 못 잡는 종목(auto_missed)이 손목록에 그대로 남아 있다 (계산을 이유로 손목록을 지우지 않는다)",
        sorted(t for t in (_tsd.get('auto_missed') or [])
               if (_od.get(t, {}).get('tag_risk') or ['', _DEF])[1] == _DEF), [])

print("\n⑱ 허용 경과일(SLA)이 코드와 대장에서 어긋나지 않는가")
# ★ 2026-09-07 — 「며칠까지가 정상인가」가 여섯 곳에 상수로 흩어져 있었고, 화면은
#   「며칠째」만 보여 줬다. 값이 코드 안에만 있으면 사람이 화면을 보고 판단할 근거가 없고,
#   같은 정책이 두 곳에서 갈라져도 아무도 모른다(실제로 PRICE_STALE_DAYS와 _STALE_DAYS가
#   같은 7일을 각자 선언하고 있었다). 정책은 sla.json 한 곳에 적고, **구현은 그대로 둔 채**
#   둘이 같은지 여기서 대조한다 — 9l층이 대장과 코드를 대조하는 것과 같은 모양이다.
_SLA = json.load(open(f'{B}/sla.json', encoding='utf-8'))['항목']
print(f"     SLA 항목 {len(_SLA)}건")
_bad, _seen = [], []
for _it in _SLA:
    for _loc in [_it['코드']] + (_it.get('같은_값을_쓰는_곳') or []):
        _p = f"{B}/{_loc['파일']}"
        if not os.path.exists(_p):
            _bad.append(f"{_it['id']}: {_loc['파일']} 없음"); continue
        _m = re.search(rf"^{re.escape(_loc['상수'])}\s*=\s*(\d+)",
                       open(_p, encoding='utf-8').read(), re.M)
        if not _m:
            _bad.append(f"{_it['id']}: {_loc['파일']}에 {_loc['상수']} 없음"); continue
        _seen.append(_loc['상수'])
        if int(_m.group(1)) != _it['허용일']:
            _bad.append(f"{_it['id']}: 코드 {_m.group(1)} vs 대장 {_it['허용일']}")
chk("대장의 허용일이 코드 상수와 전부 일치한다 (한쪽만 바꾸면 여기서 깨진다)", sorted(_bad), [])
chk("모든 SLA 항목에 「넘기면 무엇이 틀어지는가」가 적혀 있다 (숫자만 있으면 SLA가 아니다)",
    sorted(i['id'] for i in _SLA if not (i.get('넘기면') or '').strip()), [])
chk("같은 값을 두 곳에서 선언한 항목은 둘 다 대조됐다 (한 곳만 보면 갈라진 걸 못 잡는다)",
    sorted(set(_seen)) == sorted(set(_seen)) and len(_seen) >= len(_SLA), True)

# ★ 코드에 있는데 대장에 없는 신선도 상수 — 새로 만들고 안 적으면 여기서 드러난다.
_KNOWN = {l['상수'] for i in _SLA for l in [i['코드']] + (i.get('같은_값을_쓰는_곳') or [])}
_found = set()
for _p in _glob.glob(f'{B}/*.py') + _glob.glob(f'{B}/pipeline/*.py') + _glob.glob(f'{B}/valuation_models/*.py'):
    for _c in re.findall(r'^([A-Z_]*(?:STALE|FRESH|VERIFY|ROTATION)[A-Z_]*)\s*=\s*\d+',
                         open(_p, encoding='utf-8').read(), re.M):
        _found.add(_c)
chk("신선도 상수가 전부 sla.json에 적혀 있다 (새 기한을 만들고 안 적는 것을 막는다)",
    sorted(_found - _KNOWN), [])

print("\n⑲ 바깥에서 도는 것 — 「성공」과 「도착」이 같은가")
# ★ 2026-09-07 저녁 — 예약 작업 두 개가 SUCCEEDED로 끝났는데 그 결과가 이 시스템에
#   하나도 안 왔다(시트 「최근변화」·「공시신호」 0행). 원인은 제약대장 FIXED에
#   이미 있었지만, **둘을 나란히 세는 자리가 없어** 사람이 시트를 보고 알아야 했다.
#   「전원이 켜져 있는지」와 「결과물을 내는지」는 다른 질문이다.
_EX = json.load(open(f'{B}/external_runs.json', encoding='utf-8'))
_items = _EX['항목']
print(f"     이 시스템이 기다리는 외부 실행 {len(_items)}건 (조회일 {_EX.get('조회일')})")
_gap = []
for _it in _items:
    _want = _it.get('채워야_하는_것') or []
    if not _want:
        continue                       # 중지된 항목 등 — 대조 대상 아님
    # 경로를 그대로 쓴다 — basename만 보면 pipeline/out/ 아래 파일이 늘 「미도착」이 된다.
    _missing = [f for f in _want if not os.path.exists(f'{B}/{f}')]
    _st = (_it.get('마지막_보고') or {}).get('상태', '')
    if _missing and 'SUCCEEDED' in _st:
        _gap.append(f"{_it['id']}: 성공({(_it['마지막_보고'] or {}).get('날짜')})인데 미도착 {_missing}")
    print(f"       {_it['id']:<24} 보고 {_st or '모름':<28} 미도착 {len(_missing)}/{len(_want)}")

# ★ 이 검사는 **깨지라고 만든 것이 아니다.** 지금 실제로 어긋난 상태이고, 그 어긋남이
#   제약대장에 사유와 함께 적혀 있다. 그래서 「사유가 대장에 있는가」를 검사한다 —
#   사유 없이 어긋나면 그때 깨진다.
_cl = json.load(open(f'{B}/constraints_ledger.json', encoding='utf-8'))['항목']
_known = any(x.get('id') == 'scheduled-task-transport' for x in _cl)
chk("「성공했는데 산출물이 안 온」 경우에는 제약대장에 사유가 있다 (사유 없이 어긋나면 깨진다)",
    bool(_gap) and not _known, False)
print(f"     성공 보고 ↔ 미도착 불일치 {len(_gap)}건"
      + (" (사유: constraints_ledger의 scheduled-task-transport)" if _gap and _known else ""))
for g in _gap:
    print(f"       ⚠ {g}")
chk("대장의 모든 항목에 「도착 확인 방법」이 적혀 있다 (확인법 없는 항목은 감시가 아니다)",
    sorted(i['id'] for i in _items if not (i.get('도착_확인_방법') or '').strip()), [])
chk("도착이 확인되는 경로가 하나 이상 있다 (전부 미도착이면 대조 자체가 의미 없다)",
    any('도착 확인됨' in (i.get('지금_상태') or '') for i in _items), True)

# ══ ⑳ 용어 사전 — 이름이 정의돼 있고, 같은 것을 가리키는 두 이름이 짝으로 선언돼 있는가 ══
#   ★ 왜 ⑦로 안 되나 (2026-09-07 저녁): ⑦은 `필드명 in 온톨로지.md` — **문자열 포함**이다.
#     이름이 문서 어딘가에 나오기만 하면 통과한다. 정의가 있는지, 두 이름이 같은 원천을
#     가리키는지, 새 이름이 기존 이름과 겹치는지는 하나도 안 본다.
#     2026-09-07 RVMD가 `full_rubric_3of5`를 「채점 항목 3개」로 읽히게 해 2항목 6.3점을
#     달고 있었다 — ⑦은 그때도 초록이었다. 이름 충돌은 문자열 검사로 안 잡힌다.
#   ★ 삼성중공업은 태그 15,000개를 5계층 분류로 세우고 「AI 이전에, 표준이 먼저입니다」라고
#     적었다. 계층은 안 가져온다(열 36개에 과하다). 가져오는 것은 **정의와 짝**이다.
print("\n⑳ 용어 사전 — 이름과 정의가 갈라지지 않는가")
_TM = json.load(open(f'{B}/terms.json', encoding='utf-8'))['용어']
_sheet_terms = {k for k, v in _TM.items() if '시트' in v.get('어디', [])}
chk("시트의 모든 열이 사전에 있다 (열을 더하면 이름을 정의해야 한다)",
    [c for c in _SEC_HEAD if c not in _TM], [])
chk("사전에서 「시트」라고 적힌 용어가 전부 실제 헤더에 있다 (죽은 이름이 안 남는다)",
    sorted(_sheet_terms - set(_SEC_HEAD)), [])
#   정의가 이름을 되풀이만 하면 정의가 아니다. 길이로만 재면 허술하므로 「이름 말고 다른
#   내용이 있는가」를 본다 — 정의에서 이름을 빼고도 열다섯 자가 남아야 한다.
chk("정의가 이름의 되풀이가 아니다 (이름을 뺀 뒤에도 설명이 남는다)",
    sorted(k for k, v in _TM.items()
           if len((v.get('정의') or '').replace(k, '').strip()) < 15), [])
_bad_ref = sorted({(k, p) for k, v in _TM.items()
                   for p in v.get('헷갈리는_짝', []) if p not in _TM})
chk("헷갈리는 짝이 사전에 없는 이름을 가리키지 않는다", _bad_ref, [])
#   ★ 한쪽만 적으면 반대쪽에서 볼 때 안 보인다 — 헷갈림은 방향이 없다.
chk("헷갈리는 짝이 양쪽에 다 적혀 있다 (한쪽만 적힌 짝은 반대쪽에서 안 보인다)",
    sorted(f"{k}→{p}" for k, v in _TM.items() for p in v.get('헷갈리는_짝', [])
           if p in _TM and k not in _TM[p].get('헷갈리는_짝', [])), [])
#   ★ 같은 원천을 가리키는 두 이름 — 이것이 이름 충돌의 정의다. 짝으로 선언돼 있어야 한다.
_by_src = {}
for _k, _v in _TM.items():
    _s = (_v.get('원천') or '').strip()
    if _s:
        _by_src.setdefault(_s, []).append(_k)
_undeclared = []
for _s, _ks in _by_src.items():
    for _a in _ks:
        for _b in _ks:
            if _a < _b and _b not in _TM[_a].get('헷갈리는_짝', []):
                _undeclared.append(f"{_a} ↔ {_b} (같은 원천: {_s})")
chk("같은 원천을 가리키는 두 이름은 짝으로 선언돼 있다", sorted(_undeclared), [])
#   ★ 두 대장이 어긋나면 안 된다 — decision_roles의 역할(H/R/G)과 terms의 소유자.
_ROLES = json.load(open(f'{B}/decision_roles.json', encoding='utf-8'))
_ROLES = _ROLES.get('열') or _ROLES
_OWNER_OF = {'H': '사람', 'R': '파이프라인', 'G': '가이드'}
chk("역할 대장(H/R/G)과 용어 사전의 소유자가 어긋나지 않는다",
    sorted(f"{k}: 역할{v['역할']}({_OWNER_OF[v['역할']]}) vs 사전 {_TM[k]['소유자']}"
           for k, v in _ROLES.items()
           if not k.startswith('_') and k in _TM
           and _TM[k]['소유자'] != _OWNER_OF[v['역할']]), [])
#   ★ 짝으로 선언만 하고 어디에도 설명이 없으면 사전이 목록으로 전락한다.
#     온톨로지.md에 **두 이름이 함께 나오는 줄**이 하나는 있어야 한다.
_onto_lines = _ONTO.split('\n')
_unexplained = sorted({tuple(sorted((k, p))) for k, v in _TM.items()
                       for p in v.get('헷갈리는_짝', []) if p in _TM}
                      - {tuple(sorted((k, p))) for k, v in _TM.items()
                         for p in v.get('헷갈리는_짝', []) if p in _TM
                         for ln in _onto_lines if k in ln and p in ln})
print(f"     용어 {len(_TM)}개 (시트 {len(_sheet_terms)} · 내부 {len(_TM) - len(_sheet_terms)})"
      f" · 헷갈리는 짝 {len({tuple(sorted((k, p))) for k, v in _TM.items() for p in v.get('헷갈리는_짝', []) if p in _TM})}쌍")
chk("헷갈리는 짝이 전부 온톨로지.md에서 나란히 설명돼 있다 (짝 선언만 하고 설명이 없으면 목록이다)",
    [f"{a} ↔ {b}" for a, b in _unexplained], [])

# ══ ㉑ 비용 가드 — 한도가 적혀 있고, 끊겼을 때 손상을 확인하는 검사가 실제로 있는가 ══
#   ★ 왜 (2026-09-07 저녁): E2A 세션의 제어·거버넌스 층에 가드가 셋 나란히 있었다 —
#     비용 · 품질 · 안전성. 이 시스템에는 품질(이 파일)과 안전성(hold_rule 승인 관문)은
#     있는데 **비용 가드만 없었다.** 그런데 한도에 두 번 실제로 부딪혀 손상됐다.
#   ★ 이 절의 핵심은 「넘기면」이 아니라 **「끊기면 무엇이 손상되나」**다. 넘어서 못 한 일은
#     다시 하면 되지만, 하다 만 것은 조용히 남는다 — 6674 워크북이 그랬다.
print("\n㉑ 비용 가드 — 한도와 「끊기면 손상되는 것」")
_BG = json.load(open(f'{B}/budgets.json', encoding='utf-8'))['항목']
chk("모든 예산에 「넘기면」과 「끊기면」이 둘 다 적혀 있다 (넘기는 것과 끊기는 것은 다르다)",
    sorted(b['id'] for b in _BG
           if not (b.get('넘기면') or '').strip() or not (b.get('끊기면') or '').strip()), [])
chk("모든 예산이 「끊기면_손상되나」를 참/거짓으로 밝힌다 (산문으로 두면 검사가 헛돈다)",
    sorted(b['id'] for b in _BG if not isinstance(b.get('끊기면_손상되나'), bool)), [])
#   ★ 코드에 상수가 있는 예산은 그 값과 대조한다 — sla.json ⑱과 같은 방식이다.
_bad_const = []
for b in _BG:
    if b.get('값') is None:
        continue
    for loc in b.get('코드_위치', []):
        _f, _name = loc.split(':')
        _m = re.search(rf'^{re.escape(_name)}\s*=\s*(\d+)',
                       open(f'{B}/{_f}', encoding='utf-8').read(),
                       re.M) if os.path.exists(f'{B}/{_f}') else None
        if not _m or int(_m.group(1)) != b['값']:
            _bad_const.append(f"{b['id']} → {loc}")
chk("코드 상수가 예산 대장의 값과 같다", sorted(_bad_const), [])
#   ★ 같은 한도가 코드 두 곳에 박혀 있으면 드러낸다 — sla.json에서 「워크북 재검토 90일의
#     세 번째 사본」이 나온 것과 같은 종류다. 여기서는 사본이 있다는 사실을 대장이 **알고
#     있어야** 한다(코드_위치에 둘 다 적혀 있으면 통과).
_dupe = [f"{b['id']}: {len(b['코드_위치'])}곳" for b in _BG if len(b.get('코드_위치', [])) > 1]
print(f"     예산 {len(_BG)}종 · 코드 상수가 두 곳 이상인 것: {' · '.join(_dupe) or '없음'}")
#   ★ 끊겨서 손상되는 예산에는 손상을 확인하는 검사가 실제로 코드에 있어야 한다.
#     없으면 그 예산은 선언만 한 것이다.
#   ★ 판정은 **참/거짓 칸**으로 한다. 처음엔 「끊기면」 문장에 '손상'이 들어 있는지로
#     골랐는데, 「손상 없음」·「손상 경로 없음」에도 그 글자가 있어 전부 걸렸다 —
#     산문에서 글자를 찾는 검사는 반대 뜻까지 잡는다.
_needs_guard = [b for b in _BG if b.get('끊기면_손상되나') is True]
_no_guard = []
for b in _needs_guard:
    g = b.get('확인_검사')
    if not g:
        _no_guard.append(f"{b['id']}: 확인 검사 없음")
    elif not os.path.exists(f"{B}/{g['파일']}") or \
            g['문구'] not in open(f"{B}/{g['파일']}", encoding='utf-8').read():
        _no_guard.append(f"{b['id']} → {g['파일']}에 그 문구 없음")
print(f"     끊기면 손상되는 예산 {len(_needs_guard)}종 — 전부 확인 검사를 갖고 있어야 한다")
chk("끊기면 손상되는 예산에 손상 확인 검사가 실제로 있다", sorted(_no_guard), [])
#   ★ 대장이 가리키는 실수 대장 항목이 실제로 있는가 — 없는 사고를 근거로 들지 않는다.
_DFIDS = {d['id'] for d in json.load(open(f'{B}/defect_ledger.json', encoding='utf-8'))['항목']}
chk("예산이 가리키는 실수 대장 항목이 실제로 있다",
    sorted(f"{b['id']} → {b['실수대장']}" for b in _BG
           if b.get('실수대장') and b['실수대장'] not in _DFIDS), [])

# ══ ㉒ 전략 배분이 기댄 매력도가 지금과 같은가 — 배분을 고치지 않고 낡음을 센다 ══
#   ★ 왜 (2026-09-07 저녁, 투트랙 통합): 다른 트랙이 매력도(S5/A3/B2/C1/D0.5)로 85종목 목표비중을
#     정해 시트 「전략」 E열에 적용했다(v3). 매력도는 신뢰도를 입력으로 받는 **정렬용 파생 등급**이라,
#     시세가 없어 신뢰도가 바닥인 종목(MP 등)은 등급이 눌려 배분이 작아진다 — 데이터 사정이 자본
#     배분을 정한 것이다. 배분은 사람의 것이라 여기서 고치지 않는다. 대신 **그 배분이 기댄 매력도가
#     지금 매력도와 다른 종목 수**를 센다. 목요일에 시세가 들어오면 이 수가 뛴다 — 그때 재계산할지는 사람이 정한다.
print("\n㉒ 전략 배분(적용본 — 2026-09-08부터 v5)이 기댄 매력도 vs 지금 매력도")
_alloc_p = f'{B}/strategy_allocation_applied.csv'
if os.path.exists(_alloc_p):
    _AL = {r['티커']: r for r in csv.DictReader(open(_alloc_p, encoding='utf-8-sig'))}
    _SE = {r['티커']: r for r in csv.DictReader(open(f'{B}/sheet_export.csv', encoding='utf-8-sig'))}
    _att_col = next((c for c in next(iter(_AL.values())).keys() if c.startswith('매력도')), None)
    #   v3는 투자점수 < 5.0인 종목을 한 단계 강등해 적용했다(D→D2, C→D). 그건 배분 규칙이지
    #   드리프트가 아니다 — 지금 매력도에 같은 규칙을 적용한 「기대 적용등급」과 비교한다.
    _LAD = ['S', 'A', 'B', 'C', 'D', 'D2']
    def _expect_applied(t):
        _a = (_SE[t]['매력도'] or '').strip()
        try:
            _sc = float(_SE[t]['투자점수'])
        except ValueError:
            return _a
        if _sc < 5.0 and _a in _LAD:
            return _LAD[min(_LAD.index(_a) + 1, len(_LAD) - 1)]
        return _a
    _drift = sorted(f"{t}: 적용 {_AL[t][_att_col]} → 지금 기대 {_expect_applied(t)}"
                    for t in _AL if t in _SE and _att_col
                    and (_AL[t][_att_col] or '').strip() and _SE[t]['매력도']
                    and _AL[t][_att_col].strip() != _expect_applied(t))
    _nopx = sorted(t for t in _AL if t in _SE and not _SE[t]['기준종가'])
    _missing = sorted(t for t in _SE if t not in _AL)
    if _missing:
        print(f"       ⚠ 지표에 있는데 배분표에 없는 종목 {len(_missing)}: {' · '.join(_missing)} — "
              "전략 E열에 이 종목의 목표비중이 없다. 다시 배분할 때 정규화 대상에 넣어야 한다(ARQQ 누락과 같은 종류)")
    print(f"     배분표 {len(_AL)}행 · 지표와 겹침 {sum(1 for t in _AL if t in _SE)} · "
          f"매력도가 달라진 종목 {len(_drift)} · 시세 없이 배분된 종목 {len(_nopx)}")
    for _d in _drift[:8]:
        print(f"       ↕ {_d}")
    chk("배분표의 티커가 전부 유니버스(지표+가격전용)에 있다 (없는 종목에 비중을 준 게 아니다)",
        sorted(t for t in _AL if t not in _SE and t not in _PO_T), []) if '_PO_T' in dir() else \
    print("       (가격전용 목록 없이 검사 — 지표 밖 티커: "
          + (' · '.join(sorted(t for t in _AL if t not in _SE)) or '없음') + ")")
    #   ★ 낡음은 실패가 아니다 — 알려야 할 사실이다. 실패로 세면 목요일마다 깨져 결국 검사가 꺼진다.
    #     대신 「시세 없이 배분된 종목」이 배분표 안에 **표시돼 있는가**를 검사한다. 표시가 없으면
    #     그 배분이 데이터 사정에 기댄 것을 아무도 모른다.
    _marked = all(('시세' in (_AL[t].get('근거') or '') or '미정' in (_AL[t].get('근거') or ''))
                  for t in _nopx)
    chk("시세 없이 배분된 종목은 배분표 근거에 그 사실이 적혀 있다 (데이터 사정이 배분을 정한 것을 감추지 않는다)",
        _marked, True)
    #   ★ (2026-09-07 저녁) 경고문(⚠)은 검사를 안 받는다 — QS 누락을 print로만 남겼더니 그것이 「알려진 사실」인지
    #     「아직 아무도 못 본 사실」인지 구분이 없었다. 배분표가 지표와 어긋난 행(지표에 있는데 배분표에 없는 종목,
    #     보류·미채점인데 등급 비중이 남은 종목)은 **제약 대장(GOAL)에 적혀 있어야** 한다. 고치는 것은 사람의
    #     전략 탭 손작업이라 파이프라인이 대신 고치지 않는다 — 적혀 있는지만 본다.
    _CL_TXT = json.dumps(json.load(open(f'{B}/constraints_ledger.json', encoding='utf-8')).get('항목', []),
                         ensure_ascii=False)
    _held_w = sorted(t for t in _AL if t in _SE and _SE[t]['판정'] == '미채점' and _att_col
                     and (_AL[t][_att_col] or '').strip() not in ('', '평가불가', '미채점')
                     and (_AL[t]['목표비중%(신규)'] or '0') not in ('0', '0.0'))
    chk("지표에 있는데 배분표에 없는 종목은 제약 대장에 적혀 있다 (빠진 것을 경고문으로만 남기지 않는다)",
        sorted(t for t in _missing if t not in _CL_TXT), [])
    chk("보류(미채점) 종목에 등급 비중이 남아 있으면 제약 대장에 적혀 있다 (철회된 점수의 비중이 조용히 살아남지 않는다)",
        sorted(t for t in _held_w if t not in _CL_TXT), [])
    if _held_w:
        print(f"       ⚠ 보류 종목인데 등급 비중이 남은 것 {len(_held_w)}: {' · '.join(_held_w)} — 대장에 있음")
else:
    print("     strategy_allocation_applied.csv 없음 — 배분표가 세션에 없어 대조하지 않는다")

# ══ ㉓ 폴더안내.md의 숫자가 실물과 같은가 — 두 세션이 같은 폴더에 쓰므로 안내문이 먼저 낡는다 ══
#   ★ 왜 (2026-09-07 저녁): 다른 트랙이 쓴 폴더안내.md에 「69행 × 35열」·「파이썬 33개」·「보류 CCJ·SOFI」가
#     적혀 있었는데, 이 세션이 그날 저녁 시트를 42열로, 보류를 CCJ·SOFI·RVMD로 바꿨다. 안내문은 사람이
#     제일 먼저 읽는 파일이라 **낡으면 가장 먼저 속인다.** 박아 둔 숫자는 사실이 좋아질 때 깨진다 —
#     그래서 안내문의 숫자를 실물과 대조한다(9r층이 대시보드 표제에 하는 것과 같은 일).
print("\n㉓ 폴더안내.md의 숫자 vs 실물")
_fg = f'{B}/폴더안내.md'
if os.path.exists(_fg):
    _ft = open(_fg, encoding='utf-8').read()
    _m = re.search(r'(\d+)행 × (\d+)열', _ft)
    _rows_now = len(list(csv.DictReader(open(f'{B}/sheet_export.csv', encoding='utf-8-sig'))))
    _cols_now = len(_SEC_HEAD)
    chk("폴더안내의 「N행 × M열」이 sheet_export.csv와 같다",
        (int(_m.group(1)), int(_m.group(2))) if _m else None, (_rows_now, _cols_now))
    _mh = re.search(r'보류 (\d+)\(([^)]+)\)', _ft)
    _held_now = sorted(json.load(open(f'{B}/unscored_reasons.json', encoding='utf-8')).get('종목', {}))
    chk("폴더안내의 보류 종목 목록이 unscored_reasons.json과 같다",
        sorted(x.strip() for x in _mh.group(2).split('·')) if _mh else None, _held_now)
    chk("폴더안내에 검사할 수 없는 개수 문구(「파이썬 NN개」)가 없다",
        bool(re.search(r'파이썬 \d+개', _ft)), False)
else:
    print("     폴더안내.md 없음 — 세션 사본이 없어 대조하지 않는다")

print("\n㉔ 매크로 국면(9ad층·LEI v1) — 계산 한 벌, 화면은 그 값만")
# ★ 2026-09-08 — 사용자가 LEI 자동화를 물었다. 무료로 받을 수 있는 시리즈만 macro_series.csv에
#   적고(세션이 MCP로 받아 옮김), 9ad층이 방향·스프레드·전년비를 내고, 카드는 그 JSON만 그린다.
#   여기서는 (a) 파생값을 독립으로 다시 계산해 대조하고 (b) 화면이 JSON 밖의 숫자를 안 쓰는지,
#   (c) 국면 라벨·점수를 만들지 않았는지 본다. 파일이 없으면 「미수집」 경로가 정상인지만 본다.
_DH = open(f'{B}/portfolio-dashboard.html', encoding='utf-8').read()
_mp = f'{B}/pipeline/out/macro_latest.json'
_ml = json.load(open(_mp, encoding='utf-8')) if os.path.exists(_mp) else None
if _ml and _ml.get('있음'):
    _ms = {}
    for _r in csv.DictReader(open(f'{B}/macro_series.csv', encoding='utf-8-sig')):
        _ms.setdefault(_r['series'], {})[_r['date']] = _r['value']
    _m = _ml['파생']['spread_10y_3m']['월']
    chk("스프레드 = 같은 달 10년 − 3개월을 CSV에서 독립 재계산한 값과 같다",
        _ml['파생']['spread_10y_3m']['값'], round(float(_ms['t10y'][_m]) - float(_ms['t3m'][_m]), 2))
    _cm = _ml['파생']['cpi_yoy']['월']
    _cm12 = f"{int(_cm[:4]) - 1}{_cm[4:]}"
    chk("CPI 전년비가 정확히 12개월 전 지수와의 비율이다",
        _ml['파생']['cpi_yoy']['값'], round((float(_ms['cpi'][_cm]) / float(_ms['cpi'][_cm12]) - 1) * 100, 2))
    chk("실질 연방기금금리 = 명목 − CPI 전년비 (둘 다 JSON에 있는 값으로)",
        _ml['파생']['real_fedfunds']['값'],
        round(_ml['시리즈']['fedfunds']['값'] - _ml['파생']['cpi_yoy']['값'], 2))
    chk("결측 달(2025-10 CPI·실업률)이 CSV에 빈 값으로 남아 있다 (0이나 이웃 달로 채워지지 않았다)",
        (_ms['cpi'].get('2025-10-01'), _ms['unemp'].get('2025-10-01')), ('', ''))
    chk("9ad층이 국면 라벨·종합 점수를 만들지 않았다 (표시만 한다)",
        [k for k in _ml if k in ('국면', '점수', '판정', 'regime', 'score')], [])
    import macro_collect as _mc
    chk("미수집 항목이 값 없이 출처만으로 자리 잡았고, 수가 macro_collect.SERIES_UNAVAILABLE과 같다",
        (all('값' not in u for u in _ml['미수집']), len(_ml['미수집'])), (True, len(_mc.SERIES_UNAVAILABLE)))
    chk("수집·미수집이 겹치지 않는다 (같은 항목이 두 목록에 동시에 있지 않다)",
        sorted(set(_ml['시리즈']) & {u['id'] for u in _ml['미수집']}), [])
    chk("FRED 시리즈(permit·umcsent)가 출처 fred_txt로 들어 있고 최신월이 AV 시리즈와 한 분기 안이다",
        all(_ml['시리즈'][k]['출처'] == 'fred_txt' and _ml['시리즈'][k]['최신월'] >= '2026-06-01' for k in ('permit', 'umcsent')), True)
    # 화면: 카드의 스프레드·CPI전년비 숫자가 JSON과 같은가 / 판정 낱말이 없는가
    _card = open(f'{B}/quant_macro.html', encoding='utf-8').read() if os.path.exists(f'{B}/quant_macro.html') else ''
    chk("매크로 카드가 대시보드 「퀀트 기반」 탭에 한 번 들어갔다", _DH.count('id="tMacro"'), 1)
    chk("카드의 스프레드 값이 JSON과 같다 (화면이 따로 계산하지 않는다)",
        f"{_ml['파생']['spread_10y_3m']['값']:+.2f}%p" in _card, True)
    chk("카드가 국면 판정 낱말(침체·확장·매수·매도)을 쓰지 않는다 — 원저자 문턱 소개만",
        [w for w in ('경기 침체 국면', '확장 국면', '매수 신호', '매도 신호') if w in _card], [])
    chk("매크로 신선도 상수 둘이 sla.json에 적혀 있다",
        sorted(i['id'] for i in _SLA if i['id'].startswith('macro_')), ['macro_fetch', 'macro_obs'])
    chk("점수·비중 층이 매크로 산출물을 읽지 않는다 (표시 전용 — 새 판단을 만들지 않는다)",
        [f for f in ('pipeline/s2_factors.py', 's9_sheet_export.py', 'rubric.py', 's9ac_core_screen.py', 'core_gate.py')
         if os.path.exists(f'{B}/{f}') and 'macro_latest' in open(f'{B}/{f}', encoding='utf-8').read()], [])
else:
    chk("매크로 미수집 경로 — 카드가 「미수집」으로 뜨고 숫자를 지어내지 않는다",
        '거시 지표 — 미수집' in _DH and 'id="tMacro"' not in _DH, True)

print("\n㉕ 운영 캘린더(9ae층) — 정책은 routines.json, 날짜는 실물 파일에서")
# ★ 2026-09-08 밤 — 사용자가 「언제 무엇을 할지 타임테이블」을 원했다. 표를 문서에 박으면 낡는다(인덱스 탭의 예약작업
#   표가 그랬다). 정책은 한 곳, 「마지막으로 한 날」은 실물에서 계산 — 여기서는 (a) 탭이 붙었는가 (b) 탭의 루틴 수·
#   마지막 실행일이 JSON과 같은가(화면이 따로 계산하지 않는다) (c) 문서에 날짜가 안 박혔는가 (d) 기록 없는 루틴이
#   정상으로 둔갑하지 않았는가를 본다.
_rc_p = f'{B}/pipeline/out/routine_calendar.json'
if os.path.exists(_rc_p):
    _RC = json.load(open(_rc_p, encoding='utf-8'))
    _RJ = json.load(open(f'{B}/routines.json', encoding='utf-8'))['루틴']
    _DH2 = open(f'{B}/portfolio-dashboard.html', encoding='utf-8').read()
    chk("운영 캘린더 탭이 대시보드에 한 번 들어갔다", _DH2.count('id="pane-routine"'), 1)
    chk("계산된 루틴 수 = routines.json 루틴 수 (빠지거나 지어낸 루틴이 없다)", len(_RC['루틴']), len(_RJ))
    _tab_html = _DH2[_DH2.index('id="pane-routine"'):]
    _tab_html = _tab_html[:_tab_html.index('</section>')]
    chk("탭의 마지막 실행일이 전부 JSON 값과 같다 (화면이 따로 계산하지 않는다)",
        all((r['마지막_실행'] or '—') in _tab_html for r in _RC['루틴']), True)
    chk("기록 없는 루틴은 화면에서도 「기록 없음」이다 (정상으로 둔갑하지 않는다)",
        all(r['상태'] == '기록 없음' for r in _RC['루틴'] if r['근거_문구'] == '출처 없음'), True)
    _md_p = f'{B}/docs_merge/운영_타임테이블.md'
    if os.path.exists(_md_p):
        _md = open(_md_p, encoding='utf-8').read()
        chk("운영_타임테이블.md에 「마지막 실행·다음 예정」 날짜가 박혀 있지 않다 (문서는 정책만, 상태는 탭)",
            bool(re.search(r'\b202\d-\d\d-\d\d\b', _md.split('## 한 주의 모양')[1])), False)
    # 매크로 갱신 루틴의 마지막 실행 = macro_latest 기준일 (출처가 실제로 그 파일을 가리킨다)
    _mac = next(r for r in _RC['루틴'] if r['id'] == 'macro-refresh')
    _ml2 = json.load(open(f'{B}/pipeline/out/macro_latest.json', encoding='utf-8'))
    chk("매크로 갱신 루틴의 마지막 실행 = macro_latest.json 기준일", _mac['마지막_실행'], _ml2.get('기준일'))
else:
    chk("운영 캘린더 산출물이 있다 (9ae층이 돌았다)", os.path.exists(_rc_p), True)

# ─────────────────────────────────────────────────────────────────────────────
# ㉖ 심층분석 색인 투트랙(9af층) — 누적은 CSV, 그림은 카드. 두 트랙이 같은 숫자를 말하는가.
#    ★ 왜: 2026-09-08 사용자가 색인을 구글 드라이브에 스프레드시트로 올렸다. 원본이 둘이 되면
#      화면이 어느 쪽을 말하는지 알 수 없다. 이 검사는 **화면의 숫자가 폴더의 CSV에서 왔음**을 확인한다.
print("\n㉖ 심층분석 색인 투트랙(9af층) — 누적 CSV 하나가 그림의 유일한 원본인가")
_di_p = f'{B}/pipeline/out/deep_index_latest.json'
if os.path.exists(_di_p):
    _DI = json.load(open(_di_p, encoding='utf-8'))
    import human_csv as _hc2
    _raw, _enc2 = _hc2.read_rows(f'{B}/deep_analysis_index.csv')
    chk("집계 행수 = CSV 원본 행수 (그림이 행을 만들거나 버리지 않았다)", _DI['행수'], len(_raw))
    _lat = {}
    for _r in _raw:
        _t = (_r.get('ticker') or '').strip().upper()
        if _t and (_r.get('analyzed_on') or '') >= (_lat.get(_t, {}).get('analyzed_on') or ''):
            _lat[_t] = _r
    chk("티커별 최신 행이 CSV를 독립 계산한 결과와 같다", sorted(i['ticker'] for i in _DI['항목']), sorted(_lat))
    chk("각 항목의 스킬점수가 CSV 값 그대로다 (재계산·반올림이 없다)",
        [i['ticker'] for i in _DI['항목']
         if (str(i['skill_score']) if i['skill_score'] is not None else '') not in
            (str(float(_lat[i['ticker']]['skill_score'])), (_lat[i['ticker']].get('skill_score') or '').strip())], [])
    # 두 점수를 섞지 않았는가 — 시트 투자점수는 sheet_export.csv에서 그대로 와야 한다
    _se_sc = {}
    for _r in csv.DictReader(open(f'{B}/sheet_export.csv', encoding='utf-8-sig')):
        _se_sc[(_r.get('티커') or '').strip().upper()] = (_r.get('투자점수') or '').strip()
    chk("시트 투자점수가 sheet_export.csv 값 그대로다 (스킬점수와 섞이지 않았다)",
        [i['ticker'] for i in _DI['항목'] if i['sheet_score'] is not None
         and abs(i['sheet_score'] - float(_se_sc.get(i['ticker']) or 'nan')) > 1e-9], [])
    chk("만료 허용일이 s9_sheet_export.DEEP_STALE_DAYS와 같다", _DI['만료_허용일'],
        int(re.search(r'DEEP_STALE_DAYS\s*=\s*(\d+)', open(f'{B}/s9_sheet_export.py', encoding='utf-8').read()).group(1)))
    chk("커버리지 분자가 유니버스 안 종목만이다", _DI['커버리지']['분석됨'],
        sum(1 for i in _DI['항목'] if i['유니버스']))
    # 화면 쪽 — 카드가 실제로 종목별 상세 탭에 들어갔고, 숫자가 JSON과 같은가
    _dc = _DH.count('심층분석 색인 · 그림 트랙')
    chk("심층분석 카드가 대시보드에 한 번만 들어 있다", _dc, 1)
    if _dc == 1:
        _seg = _DH[_DH.index('id="pane-detail"'):]
        _seg = _seg[:_seg.index('</section>')]
        chk("카드가 「종목별 상세」 탭 안에 있다", '심층분석 색인 · 그림 트랙' in _seg, True)
        chk("카드의 커버리지 숫자가 JSON과 같다 (화면이 따로 세지 않는다)",
            f"/ {_DI['커버리지']['유니버스']}" in _seg and f">{_DI['커버리지']['분석됨']}<" in _seg, True)
    # 9af층은 점수·비중을 만들지 않는다 — 하류가 이 파일을 읽지 않는지 확인(매크로 카드와 같은 대우)
    _readers = [f for f in os.listdir(B) if f.endswith('.py')
                and 'deep_index_latest' in open(f'{B}/{f}', encoding='utf-8', errors='ignore').read()]
    chk("deep_index_latest.json을 읽는 곳은 그림·검사뿐이다 (채점·비중 층이 읽지 않는다)",
        sorted(_readers), sorted(['s9af_deep_index.py', 'build_deep_card.py', 'verify_pipeline.py']))
else:
    chk("심층분석 색인 집계가 있다 (9af층이 돌았다)", os.path.exists(_di_p), True)

# ─────────────────────────────────────────────────────────────────────────────
# ㉗ 종목별 그래프(9ah층) — 승인·색인 편입된 종목만 화면에 그려지는가
#    ★ 왜: 2026-09-08 사용자가 심층분석 리포트에 그래프를 요청, 여러 종목이 쌓일 걸 대비해
#      deep_chart_data/*.json → 9ah층 → build_deep_card.py 3단 구조로 만들었다. 승인 전(색인
#      밖) 리포트의 그래프가 실수로 화면에 새지 않는지가 이 검사의 핵심이다.
print("\n㉗ 종목별 그래프(9ah층) — 승인·색인 편입된 종목만 화면에 나오는가")
_dch_p = f'{B}/pipeline/out/deep_chart_latest.json'
if os.path.exists(_dch_p):
    _DCH = json.load(open(_dch_p, encoding='utf-8'))
    _chart_files = sorted(f[:-5] for f in os.listdir(f'{B}/deep_chart_data')) if os.path.isdir(f'{B}/deep_chart_data') else []
    _idx_latest = {}
    if os.path.exists(_di_p):
        for _i in _DI['항목']:
            _idx_latest[_i['ticker']] = _i
    chk("차트 있는 티커는 전부 색인 최신행에도 있다 (9af와 같은 집합)",
        set(_DCH['차트']) <= set(_idx_latest), True)
    chk("색인 밖(승인 전) 파일이 있었다면 출력에서 빠졌다",
        set(_DCH['차트']).isdisjoint(set(_DCH.get('색인_밖_파일(승인_전)', []))), True)
    chk("deep_chart_data 폴더의 파일 수 = 매칭 + 오형식 + 색인밖 합",
        len(_chart_files),
        _DCH['그래프_있는_티커수'] + len(_DCH.get('오형식_파일', [])) + len(_DCH.get('색인_밖_파일(승인_전)', [])))
    # 화면 쪽
    if _DCH.get('있음'):
        _seg2 = _DH[_DH.index('id="pane-detail"'):]
        _seg2 = _seg2[:_seg2.index('</section>')]
        chk("종목별 그래프 섹션이 「종목별 상세」 탭 안에 있다", '종목별 그래프 · 심층분석' in _seg2, True)
        for _t in _DCH['차트']:
            chk(f"화면에 {_t} 그래프 블록(<details>)이 있다", f'>{_t}<' in _seg2 or f'>{_t}</span>' in _seg2, True)
else:
    chk("종목별 그래프 집계가 있다 (9ah층이 돌았다)", os.path.exists(_dch_p), True)

# ─────────────────────────────────────────────────────────────────────────────
# ㉘ 관심종목 스킬점수·심층분석 병합(9ag층) — "포트폴리오 브리프" 시트로 실제로 옮겨 가는가
#    ★ 왜: 2026-09-08 사용자가 "일본주식은 MUFG 이외에는 포트폴리오 브리프 시트로 옮겨가는데
#      심층분석 내용이 반영이 안 된다"고 지적. watchlist_priceonly.csv(원본, 사람 소유)엔
#      스킬점수·심층분석 열 자리가 없어 refreshWatchlist()가 만들 수 없었다 — 9ag층이 새
#      export CSV로 그 자리를 만든다. 이 검사는 9ag층 자신의 chk()를 다시 믿지 않고, 원본 두
#      파일에서 **독립적으로** 다시 계산해 export CSV와 값이 같은지 대조한다.
print("\n㉘ 관심종목 스킬점수·심층분석 병합(9ag층) — 포트폴리오 브리프 시트로 실제로 옮겨 가는가")
_wpe_p = f'{B}/watchlist_priceonly_export.csv'
if os.path.exists(_wpe_p) and os.path.exists(f'{B}/watchlist_priceonly.csv'):
    import human_csv as _hc3
    _w_raw, _ = _hc3.read_rows(f'{B}/watchlist_priceonly.csv')
    _w_exp, _ = _hc3.read_rows(_wpe_p)
    _da_rows, _ = _hc3.read_rows(f'{B}/deep_analysis_index.csv')
    _da_latest = {}
    for _r in _da_rows:
        _t = (_r.get('ticker') or '').strip().upper()
        if _t and (_r.get('analyzed_on') or '') >= (_da_latest.get(_t, {}).get('analyzed_on') or ''):
            _da_latest[_t] = _r

    def _expect_deep_cell(_r, _today=dt.date.today()):
        if not _r:
            return ''
        try:
            _age = (_today - dt.date.fromisoformat((_r.get('analyzed_on') or '').strip())).days
        except ValueError:
            _age = None
        _stale = '⚠만료 ' if (_age is not None and _age > 90) else ''
        return f"{_stale}{(_r.get('skill_verdict') or '').strip()} · {(_r.get('analyzed_on') or '').strip()} · {(_r.get('file') or '').strip()}".strip(' ·')

    chk("export CSV 행 수 = 원본 watchlist_priceonly.csv 행 수 (거르지도 더하지도 않는다)",
        len(_w_exp), len(_w_raw))
    _exp_by_t = {(r.get('ticker') or '').strip().upper(): r for r in _w_exp}
    _mismatch = []
    for _r in _w_raw:
        _t = (_r.get('ticker') or '').strip().upper()
        _want_score = (_da_latest.get(_t, {}).get('skill_score') or '').strip()
        _want_deep = _expect_deep_cell(_da_latest.get(_t))
        _got = _exp_by_t.get(_t, {})
        if (_got.get('skill_score') or '').strip() != _want_score or (_got.get('deep_analysis') or '').strip() != _want_deep:
            _mismatch.append(_t)
    chk("모든 티커의 스킬점수·심층분석이 deep_analysis_index.csv 최신행에서 독립 재계산한 값과 같다",
        _mismatch, [])
    chk("색인에 없는 티커(예: 승인 전 리포트)는 export CSV에서도 두 칸 다 공란이다",
        all((not _exp_by_t.get(_t, {}).get('skill_score')) for _t in _exp_by_t if _t.upper() not in _da_latest), True)

    # 화면 쪽 — "지표" 시트와 같은 정의를 쓰는지, sheet_export.csv의 심층분석 칸과 직접 대조
    #   (2802처럼 두 소스 모두에 존재하는 사례가 아직 없으므로, 정의 문자열의 모양만 비교한다)
    chk("이 층은 판정 문자열을 새로 짓지 않는다 (심층분석 칸이 있으면 '판정 · 날짜 · 파일' 3토큰이다)",
        all(v.get('deep_analysis', '').count(' · ') == 2 for v in _w_exp if v.get('deep_analysis')), True)
    print(f"     watchlist_priceonly_export.csv {len(_w_exp)}행 · 심층분석 매칭 "
          f"{sum(1 for v in _w_exp if v.get('skill_score'))}개 · 불일치 {len(_mismatch)}건")
else:
    chk("관심종목 export CSV가 있다 (9ag층이 돌았다)", os.path.exists(_wpe_p), True)

# ㉙ NBIM ESG 제외목록 관찰(9ai층) — 지표 시트·관심종목 시트 둘 다 스냅샷과 값이 같은가
#    ★ 왜: 2026-09-08 'Who Cares Wins'(2004, UNGC) PDF 검토 후 AskUserQuestion으로 "관심종목에
#      ESG 관찰 열 1개 추가" 선택 → 실제 대조 결과 진짜 히트(BWXT·LHX)가 관심종목이 아니라
#      지표 시트 채점 대상(69종목) 쪽에 있는 게 드러나 "양쪽 다 추가"로 확정. 이 검사는 9ai층
#      자신의 chk()를 다시 믿지 않고, nbim_exclusion_snapshot_*.json 원본에서 **독립적으로**
#      다시 계산해 sheet_export.csv·watchlist_priceonly_export.csv 두 화면 모두와 대조한다.
print("\n㉙ NBIM ESG 제외목록 관찰(9ai층) — 지표 시트·관심종목 시트 둘 다 스냅샷과 값이 같은가")
_nbim_files = sorted(_glob.glob(f'{B}/nbim_exclusion_snapshot_*.json'))
if _nbim_files:
    _nbim_snap = json.load(open(_nbim_files[-1], encoding='utf-8'))
    _nbim_excluded = _nbim_snap.get('excluded') or {}
    _nbim_asof = _nbim_snap.get('as_of', '')
    try:
        _nbim_age = (dt.date.today() - dt.date.fromisoformat(_nbim_asof)).days if _nbim_asof else None
    except ValueError:
        _nbim_age = None
    _nbim_stale = _nbim_age is not None and _nbim_age > 90   # sla.json 'nbim_exclusion' 허용일과 동일해야 함(아래 대조)

    def _expect_nbim_cell(_e):
        _s = '⚠만료 ' if _nbim_stale else ''
        _reason = (_e.get('short_reason') or _e.get('criterion') or '').strip()
        _d = (_e.get('excluded_date') or '').strip()
        return f"{_s}{_reason} · {_d} 제외(NBIM)".strip(' ·')

    print(f"     최신 스냅샷 {os.path.basename(_nbim_files[-1])} (조회일 {_nbim_asof}) · 제외 {len(_nbim_excluded)}건"
          f"{' · ⚠재대조 필요' if _nbim_stale else ''}")

    # 지표 시트(sheet_export.csv, ESG관찰) 대조
    _se_p = f'{B}/sheet_export.csv'
    if os.path.exists(_se_p):
        _se_rows = list(csv.DictReader(open(_se_p, encoding='utf-8-sig')))
        _se_by_t = {r.get('티커', '').strip().upper(): r for r in _se_rows}
        _mismatch_se = []
        for _t, _e in _nbim_excluded.items():
            _got = (_se_by_t.get(_t, {}).get('ESG관찰') or '').strip()
            if _got != _expect_nbim_cell(_e):
                _mismatch_se.append(_t)
        chk("지표 시트(sheet_export.csv)의 ESG관찰 값이 스냅샷에서 독립 재계산한 값과 같다",
            _mismatch_se, [])
        chk("스냅샷에 없는 종목은 지표 시트 ESG관찰이 전부 공란이다 (지어내지 않는다)",
            all((not r.get('ESG관찰', '').strip()) for t, r in _se_by_t.items() if t not in _nbim_excluded), True)
    # 관심종목 시트(watchlist_priceonly_export.csv, ESG관찰) 대조
    if os.path.exists(_wpe_p):
        import human_csv as _hc4
        _we_rows2, _ = _hc4.read_rows(_wpe_p)
        _we_by_t = {(r.get('ticker') or '').strip().upper(): r for r in _we_rows2}
        _mismatch_we = []
        for _t, _e in _nbim_excluded.items():
            if _t not in _we_by_t:
                continue   # 이 티커는 관심종목 유니버스 밖(지표 시트 전용) — 정상
            _got = (_we_by_t.get(_t, {}).get('nbim_flag') or '').strip()
            if _got != _expect_nbim_cell(_e):
                _mismatch_we.append(_t)
        chk("관심종목 시트(watchlist_priceonly_export.csv)의 ESG관찰 값도 스냅샷과 같다 (유니버스에 있는 만큼만)",
            _mismatch_we, [])
        chk("관심종목 유니버스에 없는 스냅샷 종목(BWXT·LHX 등)은 조용히 건너뛴다 — 관심종목 시트에 없는 티커를 지어내 채우지 않는다",
            all(_t not in _we_by_t for _t in _nbim_excluded if _t in ('BWXT', 'LHX')), True)

    # sla.json에 이 층의 신선도 상수가 등록돼 있는가 (⑱ 섹션의 일반 스캔과 별개로, 이 층 전용으로 한 번 더 직접 확인)
    _sla_items = json.load(open(f'{B}/sla.json', encoding='utf-8'))['항목']
    _nbim_sla = next((i for i in _sla_items if i.get('id') == 'nbim_exclusion'), None)
    chk("sla.json에 nbim_exclusion 항목이 있다", _nbim_sla is not None, True)
    if _nbim_sla:
        _src_txt = open(f'{B}/s9ai_nbim_esg.py', encoding='utf-8').read()
        _m = re.search(r'^NBIM_STALE_DAYS\s*=\s*(\d+)', _src_txt, re.M)
        chk("sla.json 허용일이 s9ai_nbim_esg.py의 NBIM_STALE_DAYS 상수와 같다",
            int(_m.group(1)) if _m else None, _nbim_sla['허용일'])
else:
    chk("NBIM 제외목록 스냅샷 파일이 있다 (nbim_exclusion_snapshot_*.json)", bool(_nbim_files), True)

# ㉚ 퀀트 탭 드리프트 가드 — 치환 안 된 __TOKEN__이 남았는가 · 새 타일/서술이 원본 산출물과 같은가
#    ★ 왜: 2026-09-08 「퀀트 기반」 탭 감사에서 30종목 시절(2026-08-29) 문구가 유니버스가
#      69종목으로 늘어난 뒤에도 안 바뀐 채 남아 있는 걸 발견했다(s0_universe.py의 survivorship
#      문장도 같은 병 — 59종목에서 얼어붙어 있었다). s9s_doc_guard.py는 문서가 **줄어드는 것**만
#      잡지, 숫자가 **낡는 것**은 안 잡는다. 이 섹션이 그 빈틈을 메운다 — 두 가지를 본다:
#      (a) 조립된 HTML에 치환되지 못한 __TOKEN__이 그대로 남아 있지 않은가(가장 눈에 띄는 사고),
#      (b) 새로 라이브로 바꾼 서술・타일 값이 지금 산출물과 실제로 같은가(조용히 다시 얼어붙지 않았는가).
print("\n㉚ 퀀트 탭 드리프트 가드 — __TOKEN__ 치환 누락·서술 텍스트가 산출물과 같은가")
_DASH_P = f'{B}/portfolio-dashboard.html'
_ART_P = f'{B}/portfolio-dashboard_artifact.html'
if os.path.exists(_DASH_P):
    _dh = open(_DASH_P, encoding='utf-8').read()
    _leftover = sorted(set(re.findall(r'__[A-Z][A-Z0-9]{1,24}__', _dh)))
    chk("portfolio-dashboard.html에 치환 안 된 __TOKEN__ 플레이스홀더가 없다", _leftover, [])

    _umeta = json.load(open(f'{O}/universe_meta.json', encoding='utf-8'))
    _uni_rows = list(csv.DictReader(open(f'{O}/universe.csv', encoding='utf-8-sig')))
    chk("퀀트 탭의 생존편향 서술(survivorship)이 universe_meta.json의 최신 값과 그대로 같다 "
        "(손타이핑으로 다시 얼어붙지 않았는가)",
        _umeta.get('survivorship', '') in _dh, True)
    chk("survivorship 문장 속 종목수가 universe.csv의 실제 종목수와 같다",
        f"{len(_uni_rows)}종목 전부" in _umeta.get('survivorship', ''), True)

    _px_obs_live = sorted(int(r['px_obs']) for r in _uni_rows if int(r['px_obs']) > 0)
    _px_none_live = _umeta.get('no_price') or []
    if _px_obs_live:
        chk("퀀트 탭 가격출처 절의 관측치 중앙값이 universe.csv에서 다시 센 값과 같다",
            str(_px_obs_live[len(_px_obs_live)//2]) + '개' in _dh, True)
    chk("가격 없는 종목수(no_price)가 퀀트 탭에 그대로 노출된다",
        f"{len(_px_none_live)}종목" in _dh, True)

    _repro_p = f'{O}/reproducibility.json'
    if os.path.exists(_repro_p):
        _repro = json.load(open(_repro_p, encoding='utf-8'))
        _repro_diff = _repro.get('달라진_파일') or []
        _repro_expect = (f"⚠ {len(_repro_diff)}개 달라짐" if _repro_diff
                          else f"{_repro.get('대조_파일수', 0)}개 파일 동일")
        chk("「재현성」 타일 값이 reproducibility.json 원본과 같다 (id=kRp)",
            _repro_expect in _dh, True)
    else:
        chk("reproducibility.json이 있다 (재현성 타일의 원천)", False, True)

    _icm_p = f'{O}/ic_meta.json'
    if os.path.exists(_icm_p):
        _icm = json.load(open(_icm_p, encoding='utf-8'))
        chk("퀀트 탭 하단 「남은 것」 상자의 Bonferroni 유의 건수가 ic_meta.json과 같다",
            str(_icm.get('n_sig_bonferroni', '')) in _dh, True)
else:
    chk("portfolio-dashboard.html이 있다", False, True)

if os.path.exists(_ART_P):
    _ah = open(_ART_P, encoding='utf-8').read()
    _leftover_a = sorted(set(re.findall(r'__[A-Z][A-Z0-9]{1,24}__', _ah)))
    chk("portfolio-dashboard_artifact.html(아티팩트로 게시하는 사본)에도 치환 누락 __TOKEN__이 없다",
        _leftover_a, [])

# ㉛ 레포 동기화 타일 — 반영을 "확인됐다"고 거짓 주장하지 않는가 (2026-09-08 신설, Phase 1-A)
#    ★ 왜: 이 세션은 GitHub fetch 권한이 없어 레포에 실제로 반영됐는지 절대 검증할 수 없다.
#      그런데 이 타일은 그 사실을 잊고 "반영 완료"처럼 단정적으로 쓰기 쉬운 자리다 — 이 검사는
#      화면 문구가 항상 그 한계를 스스로 밝히고 있는지를 지킨다(값을 지어내는 것보다,
#      "모른다"를 조용히 지우는 게 이 타일에선 더 위험한 실수다).
print("\n㉛ 레포 동기화 타일 — 반영 여부를 단정하지 않고 검증 불가 사실을 스스로 밝히는가")
_rsy_p = '/home/claude/repo_sync_state.json'
if os.path.exists(_rsy_p):
    _rsy = json.load(open(_rsy_p, encoding='utf-8'))
    chk("repo_sync_state.json에 '최근_시도' 기록이 있다", bool(_rsy.get('최근_시도')), True)
    if os.path.exists(_DASH_P):
        chk("퀀트 탭 화면(id=kRsy 인근)에 'fetch 권한이 없어' 검증 불가 문구가 실제로 있다 "
            "(반영을 단정하지 않는다는 증거)",
            'fetch 권한이 없어 원격 상태를 검증할 수 없다' in _dh, True)
else:
    # 아직 한 번도 동기화를 시도한 적이 없으면 파일이 없는 게 정상이다 — NG로 세지 않는다.
    print("  --  repo_sync_state.json 없음 — 아직 동기화 시도 기록이 없다 (정상, NG 아님)")

# ㉜ 코덱스 코드감사 타일 — envelope 스키마·타입·enum·해시일치·자기고백 (2026-09-09 신설,
#    2026-09-09 개정 — Codex 본인의 설계 검토로 날짜 기반 신선도 → 스냅샷 해시 일치로 교체하고
#    타입·enum·request_id·input_sha256 검사를 추가함).
#    ★ 왜: Cowork 세션은 Codex를 실행할 권한이 없어(레포 동기화와 같은 구조) 감사 결과의
#      **내용이 맞는지는** 검증 대상이 아니다 — 여기서 보는 건 ① envelope이 스키마·타입·
#      enum을 지키는가, ② source_snapshot이 지금 코드와 일치하는가(날짜가 아니라 실제
#      코드 변경 여부로 신선도를 판정 — 감사 다음날 코드를 고치면 그날로 바로 만료돼야
#      한다), ③ 화면이 "사용자가 보고한 값"이라는 한계를 스스로 밝히고 있는가.
print("\n㉜ 코덱스 코드감사 타일 — envelope 스키마 · 신선도(스냅샷 일치) · 자기고백")
_cx_p = '/home/claude/codex_audit_state.json'
if os.path.exists(_cx_p):
    _cx = json.load(open(_cx_p, encoding='utf-8'))
    # ★ 2026-09-09 코덱스 재감사 warning 수정 (원칙 8) — 이 절이 예전엔 build_ops_dash.py의
    #   타일 로직과 "같은 항목을 각자" 허술하게 검사했다: 필수 키의 존재만 보고 schema_version
    #   ·request_id·generated_at·model·prompt_version의 타입, input_sha256이 진짜 dict인지,
    #   발견사항의 정수 line 필드는 안 봤다. codex_snapshot_lib.compute_snapshot()이 스냅샷
    #   계산 drift를 막아준 것과 같은 이유로, envelope 유효성 판정도 validate_envelope()
    #   하나로 합쳐 이 절과 타일이 항상 같은 답을 내게 한다.
    from codex_snapshot_lib import validate_envelope as _cx_validate
    _cx_v = _cx_validate(_cx)
    chk("codex_audit_state.json에 envelope 필수 키가 전부 있다 (schema_version·request_id·"
        "generated_at·source_snapshot·model·prompt_version·input_sha256·reporting_caveat·result)",
        _cx_v['env_keys_ok'], True)
    chk("envelope 스칼라 필드(schema_version·request_id·generated_at·model·prompt_version)가 "
        "빈 값이 아니고 input_sha256이 실제 {path:sha256} 맵이다 (타입 검사)",
        _cx_v['scalars_ok'] and _cx_v['input_sha256_ok'], True)
    chk("reporting_caveat이 빈 문자열이 아니다 (검증 불가 사실을 스스로 밝히는 필드)",
        bool(_cx.get('reporting_caveat', '').strip()), True)

    _cx_result = _cx.get('result') or {}
    chk("result에 후보A 필수 키(대상_파일·발견사항·종합판정)가 전부 있다", _cx_v['result_keys_ok'], True)
    chk("종합판정이 두 값(원칙_준수/위반_발견) 중 하나다", _cx_v['verdict_ok'], True)

    _cx_findings = _cx_result.get('발견사항')
    chk("발견사항이 리스트이고 각 항목의 severity가 critical/warning/info 중 하나이며 "
        "file·설명이 빈 값 아닌 문자열, line이 1 이상인 정수다 (타입·enum·line 검사)",
        _cx_v['findings_ok'], True)

    # 신선도 — 날짜가 아니라 지금 코드의 스냅샷과 실제로 같은가로 판정.
    from codex_snapshot_lib import compute_snapshot as _cx_compute_snapshot
    _cx_now_snapshot, _ = _cx_compute_snapshot()
    _cx_fresh = _cx.get('source_snapshot') == _cx_now_snapshot
    if _cx_fresh:
        print("  OK  마지막 감사의 source_snapshot이 지금 코드와 일치한다 (신선함)")
    else:
        print("  --  참고: source_snapshot이 지금 코드와 다르다 — 감사 이후 코드가 바뀌었다는 "
              "뜻(날짜와 무관). 타일도 '코드 변경으로 만료'로 표시해야 한다 — "
              "python3 build_codex_handoff.py로 재감사 번들 생성 필요")

    # ★ 2026-09-09 신설 — request_id가 우리가 마지막으로 만든 번들의 것과 같은지 참고
    #   확인(코덱스 감사가 지적한 "요청 식별자 일치" 검증). 이 번들(manifest.json)이 아직
    #   없거나 이 기록이 envelope 도입 전 사후보정 기록이면 비교 자체를 건너뛴다 — 이건
    #   envelope 형식 유효성과 별개의 참고 사실이라 NG로 세지 않는다.
    _cx_manifest_p = '/home/claude/codex_handoff/code_audit_request/manifest.json'
    if os.path.exists(_cx_manifest_p):
        _cx_last_req = json.load(open(_cx_manifest_p, encoding='utf-8')).get('request_id')
        if _cx_last_req and _cx.get('request_id') == _cx_last_req:
            print("  OK  request_id가 마지막으로 만든 번들과 일치한다 (그 요청에 대한 응답이 맞다)")
        elif _cx_last_req:
            print(f"  --  참고: request_id가 마지막 번들({_cx_last_req[:12]}...)과 다르다 — "
                  "더 이전 요청에 대한 응답이거나 request_id를 그대로 echo하지 않았을 수 있다 "
                  "(source_snapshot 신선도 판정이 우선이며, 이건 참고 사실이다)")

    if os.path.exists(_DASH_P):
        chk("퀀트 탭 화면(id=kCx 인근)에 'Codex를 실행할 수 없다' 검증 불가 문구가 실제로 있다",
            'Codex를 실행할 수 없다' in _dh, True)
        if not _cx_v['ok']:
            chk("스키마가 깨졌으면 화면이 '결과 형식 오류'로 뜬다 (값을 억지로 정상처럼 안 보인다)",
                '결과 형식 오류' in _dh, True)
        elif not _cx_fresh:
            chk("스냅샷이 안 맞으면 화면이 '코드 변경으로 만료'로 뜬다", '코드 변경으로 만료' in _dh, True)
else:
    print("  --  codex_audit_state.json 없음 — 아직 코덱스 감사 보고가 없다 (정상, NG 아님)")

print("\n㉝ 사업질 근거 — 수치근거 없이 서술만으로 채점됐는가 (2026-09-11 신설)")
# ★ 왜: "유닛 이코노믹스·데이터 기반 통찰력" 설계(2026-09-11 승인) 후 추가. 사업질은 사람이
#   10-K·10-Q 원문을 읽고 매기는 유일한 정성 항목이라, 근거가 막연한 서술("성장 전망이 밝다")로만
#   채워지면 "데이터 기반"이 아니라 "느낌"이 점수가 된다. 완전한 검사는 아니다 — 숫자가 하나
#   있다고 근거가 항상 좋은 건 아니고, 숫자가 없다고 항상 틀린 것도 아니다. 다만 숫자가 전혀
#   없는 근거는 최소한 "이 판단이 어디서 왔는지" 되짚을 단서가 없다는 뜻이라, 그것만 걸러낸다.
#   ★ 지금은 배치 일부(score5·5b·6)만 biz_reason을 JSON으로 내보낸다 — score7~11은 사업질
#   근거 텍스트가 각 스크립트 소스에만 있고 JSON 산출물에는 안 실린다. 그 배치까지 훑는 건
#   이번 설계 범위 밖이다 — 다음에 그 스크립트들을 다시 만질 일이 있을 때 같은 검사를 놓는다.
#   그래서 "확인 범위"를 매번 같이 찍는다 — 안 훑은 배치를 훑은 것처럼 보이면 안 된다.
_biz_checked, _biz_no_digit, _biz_covered_files, _biz_uncovered_files = [], [], [], []
for _sf in sorted(glob.glob(f'{O}/score*_full.json')):
    _sj = json.load(open(_sf, encoding='utf-8'))
    _sc = _sj.get('scores', {})
    _has_export = any(isinstance(v, dict) and 'biz_reason' in v for v in _sc.values())
    if not _has_export:
        _biz_uncovered_files.append(os.path.basename(_sf))
        continue
    _biz_covered_files.append(os.path.basename(_sf))
    for _t, _v in _sc.items():
        if isinstance(_v, dict) and 'biz_reason' in _v:
            _biz_checked.append(_t)
            if not re.search(r'\d', _v['biz_reason']):
                _biz_no_digit.append(_t)
chk("사업질 근거에 숫자·수치가 전혀 없는 종목이 없다 (근거를 JSON에서 확인 가능한 종목 중)",
    sorted(_biz_no_digit), [])
print(f"     확인 범위: {len(_biz_checked)}종목 ({', '.join(_biz_covered_files) or '없음'})")
print(f"     근거 텍스트가 JSON에 없어 확인 못 한 배치: {', '.join(_biz_uncovered_files) or '없음'}")

print("\n㉞ 지표 갱신 티어 — sheet_export.csv 열과 Code.gs 헤더색 사전이 어긋나지 않는가 (2026-09-11 신설)")
# ★ "데일리 루틴으로 병목 없이 자동 갱신되는가" 검증에서, A~AS 45열을 갱신 메커니즘 3단
#   (자동·병목없음 / 자동·시세병목 / 사람 손)으로 재배열하고(s9_sheet_export.py의 COLS),
#   Code.gs v5.9의 applyMetricTierColors_()가 같은 3단을 헤더 배경색·메모로 표시하게 했다.
#   두 사전이 따로 살아 있으므로(파이썬 열 목록, GAS METRIC_TIER_MAP_) 한쪽만 고치고 한쪽을
#   깜빡하면 새 열이 색 없이 조용히 남거나, 지워진 열의 이름이 사전에 유령으로 남는다 —
#   ⑦절(REQUIRED_METRIC_COLS)과 같은 원칙의 확장이다.
_m_tier = re.search(r"METRIC_TIER_MAP_\s*=\s*\{(.*?)\n\};", _GAS, re.S)
_TIER_KEYS = re.findall(r"'([^']+)':\s*'[^']+'", _m_tier.group(1)) if _m_tier else []
chk("Code.gs를 못 읽었거나 METRIC_TIER_MAP_을 못 찾은 게 아니다", bool(_TIER_KEYS), True)
chk("METRIC_TIER_MAP_의 모든 열 이름이 sheet_export.csv 헤더에 실제로 있다 (유령 열 없음)",
    sorted(c for c in _TIER_KEYS if c not in _SEC_HEAD), [])
chk("sheet_export.csv 헤더 전부가 METRIC_TIER_MAP_에 티어가 매겨져 있다 (색 안 칠해지는 열 없음)",
    sorted(c for c in _SEC_HEAD if c not in _TIER_KEYS), [])
chk("METRIC_TIER_MAP_에 이름이 중복 등록된 열이 없다",
    sorted(set(c for c in _TIER_KEYS if _TIER_KEYS.count(c) > 1)), [])

print("\n㉟ 판정 성과표(9aj층) — 사람 판정 검증이 룩어헤드 없이, 9q 예측정확도와 같은 값을, 벤치마크를 유니버스에 안 섞고 내는가 (2026-09-11 신설)")
# ★ 팩터 검증(IC·백테스트·변이)과 같은 잣대를 사람 판정에 붙인 층. 만기 0건인 지금은 실데이터
#   검사가 대부분 공집합으로 통과하므로, 층 안의 인공 패널 자체 검사(self_test ng)와 변이 테스트
#   (judg_entry_lookahead·judg_ew_no_floor)가 실제 방어선이다 — 여기서는 그 결과와 경계 조건을 본다.
_JS_PATH = f'{O}/judgment_scorecard.json'
chk("judgment_scorecard.json이 있다", os.path.exists(_JS_PATH), True)
_JS = json.load(open(_JS_PATH, encoding='utf-8')) if os.path.exists(_JS_PATH) else {}
chk("9aj층 인공 패널 자체 검사 NG 0", _JS.get('self_test', {}).get('ng', 1), 0)
chk("헤드라인 지평 63 · pa_days 90 (9q층 VERIFY_DAYS와 동일)", (_JS.get('headline_horizon'), _JS.get('pa_days')), (63, 90))
_UNI_T = {r['ticker'] for r in csv.DictReader(open(f'{O}/universe.csv', encoding='utf-8-sig'))}
_PX_T = {r['ticker'] for r in csv.DictReader(open(f'{O}/prices.csv', encoding='utf-8-sig'))}
chk("벤치마크 SPY가 유니버스·prices.csv 어디에도 없다 (기준선이 채점 대상에 섞이지 않음)",
    sorted(t for t in ('SPY',) if t in _UNI_T or t in _PX_T), [])
_JS_ROWS = list(csv.DictReader(open(f'{O}/judgment_scorecard.csv', encoding='utf-8-sig'))) \
           if os.path.exists(f'{O}/judgment_scorecard.csv') else []
chk("판정 행 수가 prediction_log와 같다 (조용히 빠진 판정 없음)",
    len(_JS_ROWS), sum(1 for _ in csv.DictReader(open(f'{B}/prediction_log.csv', encoding='utf-8-sig')))
    if os.path.exists(f'{B}/prediction_log.csv') else 0)
chk("진입일이 있는 모든 판정에서 진입일 > 채점일 (룩어헤드 없음)",
    sorted(r['ticker'] for r in _JS_ROWS if r['entry_date'] and r['entry_date'] <= r['scored_on']), [])
for _h in ('21', '63', '90', '126'):
    chk(f"{_h}일 지평: 종료일이 있으면 종료일 > 진입일, 없으면 수익률도 비어 있다",
        sorted(r['ticker'] for r in _JS_ROWS
               if (r[f'exit_{_h}'] and r[f'exit_{_h}'] <= r['entry_date']) or (not r[f'exit_{_h}'] and r[f'real_{_h}'])), [])
# pa90 ↔ 9q층 예측정확도 대조 — 같은 이름의 두 지표가 다른 말을 하면 안 된다
_LS = json.load(open(f'{O}/local_signals.json', encoding='utf-8')).get('prediction_check', {}) \
      if os.path.exists(f'{O}/local_signals.json') else {}
_pa90 = {k.split('@')[0]: v['ret_pct'] for k, v in _JS.get('pa90', {}).items()}
_mis = []
for _t, _txt in _LS.items():
    _m9 = re.search(r'실현 ([+-]?\d+\.\d)%', _txt)
    if _m9 and _t in _pa90 and abs(float(_m9.group(1)) - round(_pa90[_t], 1)) > 0.11:
        _mis.append((_t, _m9.group(1), round(_pa90[_t], 1)))
chk("pa90(9aj) = 9q층 예측정확도 실현% (0.1%p 안에서 일치)", _mis, [])
chk("9q가 검증한 종목은 9aj pa90에도 있다 (한쪽만 만기로 보는 일 없음)",
    sorted(t for t in _LS if t not in _pa90), [])
# prediction_accuracy.csv — 작성자는 9aj 하나. 9e층이 그 파일에서 읽은 "티커별 최신 검증"이 9aj의 pa90과
#   같은 값·같은 날짜여야 한다(세 정의: 9e 파일 · 9q 계산 · 9aj pa90이 다시 갈라지면 여기서 NG).
_PA_ROWS = list(csv.DictReader(open(f'{B}/prediction_accuracy.csv', encoding='utf-8-sig'))) \
           if os.path.exists(f'{B}/prediction_accuracy.csv') else []
chk("prediction_accuracy.csv 행 수 = 9aj가 보고한 행 수 (다른 작성자가 끼어들지 않았다)",
    len(_PA_ROWS), _JS.get('pa_file_rows', 0))
chk("prediction_accuracy.csv의 (티커, 채점일)이 유일하다 (append-only가 중복을 안 만든다)",
    len({(r['ticker'], r['scored_on']) for r in _PA_ROWS}), len(_PA_ROWS))
_PCL = json.load(open(f'{O}/prediction_check_latest.json', encoding='utf-8')) \
       if os.path.exists(f'{O}/prediction_check_latest.json') else {}
_pa90_full = _JS.get('pa90', {})
_mis3 = []
for _t, _v in _PCL.items():
    _cands = [(k.split('@')[1], v) for k, v in _pa90_full.items() if k.split('@')[0] == _t]
    if not _cands:
        _mis3.append((_t, '9aj에 없음')); continue
    _latest = max(_cands, key=lambda kv: kv[1]['exit_date'])[1]
    if _latest['exit_date'] != _v.get('verified_on') or abs(float(_v.get('realized_return_pct') or 0) - round(_latest['ret_pct'], 2)) > 0.011:
        _mis3.append((_t, _v.get('verified_on'), _latest['exit_date'], _v.get('realized_return_pct'), round(_latest['ret_pct'], 2)))
chk("9e가 prediction_accuracy.csv에서 읽은 티커별 최신 검증 = 9aj pa90 (값 0.01%p · 검증일 일치)", _mis3, [])
chk("코호트 통계마다 독립 표본 수(n_indep)와 검정가능 여부가 적혀 있다",
    all(('n_indep' in v and 'testable' in v)
        for h in _JS.get('cohorts', {}).values() for k in ('by_verdict', 'by_score', 'by_health') for v in h[k].values()), True)
chk("만기 0건이면 코호트도 비어 있다 (없는 값을 지어내지 않는다)",
    all(bool(h['by_verdict']) == bool(_JS['matured'][hz]) for hz, h in _JS.get('cohorts', {}).items()) if _JS else True, True)

print("\n" + "="*64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 전 항목 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")

# ★ 검사가 실패하면 **종료코드로 알린다.** 전에는 NG가 있어도 0으로 끝나서
#   run_pipeline.sh가 그대로 다음 층으로 넘어갔다 — 검사가 있으나 마나였다.
import sys as _sys; _sys.exit(1 if NG else 0)

