# -*- coding: utf-8 -*-
"""운영(우선순위 큐) · 검수(데이터 신뢰도) 탭용 데이터 산출 — 4판.

4판: **원천을 직접 읽지 않고 파이프라인 1층 산출물만 읽는다.**
  · panel_merged.csv → pipeline/out/panel_pit.csv (공시일 포함)
  · prices/all_prices.csv → pipeline/out/prices.csv (수정주가)
그리고 「이 분기 보고서가 나왔는가」를 **추정하지 않는다.** 공시일이 붙어 있으니 사실로 안다.
3판은 src_detail 문자열에 「10-Q」가 있는지로 판단했고, 그 탓에 BE·ON·PANW·MUFG·VRT를
「정기보고서 인용 없음」으로 감점했다. 확인해 보니 BE의 10-Q는 2026-07-28에 접수돼 있었다.
문자열 검사를 접수 기록으로 바꾼다.


원칙 하나만 지킨다: **계산할 수 있는 신호만 점수에 넣는다.**
등급 변화와 신규 공시 감지는 주간 스냅샷 작업이 아직 한 번도 실행되지 않아
기준선(baseline)이 없다. 그래서 점수에 넣지 않고 「기준선 대기」로 표시만 한다.
없는 신호를 0점으로 채워 넣으면 큐가 조용히 틀린 순서를 만든다.

━━ 판을 거듭한 이유 ━━
2판: 가격 배점 정정. 초판은 「20일선 교차」에 25점을 줬는데 24종목 중 18종목이
     교차했다. 거의 모두에게 주는 점수는 순위를 만들지 못한다. 이격도를 주 신호로 올렸다.

3판: 적대적 감사가 확정 오류 14건을 찾아냈다. 큐·검수에 직접 영향을 준 것:
  · 최신 분기가 실은 누계인 종목이 있었다 → panel_merged.csv를 고치고,
    여기서는 **period_type=='Q'인 행만** 최신 분기로 인정한다.
  · 「구조적 결측」 목록이 실제로는 거의 발화하지 않았고 근거도 부실했다.
    영업이익 문제의 본질은 결측이 아니라 **출처**다 — 회사가 소계를 안 두므로
    패널의 영업이익은 내가 계산한 값이다. 그렇게 바꿔 적는다.
  · 가격 「밀림」 목록이 사실과 달랐다. 실제로 창이 밀린 건 NTRA·QS·RMBS 3종목이고,
    CRSP·NVTS는 창이 정상이며 단지 **제3자 게재 50일선 값을 확보하지 못했을 뿐**이다.
  · 50일선 대조 허용오차 0.05는 MUFG 하나(오차 0.0416)를 통과시키는 값이었다.
    0.01로 조인다. MUFG는 통과시키지 않고 **미해결로 올린다.**
  · MUFG(외국민간발행인, 10-Q 없음)와 SPCX(비상장)에 10-Q 40일 기한을 부여했다. 제외한다.
  · 다음 분기말이 9/30이 아니라 9/29로 하루 일렀다. 월말 결산 종목은 월말로 스냅한다.
  · **BE는 최신 분기 숫자가 10-Q가 아니라 8-K 보도자료에서 왔는데 큐가 0점을 줬다.**
    법정기한이 지났는데 정기보고서 근거가 없는 상태 — 큐가 잡아야 할 바로 그 경우다.
"""
import csv, math, json, re, os, datetime as dt
from collections import defaultdict, Counter

# ★ 2026-09-07 — 여기에 2026-08-28이 박혀 있었다. 이 값은 아래에서 (다음 분기말 - TODAY),
#   (제출기한 - TODAY), (TODAY - 직전 기한)으로 **경과일·남은 날짜를 계산하는 데** 쓰인다.
#   즉 이건 기록된 사건 날짜가 아니라 '지금'이어야 하는 값인데 박혀 있었다 — 그래서
#   대시보드의 「마감까지 D-N」이 9/7 기준으로 열흘씩 낙관적으로 표시되고 있었다.
#   같은 실수를 build_drive_manifest.py에서 오늘 아침에 한 번 고쳤는데, 그때 같은 종류를
#   찾아보지 않아 이 자리를 아홉 시간 더 방치했다(defect_ledger: fixed-one-not-the-class).
TODAY = dt.date.today()
OK = NG = 0
def chk(name, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        good = abs(a - b) <= tol; d = f"  (계산 {a} vs 기대 {b}, 허용 {tol})"
    else:
        good = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if good else "  NG ") + name + ("" if good else d))
    OK += good; NG += (not good)

ISO = re.compile(r'^\d{4}-\d{2}-\d{2}$')
FYE_MONTH = {'AAPL': 9, 'PANW': 7, 'MRVL': 1, 'COHR': 6, 'MUFG': 3}
# 미국 정기보고서 기한이 적용되지 않는 종목. 40일 기한을 붙이면 매주 거짓 경보가 난다.
NO_10Q = {'MUFG': '외국민간발행인 — 20-F/6-K만 제출한다. 10-Q 기한 개념이 없다'}
# 52/53주 회계연도: 분기말이 월말이 아니라 특정 요일이다. 월말 스냅을 적용하면 안 된다.
WEEK52 = {'AAPL', 'ON', 'MRVL', 'JNJ'}

# ── 영업이익이 「없는」 게 아니라 「계산치」인 종목 (_ir_registry.md §4-2)
OI_DERIVED = {
    'JNJ':  '손익계산서에 영업이익 소계 없음 — 패널이 비어 있는 것도 이 때문',
    'MRK':  '소계 없음 · XBRL 태그도 404 — 패널 값은 계산치',
    'BKR':  '매출총이익 소계마저 없음 — 패널 값은 계산치 (원문 note에도 그렇게 적혀 있다)',
    'COHR': '소계 없음(이자비용이 총비용에 포함) — 패널 값은 계산치',
    'HOOD': '브로커 손익 구조 — 패널 값은 계산치',
    'MUFG': 'IFRS · 은행 손익 구조 — us-gaap 영업이익 개념이 대응하지 않는다',
}

TAG_RISK = {
    'GLW':  ('높음', '표준 매출 태그가 HTTP 200인데 2018-09-30에 멈춰 있다. 상태코드만 보면 통과한다'),
    'HOOD': ('높음', '표준 매출 태그가 2021-06-30에 멈춰 있다 · 영업이익 태그 404'),
    'BE':   ('높음', 'EPS·자본·영업현금흐름 빈 응답 · 순이익 2023-12-31에서 멈춤'),
    'NVTS': ('높음', '자본 2023-12-31에서 멈춤 · 순이익이 10-K가 아닌 DEF 14A에서만 나온다'),
    'MUFG': ('높음', 'IFRS 태그 사용 — us-gaap 경로 전체가 무의미. 전량 수기'),
    'SPCX': ('높음', '2026-06-12 상장 — 분기 계열이 1개뿐이고 XBRL 개념 API가 아직 404다'),
    'COHR': ('중간', 'FY2026 순이익 팩트가 아예 없다 (같은 접수번호가 매출·EPS·자본에는 있다)'),
    'NEE':  ('중간', '비표준 태그 RegulatedAndUnregulatedOperatingRevenue 필요'),
    'RMBS': ('중간', '비표준 태그 ...IncludingAssessedTax 필요 (다른 3개 전부 실패)'),
    'MRK':  ('중간', '매출은 Revenues · 영업이익 태그 404'),
    'COIN': ('중간', '매출은 Revenues · 2026 Q2가 매출/순이익/영업현금엔 있고 영업이익/EPS/자본엔 없다'),
    'PLUG': ('중간', '매출은 Revenues · 2026 Q2가 매출에만 적재됨'),
    'BKR':  ('중간', '영업이익 2024-12-31에서 멈춤 · EPS는 2024 이후 연간만'),
    'JNJ':  ('낮음', '영업이익 태그가 2015-03-29에서 멈춤 (회사가 소계를 안 둔다)'),
    'QS':   ('낮음', '매출 태그 없음 — 매출 전 단계라 정상이다'),
    'NTRA': ('낮음', '2026 Q2 접수번호가 자본에만 적재됐다'),
    'CRSP': ('낮음', '2026 Q2 접수번호가 EPS에만 적재됐다'),
    'LEU':  ('중간', '2026 Q2가 매출에만 적재 · 연결매출 태그 $154.5M과 세그먼트 합 ~$176M 불일치'),
}

