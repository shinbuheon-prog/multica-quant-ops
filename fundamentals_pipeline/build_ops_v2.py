# -*- coding: utf-8 -*-
"""운영(우선순위 큐) · 검수(데이터 신뢰도) 탭용 데이터 산출.

원칙 하나만 지킨다: **계산할 수 있는 신호만 점수에 넣는다.**
등급 변화와 신규 공시 감지는 주간 스냅샷 작업이 아직 한 번도 돌지 않아
기준선(baseline)이 없다. 그래서 점수에 넣지 않고 「기준선 대기」로 표시만 한다.
없는 신호를 0점으로 채워 넣으면 큐가 조용히 틀린 순서를 만든다.

★ 가격 배점 정정 (초판 → 2판)
초판은 「20일선 교차」에 25점을 줬다. 돌려보니 **24종목 중 18종목이 교차**했다.
거의 모두에게 주는 점수는 순위를 만들지 못한다 — 큐가 사실상 이벤트 점수만으로
정렬되고 있었다. 변별력이 있는 쪽은 이격도였다(−16.0% ~ +21.0%).
교차는 보조로 내리고 이격도를 주 신호로 올린다.
"""
import csv, math, json, datetime as dt
from collections import defaultdict, Counter

TODAY = dt.date(2026, 8, 28)
OK = NG = 0
def chk(name, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        good = abs(a - b) <= tol
        detail = f"  (계산 {a} vs 기대 {b}, 허용 {tol})"
    else:
        good = a == b
        detail = f"  ({a} vs {b})"
    print(("  OK " if good else "  NG ") + name + ("" if good else detail))
    OK += good; NG += (not good)

# ── 결산월 (_ir_registry.md §1)
FYE_MONTH = {'AAPL': 9, 'PANW': 7, 'MRVL': 1, 'COHR': 6, 'MUFG': 3}

# ── 구조적 결측: 회사가 그 항목을 아예 제시하지 않는다 (§4-1, §4-2)
#    적재 실패와 구분해야 한다. 이걸 섞으면 검수 화면이 늑대를 계속 외친다.
STRUCTURAL = {
    ('QS',   'revenue'):   '매출 전 단계 — 태그 자체가 없다',
    ('JNJ',  'op_income'): '손익계산서에 영업이익 소계 없음',
    ('MRK',  'op_income'): '손익계산서에 영업이익 소계 없음',
    ('BKR',  'op_income'): '손익계산서에 영업이익 소계 없음',
    ('COHR', 'op_income'): '손익계산서에 영업이익 소계 없음',
    ('HOOD', 'op_income'): '브로커 — 영업이익 소계 없음',
    ('MUFG', 'op_income'): 'IFRS — us-gaap 개념 무의미',
}

# ── 태그 함정 (§4-1, §4-2, §4-3). 자동화가 조용히 틀릴 수 있는 지점.
TAG_RISK = {
    'GLW':  ('높음', '표준 매출 태그가 HTTP 200인데 2018-09-30에 멈춰 있다. 상태코드만 보면 통과한다'),
    'HOOD': ('높음', '표준 매출 태그가 2021-06-30에 멈춰 있다 · 영업이익 태그 404'),
    'BE':   ('높음', 'EPS·자본·영업현금흐름 빈 응답 · 순이익 2023-12-31에서 멈춤'),
    'NVTS': ('높음', '자본 2023-12-31에서 멈춤 · 순이익이 10-K가 아닌 DEF 14A에서만 나온다'),
    'MUFG': ('높음', 'IFRS 태그 사용 — us-gaap 경로 전체가 무의미. 전량 수기'),
    'COHR': ('중간', 'FY2026 순이익 팩트가 아예 없다 (같은 접수번호가 매출·EPS·자본에는 있다)'),
    'NEE':  ('중간', '비표준 태그 RegulatedAndUnregulatedOperatingRevenue 필요'),
    'RMBS': ('중간', '비표준 태그 ...IncludingAssessedTax 필요 (다른 3개 전부 실패)'),
    'MRK':  ('중간', '매출은 Revenues · 영업이익 태그 404'),
    'COIN': ('중간', '매출은 Revenues · 2026 Q2가 매출/순이익/영업현금엔 있고 영업이익/EPS/자본엔 없다'),
    'PLUG': ('중간', '매출은 Revenues · 2026 Q2가 매출에만 적재됨'),
    'BKR':  ('중간', '영업이익 2024-12-31에서 멈춤 · EPS는 2024 이후 연간만'),
    'JNJ':  ('낮음', '영업이익 태그가 2015-03-29에서 멈춤 (회사가 소계를 안 둔다)'),
    'QS':   ('낮음', '매출 태그 없음 — 매출 전 단계라 정상이다'),
    'SPCX': ('높음', '비상장 — SEC 정기공시 경로 없음. 전량 수기'),
    'NTRA': ('낮음', '2026 Q2 접수번호가 자본에만 적재됐다'),
    'CRSP': ('낮음', '2026 Q2 접수번호가 EPS에만 적재됐다'),
    'LEU':  ('중간', '2026 Q2가 매출에만 적재 · 연결매출 태그 $154.5M과 세그먼트 합 ~$176M 불일치'),
}

# ── 미해결 항목 (리포트 §12 + 이후 발견분)
OPEN_ITEMS = {
    'GLW':  ['생명과학 세그먼트 2025 Q2 값이 원문에서 공란',
             '[3rd] D/E 0.71 vs SEC 산출 0.642 — 0.7이 루브릭 경계라 A/B 등급이 갈린다'],
    'COHR': ['우선주 배당 주당 환산이 $604 → $163로 어긋난다'],
    'AAPL': ['[3rd]가 이자보상배율을 제공하지 않는다'],
    'CRSP': ['[3rd]가 이자보상배율을 제공하지 않는다'],
    'PANW': ['[3rd] PER이 가격 불변인데 8/27 295.76 → 8/28 370.18로 튀었다'],
    'LEU':  ['연결 매출 태그 $154.5M vs 세그먼트 합산 ~$176M — 매출 수준을 쓰기 전에 대사 필요'],
}

# ── 가격 창 어긋남 (§4-6)
PRICE_SHIFTED = {'NTRA', 'RMBS', 'QS', 'CRSP', 'NVTS'}

# ── 실측 군집 (build_corr.py 임계 0.55 컷 결과)
# 임계 0.55와 0.65에서 결과가 동일하다 — 그 구간에서는 안정적이라는 뜻.
# 0.75로 느슨하게 하면 A와 B가 합쳐진다. 라벨에 서사를 붙이지 않는다.
CLUSTER = {
    'A': ['BE','BWXT','COHR','GLW','IONQ','LEU','MRVL','NVTS','ON','PLUG','QS','RMBS','VRT'],
    'B': ['COIN','CRSP','HOOD'],
    'C': ['JNJ','MRK'],
    'S': ['AAPL','BKR','MUFG','NEE','NTRA','PANW'],
    'X': ['SPCX'],
}
CLUSTER_INFO = {'A': ('군집 A', 13, 0.601), 'B': ('군집 B', 3, 0.614),
                'C': ('군집 C', 2, 0.453), 'S': ('단독', 6, None),
                'X': ('미분류', 1, None)}
CLUSTER_OF = {t: k for k, v in CLUSTER.items() for t in v}
MYSEC = {'AAPL':'soft','PANW':'soft','MRVL':'semi','ON':'semi','RMBS':'semi','NVTS':'semi',
         'JNJ':'heal','MRK':'heal','NTRA':'heal','CRSP':'heal',
         'MUFG':'fin','HOOD':'fin','COIN':'fin',
         'VRT':'infra','IONQ':'infra','GLW':'infra','COHR':'infra','SPCX':'infra',
         'NEE':'power','BKR':'power','BE':'power','LEU':'power','BWXT':'power',
         'QS':'power','PLUG':'power'}

# ═══════════════════════════════════════════════════════════ 1. 패널 → 결산 주기
PM = list(csv.DictReader(open('/home/claude/panel_merged.csv', encoding='utf-8-sig')))
by = defaultdict(list)
for r in PM:
    by[r['ticker']].append(r)

FIELDS = ['revenue', 'op_income', 'net_income', 'eps_diluted', 'ocf', 'equity']

def median(v):
    v = sorted(v); n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2

import re
ISO = re.compile(r'^\d{4}-\d{2}-\d{2}$')
# 날짜가 확정되지 않은 행 — 원문에서 분기말 일자를 못 읽은 전년 비교치.
# 지우지 않는다. 날짜 계산에서만 빼고, 검수 탭에 미해결로 올린다.
UNDATED = [(r['ticker'], r['period_end'], r['note']) for r in PM
           if not ISO.match(r['period_end'])]

EVENT = {}
for tk, rows in by.items():
    ends = sorted({dt.date.fromisoformat(r['period_end']) for r in rows
                   if ISO.match(r['period_end'])})
    last = ends[-1]
    gaps = [(ends[i] - ends[i - 1]).days for i in range(1, len(ends))]
    gaps = [g for g in gaps if 75 <= g <= 105]
    cad = int(round(median(gaps))) if gaps else 91
    nxt = last + dt.timedelta(days=cad)
    fye = FYE_MONTH.get(tk, 12)
    is_fy = (nxt.month == fye) or (nxt.month == fye % 12 + 1 and nxt.day <= 5)
    deadline = nxt + dt.timedelta(days=60 if is_fy else 40)
    EVENT[tk] = dict(last=last, cadence=cad, next_end=nxt, is_fy=is_fy,
                     deadline=deadline,
                     d_to_end=(nxt - TODAY).days,
                     d_to_deadline=(deadline - TODAY).days)

print("① 결산 주기 산출")
chk("종목 25개", len(EVENT), 25)
chk("주기 중앙값이 전부 분기 범위(75~105일)",
    all(75 <= v['cadence'] <= 105 for v in EVENT.values()), True)
chk("AAPL 다음 분기말이 9월 (회계연도 말)", EVENT['AAPL']['next_end'].month, 9)
chk("AAPL은 연간 → 기한 60일",
    (EVENT['AAPL']['deadline'] - EVENT['AAPL']['next_end']).days, 60)
chk("MRVL 최신 분기말 2026-05-02", EVENT['MRVL']['last'].isoformat(), '2026-05-02')
chk("MRVL 다음 분기말이 이미 지났다", EVENT['MRVL']['d_to_end'] < 0, True)
chk("PANW 최신 분기말 2026-04-30", EVENT['PANW']['last'].isoformat(), '2026-04-30')
chk("12월 결산 다수는 다음 분기말이 9/30 전후",
    EVENT['ON']['next_end'].month in (9, 10), True)

# ═══════════════════════════════════════════════════════════ 2. 가격 신호
px = defaultdict(dict)
for r in csv.DictReader(open('/home/claude/prices/all_prices.csv')):
    px[r['ticker']][r['date']] = float(r['close'])

PRICE = {}
for tk, series in px.items():
    ds = sorted(series)
    cl = [series[d] for d in ds]
    n = len(cl)
    ma50 = sum(cl) / n
    ma20 = [sum(cl[i - 19:i + 1]) / 20 for i in range(19, n)]      # 마지막 31개 시점
    tail = cl[19:]
    sign = [1 if tail[i] >= ma20[i] else -1 for i in range(len(ma20))]
    cross, cross_dir = None, ''
    for k in range(len(sign) - 1, max(len(sign) - 11, 0), -1):
        if sign[k] != sign[k - 1]:
            cross = len(sign) - 1 - k                              # 며칠 전
            cross_dir = '상향' if sign[k] > 0 else '하향'
            break
    ret = [math.log(cl[i] / cl[i - 1]) for i in range(1, n)]
    mu = sum(ret) / len(ret)
    sd = math.sqrt(sum((x - mu) ** 2 for x in ret) / (len(ret) - 1))
    PRICE[tk] = dict(last=cl[-1], ma50=ma50, ma20=ma20[-1],
                     disp=(cl[-1] / ma50 - 1) * 100,
                     ret5=(cl[-1] / cl[-6] - 1) * 100,
                     ret20=(cl[-1] / cl[-21] - 1) * 100,
                     vol=sd * math.sqrt(252) * 100,
                     cross=cross, cross_dir=cross_dir,
                     shifted=tk in PRICE_SHIFTED,
                     first=ds[0], lastd=ds[-1])

print("\n② 가격 신호")
chk("가격 있는 종목 24개 (SPCX 비상장 제외)", len(PRICE), 24)
chk("SPCX만 가격 없음", sorted(set(EVENT) - set(PRICE)), ['SPCX'])
chk("전 종목 50거래일", all(len(px[t]) == 50 for t in px), True)
# 제3자 게재 50일선과 대조 — 시계열 전체를 한 번에 검증하는 항등식
EXP = {'AAPL':311.53,'JNJ':257.47,'MRK':130.79,'PANW':341.63,'MRVL':230.01,'NEE':87.01,
       'GLW':171.65,'VRT':290.52,'HOOD':101.39,'BE':238.09,'BKR':59.33,'COHR':321.74,
       'COIN':160.11,'ON':89.09,'IONQ':43.20,'BWXT':177.10,'LEU':174.87,'PLUG':2.31,
       'MUFG':21.75}
bad50 = [t for t, v in EXP.items() if abs(PRICE[t]['ma50'] - v) > 0.05]
chk(f"50일선 항등식 {len(EXP)}종목 일치", bad50, [])
chk("이격도 = 종가/50일선−1 재계산",
    max(abs(PRICE[t]['disp'] - (PRICE[t]['last'] / PRICE[t]['ma50'] - 1) * 100)
        for t in PRICE), 0.0, 1e-9)
chk("20일선 교차 탐지 창은 10거래일",
    all(v['cross'] is None or 0 <= v['cross'] <= 10 for v in PRICE.values()), True)

# ═══════════════════════════════════════════════════════════ 3. 데이터 리스크
DATA = {}
for tk, rows in by.items():
    rows2 = sorted(rows, key=lambda r: r['period_end'])
    dated = [r for r in rows2 if ISO.match(r['period_end'])]
    latest = sorted(dated, key=lambda r: (r['period_end'],
                                          r.get('period_type') == 'Q'))[-1]
    missing, structural = [], []
    for f in FIELDS:
        if latest.get(f, '').strip():
            continue
        (structural if (tk, f) in STRUCTURAL else missing).append(f)
    prov = Counter(r['provenance'] for r in rows2)
    auto = prov.get('SEC XBRL 자동', 0)
    undated = [u for u in UNDATED if u[0] == tk]
    DATA[tk] = dict(n=len(rows2), latest=latest['period_end'], undated=len(undated),
                    latest_type=latest.get('period_type', ''),
                    zero_rev=latest.get('revenue', ''),
                    ni=float(latest['net_income']) if latest.get('net_income') else None,
                    auto=auto, manual=len(rows2) - auto,
                    auto_pct=auto / len(rows2) * 100,
                    missing=missing, structural=structural,
                    tag_risk=TAG_RISK.get(tk, ('낮음', '실측표에서 특이사항 없음')),
                    open_items=OPEN_ITEMS.get(tk, []) +
                        [f"분기말 일자 미확정 행 {u[1]} — 원문에서 날짜를 못 읽었다"
                         for u in undated],
                    price_shifted=tk in PRICE_SHIFTED)

print("\n③ 데이터 리스크 집계")
tot = sum(v['n'] for v in DATA.values())
chk("병합 패널 행 수 일치", tot, len(PM))
chk("자동 217건", sum(v['auto'] for v in DATA.values()), 217)
chk("수기 84건", sum(v['manual'] for v in DATA.values()), 84)
chk("MUFG는 전량 수기", DATA['MUFG']['auto'], 0)
chk("SPCX는 전량 수기", DATA['SPCX']['auto'], 0)
# ★ 초판 검사는 「QS 매출이 구조적 결측으로 분류되는가」를 물었다. 틀린 질문이었다.
#   QS 매출은 결측이 아니라 0.0으로 적재돼 있다. 매출 전 단계 회사의 정확한 표현이다.
#   검사를 사실에 맞춘다.
chk("QS 매출은 0.0으로 적재 (결측 아님)", float(DATA['QS']['zero_rev']), 0.0)
chk("구조적 결측 분류가 실제로 동작한다 — JNJ 영업이익",
    'op_income' in DATA['JNJ']['structural'], True)
chk("JNJ 영업이익은 적재실패로 세지 않는다",
    'op_income' in DATA['JNJ']['missing'], False)
chk("최신 행은 분기(Q) 행을 고른다 — QS 2026-06-30 중복 케이스",
    DATA['QS']['latest_type'], 'Q')
chk("QS 최신 분기 순이익은 누계(-199.0M)가 아니라 분기(-98.2M)",
    DATA['QS']['ni'], -98240000.0, 1)
chk("미해결 항목 총 7건", sum(len(v) for v in OPEN_ITEMS.values()), 7)
chk("날짜 미확정 행 2건 (JNJ 2Q25 · MRVL 1QFY26)", len(UNDATED), 2)
chk("미확정 행이 종목별 미해결에 편입됨",
    sum(v['undated'] for v in DATA.values()), 2)
chk("검수 대상 미해결 총 9건", sum(len(v['open_items']) for v in DATA.values()), 9)

# ═══════════════════════════════════════════════════════════ 4. 큐 점수
# 변동성 상위 4분위 경계 — 임의 상수를 쓰지 않고 표본에서 뽑는다.
_v = sorted(v['vol'] for v in PRICE.values())
VOL_Q3 = _v[int(len(_v) * 0.75)]

def score(tk):
    parts = []
    # ── E: 이벤트 (0~40)
    e = EVENT[tk]
    if e['d_to_deadline'] < 0:
        E, why = 40, f"법정기한 {abs(e['d_to_deadline'])}일 경과인데 패널에 없다"
    elif e['d_to_end'] <= 0:
        E, why = 25, f"{e['next_end']} 분기 종료 · 기한까지 D-{e['d_to_deadline']}"
    elif e['d_to_end'] <= 30:
        E, why = 15, f"분기말까지 D-{e['d_to_end']}"
    else:
        E, why = 0, f"분기말까지 D-{e['d_to_end']}"
    parts.append(('이벤트', E, why))
    # ── P: 가격 이탈 (0~35)
    p = PRICE.get(tk)
    if not p:
        parts.append(('가격', 0, '가격 시계열 없음(비상장)'))
        P = 0
    else:
        P, w = 0, []
        ad = abs(p['disp'])
        if ad >= 15:  P += 20; w.append(f"50일선 이격 {p['disp']:+.1f}% (큼)")
        elif ad >= 10: P += 14; w.append(f"50일선 이격 {p['disp']:+.1f}%")
        elif ad >= 5:  P += 7;  w.append(f"50일선 이격 {p['disp']:+.1f}%")
        if p['cross'] is not None and p['cross'] <= 3:
            P += 10; w.append(f"20일선 {p['cross_dir']} 교차 {p['cross']}거래일 전")
        elif p['cross'] is not None:
            P += 4;  w.append(f"20일선 {p['cross_dir']} 교차 {p['cross']}거래일 전")
        if p['vol'] >= VOL_Q3:
            P += 5; w.append(f"연율 변동성 {p['vol']:.0f}% (상위 4분위)")
        if not w: w.append(f"50일선 이격 {p['disp']:+.1f}% · 조용함")
        parts.append(('가격', P, ' · '.join(w)))
    # ── D: 데이터 리스크 (0~25)
    d = DATA[tk]
    D, w = 0, []
    if d['missing']:
        D += min(15, 5 * len(d['missing'])); w.append(f"최신 분기 미적재 {len(d['missing'])}개 항목")
    if d['tag_risk'][0] == '높음': D += 7; w.append('태그 함정 높음')
    elif d['tag_risk'][0] == '중간': D += 4; w.append('태그 함정 중간')
    if d['open_items']: D += 3; w.append(f"미해결 {len(d['open_items'])}건")
    if not w: w.append('특이사항 없음')
    parts.append(('데이터', D, ' · '.join(w)))
    return sum(x[1] for x in parts), parts

QUEUE = []
for tk in sorted(EVENT):
    s, parts = score(tk)
    QUEUE.append(dict(t=tk, score=s,
                      E=parts[0][1], Ew=parts[0][2],
                      P=parts[1][1], Pw=parts[1][2],
                      D=parts[2][1], Dw=parts[2][2]))
QUEUE.sort(key=lambda x: (-x['score'], x['t']))

print("\n④ 우선순위 큐")
chk("점수 0~100 범위", all(0 <= q['score'] <= 100 for q in QUEUE), True)
chk("합계 = E+P+D", all(q['score'] == q['E'] + q['P'] + q['D'] for q in QUEUE), True)
chk("내림차순 정렬", all(QUEUE[i]['score'] >= QUEUE[i+1]['score'] for i in range(len(QUEUE)-1)), True)
chk("SPCX 가격 점수 0", next(q for q in QUEUE if q['t'] == 'SPCX')['P'], 0)
_ncross = sum(1 for v in PRICE.values() if v['cross'] is not None)
chk(f"20일선 교차가 24종목 중 18종목 — 변별력 없음이 확인된다", _ncross, 18)
chk("변동성 상위 4분위 경계는 표본에서 산출", VOL_Q3 > 0, True)
# ★ 이 검사도 한 번 틀렸다. 「최대 35점」을 기대했는데 실제 최대는 29였다.
#   35점은 이격 큼 + 3일 내 교차 + 변동성 상위를 동시에 만족해야 나오고,
#   그런 종목이 이번 창에는 없다. **없는 결과를 기대값으로 박아 둔 검사**였다.
#   고쳐야 할 것은 배점이 아니라 검사다 — 변별력은 "폭"으로 재는 게 맞다.
_ps = [q['P'] for q in QUEUE if q['t'] != 'SPCX']
chk("가격 점수 폭 20점 이상 (변별력)", max(_ps) - min(_ps) >= 20, True)
chk("가격 점수 상한 규칙 준수 (≤35)", max(_ps) <= 35, True)
print()
print(f"  {'#':>2} {'티커':<6}{'점수':>5} {'E':>3}{'P':>3}{'D':>3}   사유")
for i, q in enumerate(QUEUE, 1):
    mark = '★' if i <= 8 else ' '
    print(f"  {i:>2}{mark}{q['t']:<6}{q['score']:>4} {q['E']:>3}{q['P']:>3}{q['D']:>3}   {q['Ew']}")

# ── 큐 컷: 상위 8종목 + 하드 이벤트(E≥25)는 무조건 포함
TOPN = 8
cut = [q['t'] for q in QUEUE[:TOPN]]
for q in QUEUE[TOPN:]:
    if q['E'] >= 25: cut.append(q['t'])
print(f"\n  이번 주 큐 {len(cut)}종목: " + ' · '.join(cut))
gap12 = QUEUE[0]['score'] - QUEUE[1]['score']
band = QUEUE[1]['score'] - QUEUE[10]['score']
print(f"  1위–2위 격차 {gap12}점 · 2~11위가 {band}점 안에 몰려 있다.")
print("  → 이벤트가 없는 주에는 큐 순서가 사실상 가격 이격도 순이 된다. 그렇게 읽어야 한다.")
chk("하드 이벤트 종목은 컷에 반드시 포함",
    all(q['t'] in cut for q in QUEUE if q['E'] >= 25), True)
chk("군집 배정이 25종목 전부", len(CLUSTER_OF), 25)
chk("군집 A 13종목", len(CLUSTER['A']), 13)
chk("군집 배정과 패널 종목이 일치", sorted(CLUSTER_OF), sorted(EVENT))
chk("SPCX만 미분류 (가격 시계열 없음)", CLUSTER['X'], ['SPCX'])

# ═══════════════════════════════════════════════════════════ 5. 저장
out = dict(
    generated=TODAY.isoformat(),
    queue=QUEUE,
    event={k: {kk: (vv.isoformat() if isinstance(vv, dt.date) else vv)
               for kk, vv in v.items()} for k, v in EVENT.items()},
    price={k: {kk: (round(vv, 4) if isinstance(vv, float) else vv)
               for kk, vv in v.items()} for k, v in PRICE.items()},
    data=DATA,
    undated=UNDATED,
    cluster=CLUSTER, cluster_of=CLUSTER_OF,
    cluster_info={k: list(v) for k, v in CLUSTER_INFO.items()},
    mysec=MYSEC,
    cut=cut, gap12=gap12, band=band, vol_q3=round(VOL_Q3, 2),
    ncross=_ncross,
)
json.dump(out, open('/home/claude/ops_data.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 전 항목 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print("  저장: ops_data.json")