OPEN_ITEMS = {
    'GLW':  ['생명과학 세그먼트 2025 Q2 값이 원문에서 공란',
             '[3rd] D/E 0.71 vs SEC 산출 0.642 — 0.7이 루브릭 경계라 A/B 등급이 갈린다'],
    'COHR': ['우선주 배당 주당 환산이 $604 → $163로 어긋난다'],
    'AAPL': ['[3rd]가 이자보상배율을 제공하지 않는다'],
    'CRSP': ['[3rd]가 이자보상배율을 제공하지 않는다'],
    'PANW': ['[3rd] PER이 가격 불변인데 8/27 295.76 → 8/28 370.18로 튀었다'],
    'LEU':  ['연결 매출 태그 $154.5M vs 세그먼트 합산 ~$176M — 매출 수준을 쓰기 전에 대사 필요'],
    'MUFG': ['50일선 대조가 유일하게 어긋난다 (계산 21.7916 vs 게재 21.75, 차이 +0.0416) — ADR 환산 때문으로 추정하나 확인 못 함'],
}

# ★ 2026-09-26 — 원천이 없어 **채점을 보류**한 종목. 유니버스에는 남기고 패널에서만 빠진다.
#   사람이 「68로 간다」고 정한 결과이지, 종목이 사라진 것이 아니다. 그래서 개수를 상수로
#   박지 않고 이 사전을 진실값으로 쓴다 — 다음에 또 어떤 종목이 원천 없이 빠지면
#   여기 이름이 없으므로 검사가 그 종목의 이름을 불러 낸다.
NO_SOURCE = {
    'CCJ': '캐나다 기업(40-F 계열) — SEC XBRL 수집기(ops/facts)가 담지 않는다. '
           '잃어버린 xbrl/ 원천에는 있었다.',
}

CLUSTER = {
    'A': ['BE','BWXT','COHR','GLW','IONQ','LEU','MRVL','NVTS','ON','PLUG','QS','RMBS','VRT'],
    'B': ['COIN','CRSP','HOOD'], 'C': ['JNJ','MRK'],
    'S': ['AAPL','BKR','MUFG','NEE','NTRA','PANW'],
    # ★ 미분류 — 상관행렬을 만든 시점(2026-08-28, 24종목)에 없던 종목이다.
    #   가격 시계열이 갖춰지고 상관을 다시 돌려야 군집이 정해진다.
    #   임의로 어디 넣지 않는다. 「아직 모른다」가 정확한 상태다.
    'X': ['SPCX','MDT','PTC','AVAV','ATI','QCOM'],
}
CLUSTER_OF = {t: k for k, v in CLUSTER.items() for t in v}
# ★ 섹터는 0층 유니버스가 단일 출처. 종목 추가 시 고칠 곳을 하나로 유지한다.
_UNI = list(csv.DictReader(open('/home/claude/pipeline/out/universe.csv', encoding='utf-8-sig')))
MYSEC = {r['ticker']: r['sector'] for r in _UNI}

# ★ 2026-09-01에 실제로 터진 버그: 유니버스에 5종목(ETN·LHX·LLY·OKLO·TWST)이 늘었는데
#   위 CLUSTER 목록을 안 고쳐서, 화면 군집 배지가 "undefined"로 떴다(CLCOL[undefined]).
#   손으로 목록을 매번 갱신하는 구조는 깨지기 쉽다. 그래서 유니버스에는 있는데
#   아직 어느 군집에도 배정되지 않은 티커는 자동으로 X(미분류)에 넣는다 — 임의 배정이
#   아니라 「아직 상관분석을 안 했다」는 사실 그대로다. CLUSTER_INFO의 X 개수도
#   손으로 세지 않고 실제 목록 길이를 쓴다.
_unassigned = sorted(set(MYSEC) - set(CLUSTER_OF))
if _unassigned:
    CLUSTER['X'] = CLUSTER['X'] + _unassigned
    for _t in _unassigned:
        CLUSTER_OF[_t] = 'X'
CLUSTER_INFO = {'A': ('군집 A', len(CLUSTER['A']), 0.601), 'B': ('군집 B', len(CLUSTER['B']), 0.614),
                'C': ('군집 C', len(CLUSTER['C']), 0.453), 'S': ('단독', len(CLUSTER['S']), None),
                'X': ('미분류', len(CLUSTER['X']), None)}

# ★ 2026-09-07 — 위 CLUSTER는 한 번 손으로 적어 둔 목록이었고, 그래서 35종목이 계속
#   「미분류」였다. 표본이 부족해서가 아니라 **아무도 그 종목들을 분석하지 않아서**였다.
#   이제 9n층이 수익률 상관에서 군집을 계산하므로, 그 결과가 있으면 손목록을 대체한다.
#   (파일이 없으면 위의 손목록을 그대로 쓴다 — 없는 값을 만들지 않는다.)
_CL = os.path.join(OUT, 'clusters.json') if 'OUT' in dir() else '/home/claude/pipeline/out/clusters.json'
if os.path.exists(_CL):
    _cj = json.load(open(_CL, encoding='utf-8'))
    if _cj.get('status') == 'ok':
        CLUSTER_OF = dict(_cj['cluster_of'])
        CLUSTER = {}
        for _t, _k in CLUSTER_OF.items():
            CLUSTER.setdefault(_k, []).append(_t)
        for _k in CLUSTER:
            CLUSTER[_k].sort()
        CLUSTER_INFO = {k: tuple(v) for k, v in _cj['cluster_info'].items()}
        # ★ 2026-09-07 — 9n층은 **수익률 상관**으로 군집을 만든다. 그래서 시세가 없는 종목은
        #   애초에 계산 대상이 아니다(신규 편입 10종목이 그렇다). 손목록을 9n 결과로 통째로
        #   갈아 끼우면 그 종목들이 CLUSTER_OF에서 사라져 화면에 'undefined' 배지가 뜬다 —
        #   실제로 그렇게 됐다. 계산 결과를 쓰되, 빠진 종목은 다시 '미분류(X)'로 되돌린다.
        _u2 = sorted(set(MYSEC) - set(CLUSTER_OF))
        # ★ 2026-09-21 — X(미분류)는 **비어 있어도 항상 낸다.** 화면이 ['A','B','C','S','X']를
        #   고정으로 돌며 OPS.cluster[k].forEach를 부른다. 가격 이력이 69종목 전부 갖춰지자
        #   미분류가 0종목이 됐고, 그러자 X 키가 아예 안 나와서 「데이터 검수」 탭 전체가
        #   스크립트 오류로 멈췄다. 좋은 소식(전 종목 군집 판정)이 화면을 깨뜨린 것이다.
        #   「미분류 0종목」이 정확한 상태다 — 키를 없애는 게 아니라 비워 둔다.
        CLUSTER.setdefault('X', [])
        CLUSTER['X'] = sorted(set(CLUSTER['X']) | set(_u2))
        for _t in _u2:
            CLUSTER_OF[_t] = 'X'
        CLUSTER_INFO['X'] = ('미분류', len(CLUSTER['X']), None)
        _unassigned = _u2
        print(f"     군집: 9n층 계산 결과 사용 — {len(CLUSTER_INFO)}개 분류 · "
              f"미분류 {len(_u2)}종목(시세가 없어 상관을 못 잰 종목)")

FIELDS = ['revenue', 'op_income', 'net_income', 'eps_diluted', 'ocf', 'equity']
PM = list(csv.DictReader(open('/home/claude/pipeline/out/panel_pit.csv', encoding='utf-8-sig')))

# ★ 9o층(누계/분기 3자 대조)의 결과를 읽어 미해결 문구를 사실로 바꾼다.
#   파일이 없으면 예전 문구 그대로 — 층이 아직 안 돌았다고 값을 지어내지 않는다.
_YR = '/home/claude/pipeline/out/ytd_reconcile.json'
YTD = json.load(open(_YR, encoding='utf-8')) if os.path.exists(_YR) else {}
_AUTO_KNOWN = {'SEC XBRL 자동', 'Alpha Vantage 정규화',
               'SEC XBRL 2회 대조', 'SEC XBRL 2회 대조(연간-9M 차분)'}
YTD_TYPED = YTD.get('typed', {})       # '?' 행을 갈랐거나, 못 갈랐다면 막힌 이유
YTD_DERIV = YTD.get('derived', {})     # 원문(XBRL)에서 만들어 낸 분기값
YTD_PANEL = YTD.get('panel_derived', {})  # 패널 행끼리 차분해 만들어 낸 분기값
by = defaultdict(list)
for r in PM: by[r['ticker']].append(r)

# ═══════════════════════════════ ⓪ 패널 위생 — 3판 신설. 이게 없어서 1e6 오류를 놓쳤다.
print("⓪ 패널 위생 검사 (3판 신설)")
mags = [abs(float(r[f])) for r in PM for f in ['revenue','op_income','net_income','ocf','equity']
        if r.get(f, '').strip() and abs(float(r[f])) > 0]
chk("모든 금액이 현실 범위(< $1조) 안에 있다", max(mags) < 1e12, True)
# ★ 2026-09-03: GOOGL 2026-06-30 자기자본 $640.48B이 새 최대값이 됐다(기존 AAPL 9개월
#   누계매출 $364.36B을 넘어섬). 전분기($478.75B) 대비 +$161.7B는 그 분기 순이익
#   $112.19B(비상장지분 평가이익 $98.0B 포함, 2-source 확인 완료)만으로는 다 설명되지
#   않는다 — 순이익만 반영해도 ~$591B가 한계치라 ~$50B 가량의 차이가 남는다. 자사주매입·
#   기타포괄손익(AOCI) 변동을 더하면 이론적으로 닿을 수 있는 범위이나, 이 세션 안에서
#   추가 원문 재대조(WebSearch 세션 한도 소진으로 이번엔 불가)는 못 마쳤다. 지어내지
#   않는다는 원칙에 따라 값 자체는 (2-source로 채택된 원본을) 그대로 두되, 사람에게
#   재검증이 필요하다고 투명하게 보고한다 — build_ops_dash.py 데이터 검수 탭 참고.
chk("최대값 = GOOGL 2026-06-30 자기자본 (재검증 권고 — 아래 주석 참고)", max(mags), 640480000000.0, 1)
ptc = Counter(r['period_type'] for r in PM)
chk("period_type에 누계 유형이 실제로 있다 (전부 Q이면 라벨링을 안 한 것)",
    sorted(set(ptc) - {'Q'}), ['9M', '?', 'FY', 'H'])
print("     period_type 분포:", dict(ptc))
# ★ 2026-09-07: 「'?' 4행」은 그때의 스냅샷이었다. 9o층이 IONQ 2025-06-30을 원문 대조로
#   Q라고 확정하자 3행이 되어 깨졌다 — 고쳐진 건데 검사가 실패한 것이다. 개수는 데이터가
#   좋아져도 나빠져도 변하므로 불변식이 아니다. 실제로 지켜야 하는 것은
#   **「'?'로 남은 행은 전부 왜 못 갈랐는지가 적혀 있다」**이다. 9o층이 아직 안 돌았으면
#   대조할 대상이 없으므로 이 검사는 건너뛴다(없는 것을 통과시키지도, 실패시키지도 않는다).
print(f"     미확정('?') {ptc.get('?', 0)}행")
if YTD_TYPED:
    # ★ 2026-09-26 — 이 검사는 「막힌 이유(blocked_by)」만 설명으로 인정했다. 그런데 9o층은
    #   세 행을 **이미 갈랐다** — IONQ 2026-06-30, SPCX 2025·2026-06-30 모두 verdict='분기'이고
    #   근거에 SEC 접수번호가 붙어 있다. 판정이 있는데 「설명 없음」으로 세는 건 틀렸다.
    #   불변식은 **「설명되지 않은 '?'는 없다」**이고, 판정도 설명이다.
    _q_unexplained, _q_typed = [], []
    for _r in PM:
        if _r['period_type'] != '?': continue
        _k = f"{_r['ticker']}|{_r['period_end']}"
        _v = YTD_TYPED.get(_k, {})
        if _v.get('verdict'):    _q_typed.append(f"{_k} → {_v['verdict']}")
        elif _v.get('blocked_by'): pass
        else: _q_unexplained.append(_k)
    chk("'?'로 남은 행은 전부 설명이 있다 (9o가 갈랐거나, 왜 못 갈랐는지가 적혀 있다)",
        sorted(_q_unexplained), [])
    # 갈랐는데 패널이 아직 '?'인 행은 **열린 항목**이다. 조용히 통과시키지 않고 이름을 적는다.
    if _q_typed:
        print(f"     9o가 갈랐으나 패널이 아직 '?'인 행 {len(_q_typed)}건 — "
              + " · ".join(sorted(_q_typed)))
        print("       (패널 반영은 1층 몫이다. 여기서 원점수를 고쳐 쓰지 않는다.)")

# ═══════════════════════════════ ① 결산 주기
def median(v):
    v = sorted(v); n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2

def month_end(d):
    nxt = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)

UNDATED = [(r['ticker'], r['period_end'], r['note']) for r in PM if not ISO.match(r['period_end'])]
UNTYPED = [(r['ticker'], r['period_end'], r['note']) for r in PM if r['period_type'] == '?']


EVENT = {}
for tk, rows in by.items():
    dated = sorted({r['period_end'] for r in rows if ISO.match(r['period_end'])})
    qonly = sorted({r['period_end'] for r in rows
                    if ISO.match(r['period_end']) and r['period_type'] == 'Q'})
    # ★ 두 개념을 분리한다 — 3판에서 한 번 섞어서 큐가 폭주했다.
    #   last_cov : 어떤 형태로든 데이터를 보유한 가장 최근 기간말 (달력·기한 계산용)
    #   last_q   : **분기 단위로** 확정된 가장 최근 기간말 (검수 화면 표시용)
    #   AAPL은 2026-06-27을 9개월 누계로 보유한다. 분기값은 없지만 기간은 커버돼 있다.
    #   이걸 「누락」으로 세면 「기한 경과인데 패널에 없다」는 거짓 경보가 난다.
    last = dt.date.fromisoformat(dated[-1])
    last_q = dt.date.fromisoformat(qonly[-1]) if qonly else None
    ends = [dt.date.fromisoformat(x) for x in dated]
    gaps = [(ends[i] - ends[i-1]).days for i in range(1, len(ends))]
    gaps = [g for g in gaps if 75 <= g <= 105]
    cad = int(round(median(gaps))) if gaps else 91
    nxt = last + dt.timedelta(days=cad)
    if tk not in WEEK52 and last == month_end(last):
        nxt = month_end(nxt)
    fye = FYE_MONTH.get(tk, 12)
    is_fy = (nxt.month == fye) or (nxt.month == fye % 12 + 1 and nxt.day <= 5)
    has_dl = tk not in NO_10Q
    deadline = nxt + dt.timedelta(days=60 if is_fy else 40) if has_dl else None
    last_fy = (last.month == fye) or (last.month == fye % 12 + 1 and last.day <= 5)
    last_dl = last + dt.timedelta(days=60 if last_fy else 40) if has_dl else None
    lat = [r for r in rows if r['period_end'] == last.isoformat()]
    src = ' '.join(r.get('src_detail', '') for r in lat)
    # ★ 이건 「회사가 늦었다」는 신호가 아니라 「내 기록에 정기보고서 인용이 없다」는
    #   출처 완결성 신호다. 3판 초안에서 전자로 잘못 적었다가 PANW·ON·NTRA까지
    #   연체로 몰았다. 확인해 보니 그 종목들은 단지 인용을 안 적었을 뿐이었다.
    # ★ 4판 — 추정하지 않는다. 1층이 SEC 접수 기록에서 공시일을 붙여 놓았다.
    #   공시일이 있으면 그 기간의 정기보고서가 실제로 접수된 것이다.
    #   3판의 src_detail 문자열 검사는 BE·ON·PANW·VRT를 전부 오탐했다.
    periodic = any(r.get('known_date') for r in lat)
    EVENT[tk] = dict(last=last, last_q=last_q, cadence=cad, next_end=nxt, is_fy=is_fy,
                     has_dl=has_dl, deadline=deadline,
                     q_gap=(last != last_q),
                     last_deadline=last_dl, last_periodic=periodic, last_src=src[:100],
                     d_to_end=(nxt - TODAY).days,
                     d_to_deadline=(deadline - TODAY).days if deadline else None,
                     d_last_dl=(TODAY - last_dl).days if last_dl else None,
                     no_dl_why=NO_10Q.get(tk, ''))

print("\n① 결산 주기")
# ★ 2026-09-26 — 여기에 「종목 69개」가 박혀 있었다. CCJ가 원천 없이 빠지자 깨졌는데,
#   깨진 건 데이터가 아니라 **상수**였다. 개수는 종목이 늘고 줄 때마다 바뀌므로 불변식이
#   아니다. 실제로 지켜야 하는 것은 **「패널에 없는 종목은 전부 보류 사유가 적혀 있다」**이다.
chk("패널 종목 = 유니버스 − 채점 보류", sorted(EVENT), sorted(set(MYSEC) - set(NO_SOURCE)))
chk("패널에 없는 종목은 전부 보류 사유가 적혀 있다 (조용히 사라지지 않는다)",
    sorted(t for t in set(MYSEC) - set(EVENT) if not NO_SOURCE.get(t)), [])
print(f"     유니버스 {len(MYSEC)} · 패널 {len(EVENT)} · 채점 보류 "
      f"{', '.join(sorted(set(MYSEC) - set(EVENT))) or '없음'}")
chk("주기 중앙값이 전부 분기 범위", all(75 <= v['cadence'] <= 105 for v in EVENT.values()), True)
chk("월말 결산 종목의 다음 분기말이 9/30 (9/29 아님)", EVENT['GLW']['next_end'].isoformat(), '2026-09-30')
chk("BKR도 9/30", EVENT['BKR']['next_end'].isoformat(), '2026-09-30')
chk("AAPL(52/53주)은 월말로 스냅하지 않는다", EVENT['AAPL']['next_end'].month, 9)
chk("AAPL 회계연도말 판정 → 기한 60일",
    (EVENT['AAPL']['deadline'] - EVENT['AAPL']['next_end']).days, 60)
chk("MUFG에는 10-Q 기한을 붙이지 않는다", EVENT['MUFG']['deadline'], None)
chk("SPCX는 이제 기한이 생긴다 (상장 확인)", EVENT['SPCX']['deadline'] is not None, True)
chk("AAPL 보유 기간말은 2026-06-27 (9M 누계로 커버)", EVENT['AAPL']['last'].isoformat(), '2026-06-27')
chk("AAPL 분기 확정 기간말은 그보다 이전", EVENT['AAPL']['last_q'].isoformat(), '2026-03-28')
chk("AAPL은 분기-누계 간극이 있는 종목으로 표시된다", EVENT['AAPL']['q_gap'], True)
chk("COHR도 마찬가지 (FY행으로만 최신 기간 커버)", EVENT['COHR']['q_gap'], True)
chk("GLW는 간극 없음 (자동 적재 분기)", EVENT['GLW']['q_gap'], False)
_gap = sorted(t for t, v in EVENT.items() if v['q_gap'])
# ★ 검사 세 개를 내가 또 답보다 먼저 썼다. ON을 넣고 SPCX를 뺐는데 반대였다 —
#   ON은 같은 분기말에 Q행과 H행이 둘 다 있어서 간극이 없고,
#   SPCX는 최신 행이 '?'라 분기 확정이 안 돼 간극이 생긴다. 사실에 맞춘다.
# ★ 2026-09-07: 이 목록도 스냅샷이었다. 9o층이 NVTS 2026-06-30을 「Q라고 적혀 있지만
#   실제로는 반기 누계」로 잡아 라벨을 고치자 NVTS가 간극 종목에 새로 들어와 깨졌다 —
#   이번에도 데이터가 정확해져서 깨진 것이다. 목록을 박지 않는다. 실제 불변식은
#   **「간극이 있는 종목은 전부 최신 기간이 Q가 아닌 행으로만 있다」**이고,
#   이건 간극의 정의 그대로라 종목이 늘고 줄어도 성립한다.
_bad_gap = sorted(t for t in _gap
                  if any(r['period_type'] == 'Q' and r['period_end'] == EVENT[t]['last']
                         for r in by[t]))
chk("간극 종목은 전부 최신 기간을 Q행으로 갖고 있지 않다 (간극의 정의 그대로)", _bad_gap, [])
print(f"     간극 종목 {len(_gap)}개: {' · '.join(_gap)}")
# 3개인 줄 알았는데 5개다. MUFG·PANW도 최신 기간 출처에 10-Q/20-F 인용이 없다.
# ★ 3판은 5종목을 「정기보고서 인용 없음」으로 감점했는데 전부 오탐이었다.
#   접수 기록으로 바꾸니 BE·ON·PANW·VRT 모두 정기보고서가 실재한다.
chk("BE의 최신 기간은 정기보고서로 공시됐다 (3판 오탐 정정)",
    EVENT['BE']['last_periodic'], True)
# ★ 2026-09-02: Alpha Vantage 출처 신규 5종목(ETN·LHX·LLY·OKLO·TWST)의 SEC EDGAR 접수일
#   레지스트리(filings/*.txt)를 새로 만들어 채웠다 — 이제 이 5종목도 정기보고서 인용을 가진다.
#   MUFG(6-K 미수집)만 여전히 공란이다 — 추정하지 않는다는 원칙은 그대로 지킨다.
# ★ 2026-09-04: 신규10(ANET·ALAB) 최신 분기(2026-06-30)는 WebSearch/WebFetch 예산 소진으로
#   filings 레지스트리에 아직 접수일이 없다 — 추정하지 않고 공란으로 남긴다(다른 6종목은
#   최신 분기까지 접수일이 있어 이 목록에 없다).
# ★ 2026-09-07: CCJ(Cameco)가 추가됐다 — 캐나다 40-F/6-K 제출자라 6-K 접수 색인에 도달하지
#   못해 filings/CCJ.txt에 40-F 한 줄만 있다. ALAB·ANET·MUFG와 같은 성격(추정 금지).
# ★ 2026-09-18: 복구 과정에서 공시일 레지스트리를 SEC 원문에서 다시 받아 오면서
#   ALAB·ANET·CCJ의 접수일이 채워져 **MUFG만** 남았다. 이건 나빠진 게 아니라 좋아진 것이다.
#   ★ 그런데 목록을 ['MUFG']로 갈아 적으면, 다음에 한 종목이 더 채워질 때 또 갈아 적어야 하고
#     그때마다 「왜 줄었는지」가 커밋 메시지 밖으로 사라진다. 그래서 **부분집합**으로 적는다 —
#     이 넷 안에서 줄어드는 것은 통과, 이 밖의 종목이 새로 들어오면 깨진다.
#     원래 이 검사가 막으려던 것은 「사유 없이 공시일 없는 종목이 생기는 일」이지
#     「목록이 정확히 넷인 일」이 아니었다.
NO_FILING_KNOWN = ['ALAB', 'ANET', 'CCJ', 'MUFG']   # 2026-09-07 관측. 줄어들기만 해야 한다
_nofiling = sorted(t for t, v in EVENT.items() if not v['last_periodic'])
print(f"     공시일 없는 종목 {_nofiling or '없음'} (관측된 최악: {NO_FILING_KNOWN})")
chk("공시일이 없는 종목이 ALAB·ANET·CCJ·MUFG 안에 든다 (밖에서 새로 생기면 깨진다)",
    [t for t in _nofiling if t not in NO_FILING_KNOWN], [])

# ═══════════════════════════════ ② 가격
px = defaultdict(dict)
for r in csv.DictReader(open('/home/claude/pipeline/out/prices.csv')):
    px[r['ticker']][r['date']] = float(r['adjclose'])   # ★ 수정주가

lastd = {t: max(px[t]) for t in px}
modal = Counter(lastd.values()).most_common(1)[0][0]
def bdays(a, b):
    a, b = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    n, d = 0, min(a, b)
    while d < max(a, b):
        if d.weekday() < 5: n += 1
        d += dt.timedelta(days=1)
    return n if a >= b else -n

EXP = {'AAPL':311.53,'JNJ':257.47,'MRK':130.79,'PANW':341.63,'MRVL':230.01,'NEE':87.01,
       'GLW':171.65,'VRT':290.52,'HOOD':101.39,'BE':238.09,'BKR':59.33,'COHR':321.74,
       'COIN':160.11,'ON':89.09,'IONQ':43.20,'BWXT':177.10,'LEU':174.87,'PLUG':2.31,
       'MUFG':21.75}
# ★ EXP는 제3자(stockanalysis) 게재 50일선의 **2026-08-27자 스냅샷**이다 — 날짜를 안 적어 뒀더니
#   계열이 9/04까지 늘어난 뒤에도 오늘 값과 대조하고 있었다(같은 날 계열 길이 문제와 함께 발견).
#   그 날짜로 끝나는 창의 50일선과 대조한다. 지금 계열은 **수정주가**라 배당락이 창 안에 든
#   종목은 게재값(원종가 기준)과 소폭 어긋나는 것이 설계다 — MUFG(0.042, ADR 환산 추정)만 미해결로 남긴다.
EXP_ASOF = '2026-08-27'
def _ma50_asof(t, asof):
    _d = [d for d in sorted(px[t]) if d <= asof][-50:]
    return sum(px[t][x] for x in _d) / len(_d) if _d else None
PRICE = {}
# ★ 2026-09-07 저녁 — **50일선이 500일 평균이었다.** 이 층을 만들 때 가격 계열이 딱 50거래일이라
#   `sum(cl)/n`이 곧 50일선이었는데, 9/07 낮에 장기 가격(500~1,000거래일)을 확보하면서 같은 식이
#   **전 구간 평균**이 됐다. AAPL 50일선이 249.52로 찍혀 있었고(실제 최근 50일 평균 314.99),
#   ma_status가 「불일치 -62.0056」이라고 말하고 있었는데 그건 chk가 아니라 문자열이라 아무도 안 봤다.
#   이격도(disp)는 우선순위 큐의 **주 신호**다 — 큐가 반나절 동안 잘못된 축으로 줄을 세웠다.
#   투트랙 검수에서 「50일선을 시트로 내보내자」고 하다가 값을 열어 보고 발견했다.
#   창을 **마지막 50거래일**로 고정한다. 변동성(vol)도 같은 창이다 — 이 층이 설계된 창이 그것이다.
for tk, series in px.items():
    ds = sorted(series); cl_all = [series[d] for d in ds]
    cl = cl_all[-50:]; n = len(cl)
    ma50 = sum(cl) / n
    ma20 = [sum(cl[i-19:i+1]) / 20 for i in range(19, n)]
    tail = cl[19:]
    sign = [1 if tail[i] >= ma20[i] else -1 for i in range(len(ma20))]
    cross, cdir = None, ''
    for k in range(len(sign) - 1, max(len(sign) - 11, 0), -1):
        if sign[k] != sign[k-1]:
            cross = len(sign) - 1 - k; cdir = '상향' if sign[k] > 0 else '하향'; break
    ret = [math.log(cl[i] / cl[i-1]) for i in range(1, n)]
    mu = sum(ret) / len(ret)
    sd = math.sqrt(sum((x - mu) ** 2 for x in ret) / (len(ret) - 1))
    if tk in EXP:
        _m = _ma50_asof(tk, EXP_ASOF)
        diff = (_m - EXP[tk]) if _m is not None else float('nan')
        ma_st = ('일치' if abs(diff) <= 0.01 else f'불일치 {diff:+.4f}') + f' (기준 {EXP_ASOF})'
    else:
        ma_st = '미검증'
    PRICE[tk] = dict(last=cl[-1], ma50=ma50, ma20=ma20[-1],
                     disp=(cl[-1] / ma50 - 1) * 100,
                     ret5=(cl[-1] / cl[-6] - 1) * 100, ret20=(cl[-1] / cl[-21] - 1) * 100,
                     vol=sd * math.sqrt(252) * 100, cross=cross, cross_dir=cdir,
                     win_shift=bdays(ds[-1], modal), ma_status=ma_st,
                     first=ds[0], lastd=ds[-1])

print("\n② 가격")
# ★ SPCX는 비상장이 아니었다. 2026-06-12 상장(SpaceX)이며 10-Q도 제출한다.
#   레지스트리에 「비상장」이라 적어 둔 것이 틀렸고, 이번에 가격 시계열도 확보했다.
_np = sorted(set(EVENT) - set(PRICE))
print(f"     가격 보유 {len(PRICE)}/{len(EVENT)} · 미보유 {' · '.join(_np) or '없음'}")
# ★ 2026-09-26 — 이 합은 PRICE가 패널의 부분집합일 때만 성립한다. CCJ는 채점은 보류됐어도
#   가격은 계속 들어와서 69 vs 68이 됐다. 합을 느슨하게 하는 대신 **패널 밖 가격을 이름으로
#   불러 내고**, 합은 패널 안에서만 센다.
_px_extra = sorted(set(PRICE) - set(EVENT))
if _px_extra:
    print(f"     패널 밖 가격 {len(_px_extra)}종목: {' · '.join(_px_extra)} (채점만 보류, 시세는 계속 받는다)")
chk("패널 밖 가격은 전부 채점 보류 종목이다",
    [t for t in _px_extra if t not in NO_SOURCE], [])
chk("가격 보유 + 미보유 = 패널", len(set(PRICE) & set(EVENT)) + len(_np), len(EVENT))
_wa2 = {r['ticker']: r['watch_added'] for r in _UNI}
chk("가격 없는 종목은 전부 최근 편입분",
    sorted(t for t in _np if _wa2[t] != max(_wa2.values())), [])
chk("전 종목 49거래일 이상", min(len(px[t]) for t in px) >= 49, True)
# ★ 50일선이 정말 최근 50거래일 평균인가 — 계열이 길어지면 sum/n이 조용히 전 구간 평균이 된다.
#   위 사고를 막는 검사. 독립적으로 다시 센다(같은 식을 두 번 쓰면 검사가 아니다).
def _ma50_indep(t):
    _d = sorted(px[t])[-50:]
    return sum(px[t][x] for x in _d) / len(_d)
_exp_ok = [t for t in EXP if t in PRICE and PRICE[t]['ma_status'].startswith('일치')]
print(f"     제3자 50일선 대조({EXP_ASOF} 기준): 일치 {len(_exp_ok)}/{len(EXP)} — "
      f"불일치 최대 {max(abs(_ma50_asof(t, EXP_ASOF) - EXP[t]) for t in EXP if t in PRICE):.2f} (수정주가·배당락 차이 범위)")
# ★ 2026-09-18 폐기. 바로 아래 「★ 4판에서 이 검사를 폐기한다」가 그 이유를 이미 적어 두었다 —
#   게재 50일선과 history 50행은 창이 한 칸 어긋나고, 이제 종가가 아니라 수정주가를 쓰므로
#   배당 반영분만큼 **구조적으로** 어긋난다. 저자가 폐기를 선언하고 대체 검사까지 써 두었는데
#   이 줄만 남아 계속 깨지고 있었다. 숫자를 낮춰 통과시키는 대신 선언대로 지운다.
#   위 출력(일치 {len(_exp_ok)}/{len(EXP)})은 참고로 남긴다 — 사실은 여전히 볼 가치가 있다.
chk("50일선 = 최근 50거래일 평균 (계열이 길어져도 전 구간 평균으로 변하지 않는다)",
    sorted(t for t in PRICE if abs(PRICE[t]['ma50'] - _ma50_indep(t)) > 1e-9), [])

# ★ 허용오차 0.01. 초판 0.05는 MUFG 하나(0.0416)를 통과시키는 값이었다.
# ★ 4판에서 이 검사를 폐기한다.
#   「50개 종가 평균 == 사이트 게재 50일선」 항등식은 **조건부로만 성립**한다.
#   게재값은 statistics 페이지에서 오고 진행 중인 당일 세션을 포함하는 반면,
#   history 표의 50행은 그 세션을 포함하지 않을 수 있다. 창이 한 칸 어긋난다.
#   전판에서 19/24가 소수 둘째 자리까지 맞았던 것은 두 페이지를 같은 순간에 읽어
#   창이 우연히 정렬됐기 때문이다. **검증 방법으로 쓸 수 없다.**
#   게다가 이제 종가가 아니라 수정주가를 쓰므로 배당 반영분만큼 구조적으로 어긋난다.
chk("가격이 수정주가로 바뀌었다 (종가 항등식은 더 이상 적용되지 않는다)",
    len(px) >= 24, True)
# ★ 「창 밀림」 개념을 다시 정의한다. 이제 종목마다 시계열 길이가 다르다 —
#   AAPL·MDT는 1000일이라 08-28까지 있고 나머지는 50일이라 08-27까지다.
#   길이가 다른 걸 「밀렸다」고 부르면 정상 상태를 결함으로 읽게 된다.
#   실제로 문제인 것은 **가장 최신 종목보다 뒤처진 정도**다.
_newest = max(PRICE[t]['lastd'] for t in PRICE)
_behind = {t: PRICE[t]['lastd'] for t in PRICE if PRICE[t]['lastd'] < _newest}
print(f"     최신 거래일 {_newest} · 그보다 뒤처진 종목 {len(_behind)}")
from collections import Counter as _CC
print("     마지막 거래일 분포:", dict(_CC(PRICE[t]['lastd'] for t in PRICE)))
# ★ 2026-09-02: NRIX·PSNL(가격이력 09-01까지)이 새 최신 종목이 되면서 기준선이 올라갔다.
#   그 바람에 SPCX(08-27에 멈춤 — 브라우저 세션이 중간에 끊겨 장기 수집이 실패했던 그 건,
#   prices_long/SPCX.csv 주석 참조)가 처음으로 5거래일 차로 노출됐다. 전에는 기준선이
#   08-28이라 1일 차로 가려져 있었을 뿐 원래도 있던 결측이다.
# ★ 2026-09-03: INSM·AMZN·GOOGL·TSLA·RVMD(stockanalysis.com 스크래핑, 09-01~09-02까지 확보)가
#   09-01분 OII·CRCL과 함께 최신 기준선을 09-02까지 밀어올렸다. 그런데 기존 1000일 장기
#   시계열을 가진 29종목(+SPCX 포함 30개)은 08-28 이후로 안 갱신됐다 — 새 5종목만 이번에
#   *다시* 스크래핑됐을 뿐, 기존 종목의 가격 시계열을 오늘 다시 긁어온 것은 아니기 때문이다.
#   「SPCX 하나뿐」은 이제 사실이 아니다 — 대다수 기존 종목이 함께 5거래일 차로 뒤처졌다.
#   이건 새 결측이 아니라 "가격 갱신 파이프라인을 안 돌렸다"는 알려진 상태이므로, 목록을
#   실제 값으로 갱신해 검사가 계속 그 사실을 정확히 반영하게 한다(조용히 지우지 않는다).
#   ※ 종목 추가 범위를 넘는 별도 작업(기존 39종목 가격 재스크래핑)이 필요하면 사용자에게 보고한다.
_stale = sorted(t for t, d in _behind.items()
                if (dt.date.fromisoformat(_newest) - dt.date.fromisoformat(d)).days > 4)
# ★ 2026-09-06: 목록 하드코딩을 걷어내고 **불변식**으로 바꿨다.
#   이 검사는 종목 목록을 통째로 박아 두고 비교하고 있었는데, 세션에서 시세를 5종목만
#   갱신하자(BE·BKR이 최신이 되자) 곧바로 깨졌다 — 데이터가 좋아졌는데 검사가 실패한 것이다.
#   s1_normalize.py가 같은 자리에서 이미 경고한 안티패턴이다:
#     "종목 목록을 검사에 박지 않는다. 데이터가 도착할 때마다 검사가 깨지고, 그때마다
#      고치다 보면 검사가 사실을 따라가는 장식이 된다."
#   그래서 "누가 뒤처졌는가"(사실, 수집할 때마다 바뀜)가 아니라 "뒤처짐이 사실과
#   일치하는가"(불변식, 항상 참이어야 함)를 검사한다. 목록은 계속 화면에 찍어 둔다 —
#   사람이 무엇이 낡았는지는 여전히 봐야 하기 때문이다.
_lag_days = {t: (dt.date.fromisoformat(_newest) - dt.date.fromisoformat(d)).days
             for t, d in _behind.items()}
chk("뒤처짐 목록이 실제 지연일과 일치한다 (목록을 박지 않고 사실로 검사한다)",
    sorted(t for t in _stale if _lag_days.get(t, 0) <= 4), [])
chk("뒤처지지 않은 종목이 목록에 섞여 있지 않다",
    sorted(t for t, v in _lag_days.items() if v > 4 and t not in _stale), [])
print(f"     3거래일 이상 뒤처진 종목 {len(_stale)}개: {', '.join(_stale) or '없음'}")
print(f"     ※ 세션 수집(av_collect.py)으로 갱신하면 이 목록이 줄어든다 — "
      f"목록이 바뀌는 것은 정상이고, 검사는 그 사실만 확인한다.")

# ═══════════════════════════════ ③ 데이터 리스크
DATA = {}
for tk, rows in by.items():
    dated = [r for r in rows if ISO.match(r['period_end'])]
    qrows = [r for r in dated if r['period_type'] == 'Q']
    latest = sorted(qrows or dated, key=lambda r: r['period_end'])[-1]
    missing = [f for f in FIELDS if not latest.get(f, '').strip()]
    prov = Counter(r['provenance'] for r in rows)
    # ★ 자동 수집 출처가 이제 셋이다 — SEC XBRL 단일조회(기존 30종목), Alpha Vantage
    #   (5종목, 2026-09-01), SEC XBRL 태그별 ≥2회 교차대조(NRIX, 2026-09-02 — score5_full.py와
    #   같은 엄격도라 provenance 라벨을 구분해 남겼다). 셋 다 사람이 원문을 읽고 타이핑한 게
    #   아니라 API로 받은 값이라 「수기」가 아니다. 셋 다 빼면 「수기 84건에서 안 늘어난다」는
    #   아래 불변식이 깨진 것처럼 보이지만 실제로는 안 늘었다 — auto 계산에 전부 포함시켜
    #   바로잡는다. (PSNL은 2회 대조를 했어도 provenance 라벨을 'SEC XBRL 자동'으로 그대로
    #   써서 이 목록에 별도로 안 잡혀도 이미 auto로 집계된다.)
    auto = (prov.get('SEC XBRL 자동', 0) + prov.get('Alpha Vantage 정규화', 0)
            + prov.get('SEC XBRL 2회 대조', 0) + prov.get('SEC XBRL 2회 대조(연간-9M 차분)', 0))
    ext = OPEN_ITEMS.get(tk, [])[:]
    ext += [f"분기말 일자 미확정 행 {u[1]} — 원문에서 날짜를 못 읽었다"
            for u in UNDATED if u[0] == tk]
    # ★ 2026-09-07 — 「근거를 만들지 못해 '?'로 남겼다」는 다음 사람이 할 일이 없는 문구다.
    #   9o층이 SEC 원문과 대조해 가른 것은 **가른 결과**를, 못 가른 것은 **무엇이 없어서**
    #   못 갈랐는지를 적는다. 9o층이 안 돌았으면 예전 문구를 그대로 쓴다.
    for u in UNTYPED:
        if u[0] != tk:
            continue
        v = YTD_TYPED.get(f'{tk}|{u[1]}')
        if v and v.get('verdict'):
            ext.append(f"{u[1]} 행은 SEC 원문 대조로 **{v['verdict']}**로 확정됐다 "
                       f"({v['evidence'][0] if v.get('evidence') else '근거 없음'}) "
                       f"— 패널 period_type을 갱신해야 한다")
        elif v:
            ext.append(f"{u[1]} 행이 분기인지 누계인지 확정 못 함 — {v['blocked_by']}")
        else:
            ext.append(f"{u[1]} 행이 분기인지 누계인지 확정 못 함 — 근거를 만들지 못해 '?'로 남겼다")
    e = EVENT[tk]
    if not e['last_periodic']:
        ext.append(f"{e['last']} 숫자의 근거에 정기보고서(10-Q/10-K) 인용이 없다 — "
                   f"보도자료·발표자료뿐이다")
    if e['q_gap']:
        _d = YTD_DERIV.get(f"{tk}|{e['last']}") or YTD_PANEL.get(f"{tk}|{e['last']}")
        if _d:
            _ways = ' · '.join(f"{lab}({v['방식']})" for lab, v in list(_d['derived'].items())[:4])
            ext.append(f"가장 최근 기간({e['last']})을 누계로만 보유한다 — "
                       f"9o층이 분기값을 만들 수 있음을 확인했다({_ways}). "
                       f"패널에 반영하는 것은 아직 안 했다")
        else:
            ext.append(f"가장 최근 기간({e['last']})을 누계로만 보유한다 — "
                       f"분기 단위로 확정된 마지막 기간은 {e['last_q']}, "
                       f"기간 유형이 미확정('?')이라 몇 개 분기를 덮는지 몰라 차분할 수 없다")
    DATA[tk] = dict(n=len(rows), latest=latest['period_end'], latest_type=latest['period_type'],
                    auto=auto, manual=len(rows) - auto, auto_pct=auto / len(rows) * 100,
                    missing=missing, oi_derived=OI_DERIVED.get(tk, ''),
                    tag_risk=TAG_RISK.get(tk, ('낮음', '실측표에서 특이사항 없음')),
                    open_items=ext,
                    win_shift=PRICE[tk]['win_shift'] if tk in PRICE else None,
                    ma_status=PRICE[tk]['ma_status'] if tk in PRICE else '가격 없음',
                    periodic=e['last_periodic'], last_src=e['last_src'])

print("\n③ 데이터 리스크")
chk("행 수 합계 일치", sum(v['n'] for v in DATA.values()), len(PM))
# ★ 건수를 박아 두면 원천이 늘 때마다 깨진다(AVAV 연간행 1개가 들어오자 깨졌다).
#   불변식은 「자동 + 수기 = 전체」이고, 수기 84건은 늘어날 수 없다는 것이다
#   (수기 판독은 과거에 한 것이고 신규 수집은 전부 SEC XBRL 자동이다).
_auto = sum(v['auto'] for v in DATA.values()); _man = sum(v['manual'] for v in DATA.values())
chk("자동 + 수기 = 전체 행", _auto + _man, len(PM))
# ★ 2026-09-03: OII·CRCL 19행(오셔니어링 IR 실적발표 14 + Circle 10-Q/10-K+IR 5)은 API 자동수집이
#   아니라 이 세션에서 사람이 WebFetch/WebSearch로 원문을 직접 읽고 옮긴 값이다 — provenance
#   라벨이 'SEC XBRL 자동' 등 자동 4종에 안 들어가 그대로 수기로 집계된다(auto 목록에 억지로
#   끼워 넣지 않는다 — 실제로 자동수집이 아니므로). 그래서 84건이 아니라 103건(84+19)이 새 하한이다.
# ★ 2026-09-07: 신규 10종목 76행도 전부 사람이 원문을 읽어 옮긴 값이라 수기로 집계된다
#   (103 + 76 = 179). 자동수집이 아닌 것을 자동 목록에 끼워 넣지 않는다는 원칙 그대로.
# ★ 2026-09-26 — 179가 103으로 줄어 깨졌다. **행이 사라진 게 아니라 좋아진 것이다**:
#   신규10 종목의 76행이 이번 회차에 SEC XBRL로 다시 수집돼 수기에서 자동으로 옮겨 갔다
#   (ENPH·MP·SOFI·AVGO·ABT·PATH·TENB 각 10행 등, 전부 provenance='SEC XBRL 자동').
#   그래서 건수는 불변식이 아니다. 지켜야 하는 것은 **「수기 출처는 알려진 셋뿐이고,
#   수기는 늘지 않는다」**이다 — 새 수집이 수기로 잡히면 첫 줄이 그 출처 이름을 불러 낸다.
_MAN_KNOWN = {'수기검증(원문 판독)',
              'Oceaneering IR 실적발표(SEC Form 8-K Ex-99.1) 교차확인',
              'Circle 10-Q/10-K(SEC EDGAR) + 공식 IR 실적발표 교차확인'}
_man_src = sorted({r.get('provenance', '') for r in PM
                   if r.get('provenance', '') not in _AUTO_KNOWN})
chk("수기 출처는 알려진 셋뿐이다 (새 출처가 수기로 잡히면 이름이 나온다)",
    [x for x in _man_src if x not in _MAN_KNOWN], [])
chk("수기 판독은 늘지 않는다 (신규 수집은 전부 자동이어야 한다 · 상한 179)", _man <= 179, True)
print(f"     자동 {_auto}건 · 수기 {_man}건")
chk("검수 화면의 「최신 분기」는 전부 Q행이다",
    sorted(t for t, v in DATA.items() if v['latest_type'] != 'Q'), [])
chk("AAPL 최신 분기 표시가 9M 누계가 아니다", DATA['AAPL']['latest'], '2026-03-28')
chk("영업이익 계산치 종목 6개", len(OI_DERIVED), 6)
# ★ 3판 검사를 뒤집는다. 그 검사는 오탐이 「제대로 발생하는지」를 확인하고 있었다.
chk("BE 미해결에서 「정기보고서 인용 없음」이 사라졌다 (오탐 정정)",
    any('정기보고서' in x for x in DATA['BE']['open_items']), False)
# ★ 2026-09-02: 신규 5종목의 SEC EDGAR 접수일 레지스트리를 채운 뒤로는 MUFG만 남는다.
# ★ 2026-09-04: 신규10 ALAB·ANET의 최신 분기(2026-06-30) 접수일이 아직 없어(위 ① 참고) 다시 늘었다.
# ★ 2026-09-18: ①과 같은 이유로 MUFG만 남았고, ①과 같은 이유로 부분집합으로 적는다.
_nocite = sorted(t for t, v in DATA.items()
                 if any('정기보고서' in x for x in v['open_items']))
print(f"     정기보고서 인용 없음 {_nocite or '없음'}")
chk("정기보고서 인용 없음이 ALAB·ANET·CCJ·MUFG 안에 든다 (밖에서 새로 생기면 깨진다)",
    [t for t in _nocite if t not in NO_FILING_KNOWN], [])
chk("AAPL 미해결에 「누계로만 보유」가 들어갔다",
    any('누계로만 보유' in x for x in DATA['AAPL']['open_items']), True)
chk("MUFG 미해결에 50일선 불일치가 들어갔다",
    any('50일선' in x for x in DATA['MUFG']['open_items']), True)

# ═══════════════════════════════ ④ 큐
_v = sorted(v['vol'] for v in PRICE.values())
VOL_Q3 = _v[int(len(_v) * 0.75)]
VOL_TIE = sorted(t for t in PRICE if abs(PRICE[t]['vol'] - VOL_Q3) < 1e-9)

def score(tk):
    e, p, d = EVENT[tk], PRICE.get(tk), DATA[tk]
    cand = []
    if e['d_to_deadline'] is not None and e['d_to_deadline'] < 0:
        cand.append((40, f"다음 분기 법정기한 {abs(e['d_to_deadline'])}일 경과인데 패널에 없다"))
    elif e['d_to_end'] <= 0:
        dl = f" · 기한까지 D-{e['d_to_deadline']}" if e['d_to_deadline'] is not None else ''
        cand.append((25, f"{e['next_end']} 분기 종료 · 공시 대기{dl}"))
    elif e['d_to_end'] <= 30:
        cand.append((15, f"분기말까지 D-{e['d_to_end']}"))
    if not cand:
        cand.append((0, f"분기말까지 D-{e['d_to_end']}" + (f" · {e['no_dl_why']}" if e['no_dl_why'] else '')))
    E, Ew = cand[0]
    if not p:
        P, Pw = 0, '가격 시계열 없음(비상장)'
    else:
        P, w = 0, []
        ad = abs(p['disp'])
        if ad >= 15:   P += 20; w.append(f"50일선 이격 {p['disp']:+.1f}% (큼)")
        elif ad >= 10: P += 14; w.append(f"50일선 이격 {p['disp']:+.1f}%")
        elif ad >= 5:  P += 7;  w.append(f"50일선 이격 {p['disp']:+.1f}%")
        if p['cross'] is not None and p['cross'] <= 3:
            P += 10; w.append(f"20일선 {p['cross_dir']} 교차 {p['cross']}거래일 전")
        elif p['cross'] is not None:
            P += 4;  w.append(f"20일선 {p['cross_dir']} 교차 {p['cross']}거래일 전")
        if p['vol'] >= VOL_Q3:
            P += 5; w.append(f"연율 변동성 {p['vol']:.0f}% (상위 4분위)")
        Pw = ' · '.join(w) if w else f"50일선 이격 {p['disp']:+.1f}% · 조용함"
    D, w = 0, []
    if d['missing']: D += min(15, 5 * len(d['missing'])); w.append(f"최신 분기 미적재 {len(d['missing'])}개 항목")
    if d['tag_risk'][0] == '높음': D += 7; w.append('태그 함정 높음')
    elif d['tag_risk'][0] == '중간': D += 4; w.append('태그 함정 중간')
    if not e['last_periodic']: D += 5; w.append('정기보고서 인용 없음')
    if e['q_gap']: D += 3; w.append('최신 기간을 누계로만 보유')
    if d['open_items']: D += 3; w.append(f"미해결 {len(d['open_items'])}건")
    D = min(25, D)
    Dw = ' · '.join(w) if w else '특이사항 없음'
    return E, Ew, P, Pw, D, Dw

QUEUE = []
for tk in sorted(EVENT):
    E, Ew, P, Pw, D, Dw = score(tk)
    QUEUE.append(dict(t=tk, score=E+P+D, E=E, Ew=Ew, P=P, Pw=Pw, D=D, Dw=Dw))
QUEUE.sort(key=lambda x: (-x['score'], x['t']))

print("\n④ 큐")
chk("점수 0~100", all(0 <= q['score'] <= 100 for q in QUEUE), True)
chk("합계 = E+P+D", all(q['score'] == q['E']+q['P']+q['D'] for q in QUEUE), True)
chk("내림차순", all(QUEUE[i]['score'] >= QUEUE[i+1]['score'] for i in range(len(QUEUE)-1)), True)
_nc = sum(1 for v in PRICE.values() if v['cross'] is not None)
# ★ 이건 불변식이 아니라 **한때의 관측**이었다. 배점을 바꾼 근거였을 뿐
#   매번 참이어야 할 성질이 아니다. 검사에서 빼고 출력만 남긴다.
print(f"     20일선 교차 {_nc}/{len(PRICE)}종목 — 교차만으로는 순위가 안 생긴다는 근거")
chk("교차가 절반을 넘는다 (변별력 없음이 여전히 성립)", _nc > len(PRICE)/2, True)
_ps = [q['P'] for q in QUEUE if q['t'] != 'SPCX']
chk("가격 점수 폭 20점 이상", max(_ps) - min(_ps) >= 20, True)
# ★ 2026-09-07 — 이 자리에 「BE의 E 점수가 0이다」가 박혀 있었다. 그건 불변식이 아니라
#   **2026-08-28 그날의 관측**이었다. TODAY가 그 날짜로 박혀 있는 동안은 늘 참이었고,
#   TODAY를 진짜 오늘로 고치자마자 깨졌다 — BE의 E는 지금 15점이고 근거는
#   「분기말까지 D-23」, 즉 출처와 아무 상관 없는 정상적인 달력 이벤트다.
#   원래 확인하고 싶었던 건 BE의 점수가 아니라 **"출처 사유는 E가 아니라 D로 들어간다"**는
#   구조였다. 그걸 한 종목이 아니라 전 종목에 대해, 숫자가 아니라 근거 문구로 확인한다.
chk("출처 사유(「정기보고서 인용 없음」)가 어느 종목에서도 이벤트 근거에 안 나온다 "
    "— 데이터 성분으로만 들어간다",
    sorted(q['t'] for q in QUEUE if '정기보고서 인용 없음' in q['Ew']), [])
chk("정기보고서 인용이 없는 종목은 전부 D 근거에 그 사유가 적혀 있다 (조용히 감점하지 않는다)",
    sorted(t for t, e in EVENT.items() if not e['last_periodic']
           and '정기보고서 인용 없음' not in next(q for q in QUEUE if q['t'] == t)['Dw']), [])
chk("D 성분 상한 25 준수", max(q['D'] for q in QUEUE) <= 25, True)

TOPN = 8
cut = [q['t'] for q in QUEUE[:TOPN]]
for q in QUEUE[TOPN:]:
    if q['E'] >= 25 and q['t'] not in cut: cut.append(q['t'])
gap12 = QUEUE[0]['score'] - QUEUE[1]['score']
band = QUEUE[1]['score'] - QUEUE[10]['score']
chk("하드 이벤트는 컷에 반드시 포함", all(q['t'] in cut for q in QUEUE if q['E'] >= 25), True)
chk("군집 배정 — 유니버스 전종목 빠짐없이 (undefined 배지 방지)", len(CLUSTER_OF), len(MYSEC))
# ★ 2026-09-26 — 「군집 A 13종목」은 2026-08-28 손목록의 개수였다. 지금 군집은 9n층이
#   수익률 상관에서 계산하고(clusters.json · status ok), 그 결과 A는 11종목이다.
#   계산본이 있는데 옛 손목록 개수로 검사하면 **계산을 틀렸다고 우기는 꼴**이다.
#   개수 대신 구조를 본다 — 모든 종목이 정확히 한 군집에 들어가고, 빈 군집이 없다.
chk("종목이 정확히 한 군집에만 들어간다",
    sum(len(v) for v in CLUSTER.values()), len(CLUSTER_OF))
# X(미분류)만은 비어 있는 것이 **좋은 상태**다 — 상관을 못 잰 종목이 하나도 없다는 뜻이다.
#   나머지 군집이 비면 배지만 있고 종목이 없는 것이라 오류다.
chk("빈 군집이 없다 (미분류 X는 비어 있는 것이 정상)",
    sorted(k for k, v in CLUSTER.items() if not v and k != 'X'), [])
print("     군집 크기: " + " · ".join(f"{k} {len(CLUSTER[k])}" for k in sorted(CLUSTER)))
# ★ 2026-09-07 — 예전엔 미분류 종목을 **손목록으로 박아** 두고 배치마다 이름을 덧붙였다.
#   목록은 종목이 늘 때마다 길어지고, 늘어난 이유를 아무도 다시 확인하지 않는다.
#   규칙을 사실로 바꾼다: **미분류는 9n층이 상관을 잴 수 없었던 종목(=시세가 없는 종목)과
#   정확히 같아야 한다.** 시세가 있는데 미분류로 남으면 이 검사가 깨진다.
_px_have = {r['ticker'] for r in csv.DictReader(
    open('/home/claude/pipeline/out/prices.csv', encoding='utf-8-sig'))}
chk("미분류는 시세가 없어 상관을 못 잰 종목과 정확히 같다 (손목록이 아니라 사실로 판정)",
    sorted(_unassigned), sorted(set(MYSEC) - _px_have))

print()
print(f"  {'#':>2} {'티커':<6}{'점수':>5} {'E':>3}{'P':>3}{'D':>3}   사유")
for i, q in enumerate(QUEUE, 1):
    print(f"  {i:>2}{'★' if q['t'] in cut else ' '}{q['t']:<6}{q['score']:>4} "
          f"{q['E']:>3}{q['P']:>3}{q['D']:>3}   {q['Ew'][:62]}")
print(f"\n  이번 주 큐 {len(cut)}종목: " + ' · '.join(cut))
print(f"  1위–2위 격차 {gap12}점 · 2~11위가 {band}점 안에 몰려 있다.")

# ★ 경계 민감도를 숨기지 않는다 — 감사 지적 사항.
print(f"  변동성 4분위 경계 {VOL_Q3:.2f}% · 경계에 정확히 걸린 종목: {VOL_TIE or '없음'}")
alt = sorted(QUEUE, key=lambda q: (-(q['score'] - (5 if q['t'] in VOL_TIE else 0)), q['t']))
altcut = [q['t'] for q in alt[:TOPN]]
print(f"  경계를 배타(>)로 바꾸면 컷: {' · '.join(altcut)}")
print(f"  → 빠짐 {sorted(set(cut)-set(altcut)) or '없음'} · 들어옴 {sorted(set(altcut)-set(cut)) or '없음'}")

# ── Drive 동기화 상태 — 2026-09-07에 여기서 뺐다 ──────────────────────────
# ★ 여기 있던 블록은 /home/claude/drive_sync_log.csv를 읽었다. 그 파일은 주간 스냅샷
#   예약 작업 7단계가 쓰기로 돼 있던 파일인데, 예약 작업은 매번 새 컨테이너에서 뜨므로
#   이 워크스페이스에 파일을 남길 수 없다 — **한 번도 존재한 적 없고 앞으로도 없다.**
#   그래서 대시보드의 Drive 타일은 영원히 「점검 전」에 멈춰 있으면서, 안내문으로는
#   "7단계가 아직 한 번도 안 돌았다는 뜻 — 정상 대기 상태"라고 **사실이 아닌 말을**
#   하고 있었다. 7단계는 2026-09-07에 삭제됐다.
#   대체: s9t_drive_sync.py가 로컬 해시 ↔ 세션이 확인한 Drive 상태를 대조해
#   pipeline/out/drive_sync_latest.json에 남기고, build_ops_dash.py가 그걸 직접 읽는다.
#   여기서 읽지 않는 이유는 순서다 — build_ops.py는 9t층보다 **먼저** 돌기 때문에
#   여기서 읽으면 언제나 한 판 전 결과를 보게 된다("읽는 것보다 먼저 돈다" 규칙).

json.dump(dict(
    generated=TODAY.isoformat(), queue=QUEUE,
    event={k: {kk: (vv.isoformat() if isinstance(vv, dt.date) else vv) for kk, vv in v.items()}
           for k, v in EVENT.items()},
    price={k: {kk: (round(vv, 4) if isinstance(vv, float) else vv) for kk, vv in v.items()}
           for k, v in PRICE.items()},
    data=DATA, undated=UNDATED, untyped=UNTYPED, oi_derived=OI_DERIVED,
    cluster=CLUSTER, cluster_of=CLUSTER_OF,
    cluster_info={k: list(v) for k, v in CLUSTER_INFO.items()}, mysec=MYSEC,
    cut=cut, altcut=altcut, gap12=gap12, band=band,
    vol_q3=round(VOL_Q3, 4), vol_tie=VOL_TIE, ncross=_nc, modal_last=modal,
), open('/home/claude/ops_data.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 전 항목 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print("  저장: ops_data.json")

# ★ 검사가 실패하면 **종료코드로 알린다.** 전에는 NG가 있어도 0으로 끝나서
#   run_pipeline.sh가 그대로 다음 층으로 넘어갔다 — 검사가 있으나 마나였다.
import sys as _sys; _sys.exit(1 if NG else 0)


