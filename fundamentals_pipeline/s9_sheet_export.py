# -*- coding: utf-8 -*-
"""9층 — 스프레드시트 연동용 내보내기.

━━ 왜 시트인가, 그리고 무엇을 시트에 맡기는가 ━━
딥리서치 보고서 검수에서 45개 항목 중 22개가 「해당 없음」이었고, 그 대부분의 이유가
하나였다 — **보유수량·현금·NAV가 없다.** 그 값들은 SEC에도 가격 API에도 없다.
**사용자만 아는 값**이다.

그래서 경계를 이렇게 긋는다:
  · **시트가 소유하는 것** — 거래내역(일자·종목·매수매도·수량·단가·수수료). 파이프라인은 모른다.
  · **파이프라인이 소유하는 것** — 종목 지표(점수·신뢰도·건전성·팩터·가격·공시일). 시트는 모른다.
  · **조인 키** — 티커.
이렇게 나누면 시트에서 보유수량 × 가격 = 평가금액, 비중, NAV가 계산되고,
검수에서 죽어 있던 항목들(NAV 브리지·비중 합·포지션 대사)이 **살아난다.**

★ 반대 방향으로 하면 안 된다. 시트에 지표를 손으로 적으면 그 순간
  「화면의 숫자와 원천이 다를 수 있다」는 문제가 생긴다 — 보고서가 D6에서 경고한 그것이다.
  지표는 **항상 이 파일이 덮어쓰고**, 사람은 거래내역만 만진다.

★ 시트에 신선도를 같이 내보낸다. 시트가 오래된 지표로 계산하면 그게 stale 주문의 시작이다.

━━ 시계(clock)가 둘이라는 것 ━━
이 파일의 「현재가」는 **파이프라인이 돌던 시점의 종가**다. 시트에서 새로고침을 눌러도
같은 파일을 다시 읽을 뿐이므로 **가격은 절대 바뀌지 않는다.** 그게 사용자가 겪은 증상이다.
원인은 하나다 — 시트에 시계가 하나뿐이었다.

  · **가격**은 시장의 것이다 → 시트가 GOOGLEFINANCE로 **직접** 가져와야 한다.
  · **지표**(점수·건전성·팩터·공시일)는 파이프라인의 것이다 → 이 CSV의 시계를 따른다.

그래서 티커마다 **구글심볼**을 같이 내보낸다. 시트가 심볼을 손으로 짐작하지 않게 하려는 것이다.
심볼이 틀리면 가격이 안 나오는데, 그때 **0원으로 떨어지면 안 된다** — 값이 없는 것과
0원은 다르다. 시트 쪽에서 CSV 가격으로 되돌리고 행마다 출처를 적게 한다.
"""
import csv, json, os, datetime as dt

OUT = '/home/claude/pipeline/out'
# ★ 2026-09-07 — 박혀 있었다. 아래에서 (TODAY - 가격일)로 **시세 경과일**을 재고,
#   sheet_export.csv의 generated에도 실린다. 둘 다 '지금'이어야 하는 값이다 —
#   박혀 있는 동안 시세가 실제보다 닷새 신선한 것처럼 보였다.
TODAY = dt.date.today()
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

# ━━ 매력도 (2026-09-02 신설) ━━
# 새 원점수가 아니다 — 투자점수·판정·건전성등급·신뢰도·애널리스트여력을 규칙표로 조합한
# **파생 등급**이다. 규칙표 원본은 /home/claude/온톨로지.md에 있고, Code.gs의
# attractivenessOf_()가 같은 표를 그대로 옮긴 동등 함수다 — 표를 고치면 둘 다 고친다.
# 매매기간성향은 등급 계산에 섞지 않고 화면 표시에서 괄호로만 병기한다(호출부 참고).
_TIERS = ['D', 'C', 'B', 'A', 'S']   # 낮은→높은 순, 인덱스 이동으로 승격/강등
def _tier_step(tier, delta):
    i = _TIERS.index(tier) + delta
    return _TIERS[max(0, min(len(_TIERS) - 1, i))]

def attractiveness_of(score, verdict, grade, confidence, upside):
    if score is None or score == '':
        return '평가불가'
    sc = float(score)
    if sc >= 8.5: tier = 'S'
    elif sc >= 7.0: tier = 'A'
    elif sc >= 6.0: tier = 'B'
    elif sc >= 5.0: tier = 'C'
    else: tier = 'D'
    if verdict == '고위험 투기' and _TIERS.index(tier) > _TIERS.index('C'):
        tier = 'C'
    conf = float(confidence) if confidence not in (None, '') else None
    if conf is not None and conf < 0.5:
        tier = _tier_step(tier, -1)
    if grade in ('D', 'F'):
        tier = _tier_step(tier, -1)
    up = float(upside) if upside not in (None, '') else None
    if up is not None:
        if up <= -20:
            tier = _tier_step(tier, -1)
        elif up >= 30 and (conf is None or conf >= 0.5) and verdict != '고위험 투기':
            tier = _tier_step(tier, +1)
    return tier

U = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig'))}
# 바구니(basket_build.py 산출물) — 50종목(파이프라인 37 + 가격전용 13) 중 이 파일이 다루는
# 37종목분만 여기서 쓴다. 나머지 13종목(가격전용)은 watchlist_priceonly.csv를 통해 별도
# 시트로 나간다 (s9_sheet_export.py가 관여하지 않는다 — 지표엔 점수·신뢰도가 없는 종목을
# 섞지 않는다는 원칙).
BASK = {r['ticker']: r['basket_name'] for r in csv.DictReader(open(f'{OUT}/baskets.csv', encoding='utf-8-sig'))}
J = {r['ticker']: r for r in csv.DictReader(open('/home/claude/judgment_scores.csv', encoding='utf-8-sig'))}
S = json.load(open(f'{OUT}/signals.json', encoding='utf-8'))
# 매매기간성향(3b층, 2026-09-02) — 모멘텀·저변동 z-score로만 기계 분류한 값. characterOf_()의
# "성격"(장기/공격적/관망, Code.gs)과는 다른 축이다 — 온톨로지.md 참고.
HZ = json.load(open(f'{OUT}/horizon.json', encoding='utf-8'))['horizon']
# 최근의견(9b층, 2026-09-02) — 읽기전용. GAS 「피드백」 시트를 사람이 다음 재채점 때
# 참고하는 입력일 뿐, 여기서 점수를 자동으로 바꾸지 않는다 — 온톨로지.md 참고.
FB = json.load(open(f'{OUT}/feedback_latest.json', encoding='utf-8')) if \
    os.path.exists(f'{OUT}/feedback_latest.json') else {}
# 공시신호(9d층, 2026-09-02) — 읽기전용. '공시 자동 감지' 작업이 정밀분석 필요로 판단한
# 종목만 나타나고, 그 종목을 재채점하면(scored_on이 공시일 이후가 되면) 9d층이 스스로
# 뺀다 — 여기서 점수를 자동으로 바꾸지 않는다 — 온톨로지.md 참고.
FA = json.load(open(f'{OUT}/filing_alert_latest.json', encoding='utf-8')) if \
    os.path.exists(f'{OUT}/filing_alert_latest.json') else {}
# 주간관측·최근변화·예측정확도(9e층, 2026-09-06) — 셋 다 읽기전용, 점수를 자동으로 안 바꿈.
# 해제 규칙이 서로 다르다(온톨로지.md 참고) — 주간관측은 표B 자체가 매주 덮어써서 해제가
# 필요 없고, 최근변화는 14일 신선도로 자동 해제되고, 예측정확도는 아예 해제되지 않는다.
TS = json.load(open(f'{OUT}/ticker_status_latest.json', encoding='utf-8')) if \
    os.path.exists(f'{OUT}/ticker_status_latest.json') else {}
CE = json.load(open(f'{OUT}/change_event_latest.json', encoding='utf-8')) if \
    os.path.exists(f'{OUT}/change_event_latest.json') else {}
PC = json.load(open(f'{OUT}/prediction_check_latest.json', encoding='utf-8')) if \
    os.path.exists(f'{OUT}/prediction_check_latest.json') else {}
# ESG관찰(9ai층, 2026-09-08) — 읽기전용. NBIM(노르웨이 국부펀드) 공식 제외목록을 이 시스템
# 종목과 대조한 결과만 옮긴다 — 새 원점수가 아니다. 자동 해제 없음(과거 제외 결정은 시간이
# 지나도 사실이므로 예측정확도와 같은 대우 — 신선도가 지나면 값은 남기고 ⚠만료만 붙는다).
NB = json.load(open(f'{OUT}/nbim_esg_latest.json', encoding='utf-8')) if \
    os.path.exists(f'{OUT}/nbim_esg_latest.json') else {}

# ★ 2026-09-07 — 위 세 파일(9e층)은 예약작업이 CSV를 남겨 줘야 채워지는데, 예약작업은
#   매 실행이 새 컨테이너라 이 워크스페이스에 파일을 남길 수 없다. 그래서 세 열이 한 번도
#   채워진 적이 없었다. 9q층이 같은 값을 **이미 가진 데이터로 계산**하므로 그것을 먼저 쓴다.
#   9e층 파일이 언젠가 실제로 도착하면 그때는 그쪽이 원천이므로 위 값을 그대로 남겨 둔다.
_LS = f'{OUT}/local_signals.json'
LS = json.load(open(_LS, encoding='utf-8')) if os.path.exists(_LS) else {}
LS_W, LS_C, LS_P = (LS.get('weekly_watch', {}), LS.get('recent_change', {}),
                    LS.get('prediction_check', {}))
# 건전성 v2(2026-09-26 A6) — tools/health_score.py 산출물. 러너는 층 돌리기 전에 만들어 /home/claude/에 둔다.
#   없으면 세 열이 빈다(지어내지 않는다). v1(judgment_scores.csv)은 여기서 손대지 않는다.
_HV2 = '/home/claude/health_generated.csv'
HV2 = ({r['ticker']: r for r in csv.DictReader(open(_HV2, encoding='utf-8-sig'))} if os.path.exists(_HV2) else {})
# 밸류에이션 반증가능출력 4개 필드(9f층, 2026-09-04) — 읽기전용. 5개 밸류에이션 파일럿
# 워크북(valuation_models/*.xlsx)의 Summary 탭에서 사람이 만든 목표주가·투자기간·논지·
# 킬 기준을 그대로 옮긴다. 해제 없음(예측정확도와 같은 원칙 — 검증된 정적 자산이라 신선도로
# 안 사라짐) — 온톨로지.md 참고. 매매기간성향(사람이 매긴 매매 성향 라벨)과 이름이 헷갈리기
# 쉬우니 주의 — 투자기간은 이 워크북이 스스로 밝힌 검증 지평이다.
VS = json.load(open(f'{OUT}/valuation_signal_latest.json', encoding='utf-8')) if \
    os.path.exists(f'{OUT}/valuation_signal_latest.json') else {}
# 재빌드대기(9i층, 2026-09-07) — 읽기전용. 「이 워크북을 다시 만들어야 할 이유가 지금 있는가」.
#   ★ 해제 규칙이 앞의 신호들과 또 다르다 — 만료도 없고 재채점도 아니다. 9i층이 **매 실행
#     원천에서 다시 계산**하므로, 이유가 사라지면(재빌드해서 워크북 기준일이 공시일을 넘거나,
#     사람이 rebuild_queue_state.csv에 처리했다고 적으면) 다음 실행에서 그냥 안 나온다.
#     지울 대상이 없다 — 온톨로지.md 참고.
#   ★ 한 종목에 사유가 여럿일 수 있다. 고르지 않고 **전부 적는다** — 하나만 고르는 것은
#     표시가 아니라 새 판단이다.
#   ★ detected_on은 넣지 않는다. 매 실행 다시 계산하므로 그 값은 늘 「오늘」이고, 칸에 적으면
#     「언제 처음 걸렸나」로 읽힌다 — 없는 사실을 만들어 내는 자리가 된다.
_RQ_LABEL = {'filing': '새 공시', 'price': '가격 이동', 'stale': '경과', 'event': '이벤트'}
_rq_raw = json.load(open(f'{OUT}/rebuild_queue_latest.json', encoding='utf-8')) if \
    os.path.exists(f'{OUT}/rebuild_queue_latest.json') else {}
RQ = {}
for _it in (_rq_raw.get('items') or []):
    RQ.setdefault(_it['ticker'], []).append(
        f"{_RQ_LABEL.get(_it['reason'], _it['reason'])} · {_it['detail']}")
# ── 코어(집중모니터링) 관련 입력 4개 (2026-09-07 저녁, 투트랙 통합) ───────────────────
# 50일선·괴리% — build_ops.py가 prices_long에서 이미 계산해 ops_data.json에 둔 값을 **그대로**
#   옮긴다. 다시 계산하지 않는다(계산 한 벌). 가격전용 16종목은 prices_long에 없으므로 공란 —
#   그쪽은 시트 GOOGLEFINANCE가 맞다(다른 트랙 설계안 §4 수식 ③ 유지).
#   ★ 같은 날 이 값이 **500일 평균**이었던 것을 잡았다(build_ops.py 주석). 여기서는 옮기기만 하므로
#     그 검사는 build_ops.py에 있다 — 여기서 다시 검사하면 같은 식을 두 번 쓰는 것이라 검사가 아니다.
_OD = json.load(open('/home/claude/ops_data.json', encoding='utf-8')) if \
    os.path.exists('/home/claude/ops_data.json') else {}
MA = _OD.get('price') or {}
# 코어 감시 — **사람 소유** 파일. 파이프라인은 읽기만 한다(rebuild_queue_state.csv와 같은 규칙).
#   진실값이 시트가 아니라 이 파일인 이유: 시트→파이프라인 역방향 채널이 없어, 시트가 진실값이면
#   대시보드 집중 탭이 그 값을 못 읽는다. 파일이 진실값이면 시트(지표 참조 수식)와 대시보드가
#   둘 다 읽는다. 다른 트랙 A1 ①(시트가 진실값)을 이 이유로 ②(폴더 파일)로 바꿨다.
_CW = '/home/claude/core_watch.csv'
import human_csv as _hc          # 사람 파일은 utf-8-sig → cp949 순으로 읽는다 (2026-09-08)
CW, _CW_ENC = _hc.read_by_ticker(_CW)
# 스킬 심층분석 — stock-deep-analysis 스킬 보고서의 색인(deep_analysis_index.csv, 사람 소유).
#   ★ (2026-09-08) 스킬이 04_가이드문서에 보고서를 쌓아도 시트·대시보드는 그 존재를 몰랐다.
#     색인은 append-only, 티커별 **최신 행**만 시트로 간다. 스킬점수(H)는 값 그대로, 심층분석(R)은
#     판정·분석일·파일을 합친 표시이며 sla.json(deep_analysis)을 넘기면 ⚠만료를 앞에 붙인다.
#     스킬 점수는 시트 「투자점수」와 산식이 다르다 — 옮기기만 하고 비교·덮어쓰기는 안 한다.
DEEP_STALE_DAYS = 90
_DA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'deep_analysis_index.csv')
DA = {}
for _r in _hc.read_rows(_DA)[0]:
    _t = (_r.get('ticker') or '').strip().upper()
    if _t and (_r.get('analyzed_on') or '') >= (DA.get(_t, {}).get('analyzed_on') or ''):
        DA[_t] = _r
def _deep_cell(t, today):
    r = DA.get(t)
    if not r:
        return ''
    try:
        age = (today - dt.date.fromisoformat(r['analyzed_on'].strip())).days
    except ValueError:
        age = None
    stale = '⚠만료 ' if (age is not None and age > DEEP_STALE_DAYS) else ''
    return f"{stale}{(r.get('skill_verdict') or '').strip()} · {r['analyzed_on'].strip()} · {(r.get('file') or '').strip()}".strip(' ·')

# ARK 보유 — 다른 트랙이 이식한 ark_holdings_*.json(공식 Holdings PDF 파싱본). 가장 최근 기준일 파일.
#   ★ 기준일이 낡으면 값을 지우지 않고 **만료 표시**를 붙인다 — 허용일은 sla.json(ark_holdings).
#     ARK 편입은 후보 발굴 신호일 뿐 매수 근거가 아니다(역할 G).
ARK_STALE_DAYS = 30
import glob as _glob
_ark_files = sorted(_glob.glob('/home/claude/ark_holdings_*.json'))
ARK, ARK_ASOF, ARK_FUND_ASOF = {}, None, {}
if _ark_files:
    _ark = json.load(open(_ark_files[-1], encoding='utf-8'))
    for _code, _fd in _ark.items():
        _a = _fd.get('asOf') or ''
        if _a:
            ARK_FUND_ASOF[_code] = dt.date(int(_a[6:10]), int(_a[0:2]), int(_a[3:5]))
        for _h in _fd.get('holdings') or []:
            if _h.get('ticker'):
                ARK.setdefault(_h['ticker'], set()).add(_code)
    ARK_ASOF = max(ARK_FUND_ASOF.values()) if ARK_FUND_ASOF else None
ARK_AGE = (TODAY - ARK_ASOF).days if ARK_ASOF else None
#   ★ (2026-09-08) 펀드마다 기준일이 다르다 — ETF 5종은 매 거래일, ARKVX는 월말. 종목의 기준일은
#     「그 종목을 가진 펀드 중 가장 최신 기준일」이고, 만료도 그 날짜로 따진다. 전체 최신일(ARK_ASOF)을
#     모든 종목에 붙이면 ARKVX에만 있는 종목이 석 달 된 신호를 오늘 신호처럼 달게 된다.
def _ark_cell(t):
    if t not in ARK:
        return ''
    _d = max(ARK_FUND_ASOF[c] for c in ARK[t] if c in ARK_FUND_ASOF)
    _stale = '⚠만료 ' if (TODAY - _d).days > ARK_STALE_DAYS else ''
    return f"{_stale}{len(ARK[t])}펀드 · {_d.strftime('%m-%d')}"
# 게이트 정책 — core_gate.json 한 곳. 계산은 core_gate.py 한 벌.
import core_gate as _cg
GATE = _cg.load_policy()

C = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/costs.csv', encoding='utf-8-sig'))}
PX, PXD = {}, {}
for r in csv.DictReader(open(f'{OUT}/prices.csv')):
    PX[r['ticker']] = float(r['adjclose']); PXD[r['ticker']] = r['date']
SECN = {'semi': '반도체', 'soft': '소비자·소프트웨어', 'heal': '헬스케어', 'fin': '금융',
        'infra': 'AI 인프라', 'power': '전력·에너지', 'aero': '항공우주·방위'}

# ── GOOGLEFINANCE 심볼.
#   기본은 **티커 그대로**다. 거래소 접두어(NASDAQ:/NYSE:)를 내가 짐작해서 붙이면,
#   틀렸을 때 오히려 조회가 깨진다 — 맨 티커는 미국 상장분에 대해 대체로 해석된다.
#   확신이 있는 예외만 아래에 적는다. 시트에서 행 단위로 덮어쓸 수 있게 열로 내보낸다.
GF_OVERRIDE = {}                     # 예: {'MUFG': 'NYSE:MUFG'}
# 심볼을 **검증하지 못한** 종목. 열은 그대로 내보낸다 — 시트가 실패하면 CSV로 되돌아가고
#   그 사실이 행마다 「출처」로 적히므로, 미리 비워서 시도조차 막을 이유가 없다.
GF_UNVERIFIED = {'SPCX': '2026-06-12 상장 — 구글 파이낸스 수록 여부를 이 컨테이너에서 확인할 수 없다'}

print("① 적재")
# ★ 2026-09-26 — 종목 수를 상수(69)로 박지 않는다. 명단은 universe_members.csv 한 곳이고, 여기서는
#   「0층이 그 명단을 하나도 흘리지 않았다」를 검사한다(명단이 늘면 검사도 같이 는다).
_N_MEMBERS = sum(1 for r in csv.DictReader(open('/home/claude/universe_members.csv', encoding='utf-8-sig')) if (r.get('ticker') or '').strip())
chk("유니버스 종목 수 = 명단 파일(universe_members.csv) 종목 수", len(U), _N_MEMBERS)
# ★ 신규 5종목(2026-09-01 추가: ETN·LHX·LLY·OKLO·TWST)은 한동안 사람이 매긴 점수가 없었다.
#   채점 전에는 시트에도 '미채점'으로 정직하게 내보냈다 — 없는 값을 0이나 다른 종목의
#   점수로 지어내지 않는다 (s4_view.py와 같은 원칙).
# ★ 2026-09-02: score5b_full.py로 이 5종목도 정식 채점을 마쳤다 — 이제 35종목 전부 점수를 가진다.
_noj = sorted(t for t in U if not J.get(t, {}).get('judgment_score'))
# ★ 2026-09-07 — 「전부 점수를 가진다」를 「점수가 없으면 사유가 있다」로 바꾼다.
#   데이터가 없어 채점을 못 하는 종목이 생겼다(CCJ·SOFI·PLTR). 예전 검사는 그걸 「반드시
#   채점하라」로 강요했고, 강요하면 없는 값을 만들게 된다. 대신 **사유 없이 빠지는 것**을
#   막는다 — unscored_reasons.json에 없는 미채점 종목이 있으면 깨진다. 반대로 채점된
#   종목이 사유 목록에 남아 있어도 깨진다(설명이 실물보다 오래 살지 않는다).
_UR = '/home/claude/unscored_reasons.json'
_HOLD = set(json.load(open(_UR, encoding='utf-8'))['종목']) if os.path.exists(_UR) else set()
print("     채점 보류(사유 기록됨):", ' · '.join(sorted(_HOLD)) or '없음')
chk("점수가 없는 종목은 전부 unscored_reasons.json에 사유가 있다", sorted(set(_noj) - _HOLD), [])
chk("채점된 종목이 보류 목록에 남아 있지 않다",
    sorted(t for t in _HOLD if J.get(t, {}).get('judgment_score')), [])
chk("전 종목 신뢰도 보유", sorted(t for t in U if t in S['signals']), sorted(U))
chk("전 종목 바구니 배정 보유", sorted(t for t in U if t in BASK), sorted(U))

# ── 시트가 받을 열. **시트에서 손으로 고칠 수 없는 값만** 넣는다.
# ★ 2026-09-11 재배열 — 값은 그대로, 열 "순서"를 **갱신 메커니즘 3단계**로 다시 묶었다.
#   "데일리 루틴으로 병목 없이 자동 갱신되는가"를 신부헌님이 물어봐서, 실제로 확인한 결과를
#   그대로 순서에 반영한다 (검증 근거는 온톨로지.md "왜 A~AS를 갱신 메커니즘 3단으로 다시
#   묶었는가" 절 참고):
#     1단 자동·병목없음 — 파이프라인이 매 실행마다 스스로 최신 상태를 유지하고, 시세 수집이
#        막혀도(2026-09-11 실측: prices.csv가 09-04에서 정체) 영향을 안 받는 열.
#     2단 자동·시세/데이터수집 병목 — 계산 로직 자체는 자동이지만 입력(시세·컨센서스 등)이
#        예약작업이 아니라 세션에서만 수집되는 구조(2026-09-06 결정, 이유는 온톨로지.md
#        "시세는 어디서 오고" 절)라 실제로는 그 수집이 안 되면 정체된다.
#     3단 사람 손 — 재채점·밸류에이션 워크북 편집·core_watch.csv/deep_analysis_index.csv
#        갱신·ARK PDF·NBIM 재조회처럼, 신부헌님(또는 정해진 외부 자료)이 직접 움직여야만
#        값이 바뀐다. 이 시스템의 핵심 원칙("AI가 스스로 판단 기준을 만들지 않는다")이 애초에
#        이 열들의 자동화를 막는다 — 결함이 아니라 설계다.
#   Code.gs·gas_sim.js·verify_pipeline.py 전부 헤더 "이름"으로만 값을 찾으므로(열 위치
#   하드코딩 없음 — refreshMetrics()의 g(v[i], '헤더명') 패턴), 순서를 바꿔도 안전하다.
#   같은 3단 구분을 Code.gs v5.9의 applyMetricTierColors_()가 헤더 배경색으로도 표시한다 —
#   이 COLS 순서와 그 함수의 티어 사전이 어긋나면 verify_pipeline.py가 잡는다.
COLS = [
    # ── 1단: 자동 · 병목없음 (식별 + 시세 없이도 매일 정확한 자동 열)
    ('ticker', '티커'), ('name', '종목명'), ('sector', '섹터'), ('basket', '바구니'),
    ('gf_symbol', '구글심볼'),
    ('filing_alert', '공시신호'),
    ('health_why', '건전성공란사유'),
    ('val_freshness', '밸류신선도'),
    ('last_filing', '최근공시일'), ('conf_fin_age', '재무경과일'),
    ('cost_bps_1M', '거래비용bp'), ('watch_added', '감시시작'),

    # ── 2단: 자동 · 시세/데이터수집 병목 (로직은 자동, 입력이 세션 수집에 걸려 있음)
    ('price', '기준종가'), ('price_date', '가격일'),
    ('ma50', '50일선'), ('ma50_gap', '50일선괴리'),
    ('adj_quality', '수정주가'), ('conf_px_obs', '가격관측치'), ('confidence', '신뢰도'),
    ('horizon', '매매기간성향'),
    ('weekly_watch', '주간관측'), ('recent_change', '최근변화'), ('prediction_check', '예측정확도'),
    ('rebuild_queue', '재빌드대기'),
    ('core_gate', '코어게이트'),
    ('val_upside_now', '현재가여력'), ('val_drift', '기준가괴리'), ('val_cons_drift', '컨센서스괴리'),

    # ── 3단: 사람 손 — 재채점/워크북 편집/사람 소유 파일/외부 자료 수동 갱신
    ('verdict', '판정'), ('score', '투자점수'), ('attractiveness', '매력도'),
    ('health_grade', '건전성등급'), ('health_points', '건전성점수'),
    # 2026-09-26 A6 — 건전성 v2(tools/health_score.py · 정책 health_rubric.json). v1(사람) 옆에 나란히. 투자점수는 rubric의 source가 정한다.
    ('health_v2', '건전성v2'), ('health_v2_grade', '건전성v2등급'), ('health_v2_basis', '건전성v2근거'),
    ('key_multiple', '핵심배수'),
    ('scored_on', '채점일'),
    ('val_target', '목표주가'), ('val_horizon', '투자기간'),
    ('val_thesis', '논지'), ('val_kills', '킬기준'),
    ('core_status', '코어상태'), ('skill_score', '스킬점수'), ('deep_analysis', '심층분석'),
    ('recent_feedback', '최근의견'),
    ('ark_funds', 'ARK편입수'),
    ('nbim_flag', 'ESG관찰'),
]

rows = []
for t in sorted(U):
    sg = S['signals'][t]
    # 사람이 매긴 값이 없는 신규 종목은 빈 값으로 내보낸다 (0이나 '미채점' 문구로 지어내지 않되,
    # verdict만 화면과 같은 관례로 표시한다 — s4_view.py와 동일한 원칙).
    j = J.get(t) or dict(judgment_score='', verdict='미채점', health_grade='', health_points='',
                         key_multiple='신규 편입 — 아직 분석하지 않았다', scored_on='')
    rows.append({
        'ticker': t, 'name': U[t]['name'], 'sector': SECN.get(U[t]['sector'], U[t]['sector']),
        'basket': BASK.get(t, ''),
        'gf_symbol': GF_OVERRIDE.get(t, t),
        'price': f'{PX[t]:.4f}' if t in PX else '', 'price_date': PXD.get(t, ''),
        'score': j['judgment_score'], 'verdict': j['verdict'],
        'health_grade': j['health_grade'], 'health_points': j['health_points'],
        'health_v2': (HV2.get(t) or {}).get('health_v2', ''),
        'health_v2_grade': (HV2.get(t) or {}).get('grade_v2', ''),
        'health_v2_basis': (' · '.join(x for x in ((HV2.get(t) or {}).get('note', ''), (HV2.get(t) or {}).get('basis', '')) if x)),
        # ★ 2026-09-18 — 3층의 「신뢰도」 환산 곡선이 컨테이너 초기화로 유실됐다.
        #   지어내지 않고 비우기로 했으므로(사용자 결정) overall이 None일 수 있다.
        #   공란은 미달이 아니다 — core_gate.json 원칙 ②와 같은 취급이다.
        'confidence': ('' if sg['conf']['overall'] is None
                       else f"{sg['conf']['overall']:.3f}"),
        'conf_px_obs': sg['conf']['n_px'],
        'conf_fin_age': (sg['conf']['fin_age_days'] if sg['conf']['fin_age_days'] is not None else ''),
        'adj_quality': ('수정주가' if sg['conf']['adj'] == 'adjusted' else '종가만'),
        'last_filing': sg['status']['last_known'] or '',
        'key_multiple': j['key_multiple'],
        'cost_bps_1M': C[t]['cost_bps_1M'] if t in C else '',
        'watch_added': U[t]['watch_added'], 'scored_on': j['scored_on'],
        'horizon': HZ.get(t, {}).get('label', ''),
        'attractiveness': attractiveness_of(
            j['judgment_score'], j['verdict'], j['health_grade'],
            sg['conf']['overall'], j.get('analyst_upside_pct')),
        'recent_feedback': (f"{FB[t]['date']} · {FB[t]['opinion']}" if t in FB else ''),
        'filing_alert': (
            f"{FA[t]['form']} · {FA[t]['filed_date']} · "
            f"{FA[t]['reason'][:40]}{'…' if len(FA[t]['reason']) > 40 else ''}"
            if t in FA else ''
        ),
        'nbim_flag': (NB[t]['cell'] if t in NB else ''),
        'weekly_watch': (
            f"{TS[t]['health_grade']} · 50일선 {TS[t]['ma50_pct']}%" if t in TS
            else LS_W.get(t, '')
        ),
        'recent_change': (
            f"{CE[t]['type']} · {CE[t]['from_to']} · {CE[t]['date']}" if t in CE
            else LS_C.get(t, '')
        ),
        'prediction_check': (
            f"{PC[t]['verdict']} · 실현 {PC[t]['realized_return_pct']}% ({PC[t]['verified_on']} 검증)"
            if t in PC else LS_P.get(t, '')
        ),
        'val_target': VS.get(t, {}).get('target_price', ''),
        'val_horizon': VS.get(t, {}).get('horizon', ''),
        'val_freshness': VS.get(t, {}).get('freshness', ''),
        'rebuild_queue': ' / '.join(RQ.get(t, [])),
        'ma50': (f"{MA[t]['ma50']:.2f}" if t in MA else ''),
        'ma50_gap': (f"{MA[t]['disp']:+.1f}%" if t in MA else ''),
        'health_why': ('' if (j.get('health_grade') or '').strip()
                       else _cg.health_blank_why(j.get('score_basis'))[1]),
        'core_status': (CW.get(t, {}).get('status') or '').strip(),
        'skill_score': (DA.get(t, {}).get('skill_score') or '').strip(),
        'deep_analysis': _deep_cell(t, TODAY),
        'ark_funds': _ark_cell(t),
        'val_upside_now': VS.get(t, {}).get('upside_now', ''),
        'val_drift': VS.get(t, {}).get('price_drift', ''),
        'val_cons_drift': VS.get(t, {}).get('consensus_drift', ''),
        'val_thesis': VS.get(t, {}).get('thesis', ''),
        'val_kills': VS.get(t, {}).get('kills', ''),
    })

# ── 코어게이트 판정 — 행이 완성된 뒤(매력도·신뢰도·50일선이 한 행에 모인 뒤) ───────────
for r in rows:
    _j = J.get(r['ticker']) or {}
    _res, _why = _cg.evaluate({
        '투자점수': r['score'], '매력도': r['attractiveness'], '건전성등급': r['health_grade'],
        'score_basis': _j.get('score_basis'), '신뢰도': r['confidence'], '판정': r['verdict'],
        '기준종가': r['price'], '50일선괴리': r['ma50_gap'],
    }, GATE)
    r['core_gate'] = _res + (f' — {_why}' if _why else '')

path = '/home/claude/sheet_export.csv'
with open(path, 'w', encoding='utf-8-sig', newline='') as fo:
    w = csv.writer(fo)
    w.writerow([ko for _, ko in COLS])
    for r in rows:
        w.writerow([r[k] for k, _ in COLS])

print("\n② 내보내기")
chk("행 수 = 유니버스", len(rows), len(U))
# ★ 2026-09-03: OII·CRCL은 Alpha Vantage 일일 쿼터 소진으로 당시 세션엔 가격을 못 받았다 —
#   빈 칸으로 정직하게 남기지, 0이나 다른 종목 값을 빌려 채우지 않았다.
# ★ 2026-09-04: 전체 파이프라인 재실행 준비 중 두 종목의 가격을 Alpha Vantage로 새로 받아
#   prices_av/OII.csv·CRCL.csv를 채웠다 — 이제 현재가가 빈 행은 하나도 없어야 한다(빈 게
#   있어도 된다로 관문을 느슨하게 풀지 않는다 — 다른 종목이 빠지면 그건 진짜 결함이다).
# ★ 2026-09-07 — 신규 편입 10종목은 사용자가 오늘 범위에서 시세를 뺐다(Alpha Vantage 무료
#   한도 소진). 「현재가가 빈 행이 없다」를 그대로 두면 없는 시세를 채우라고 강요하게 된다.
#   대신 **시세가 빈 종목은 정확히 prices.csv에 없는 종목과 같아야 한다**로 바꾼다 —
#   시세 파일에 있는데 시트에서 빈 칸이 되면(전달 과정에서 흘리면) 이 검사가 깨진다.
_px_have = {r['ticker'] for r in csv.DictReader(
    open('/home/claude/pipeline/out/prices.csv', encoding='utf-8-sig'))}
_noprice = sorted(r['ticker'] for r in rows if not r['price'])
print(f"     현재가 없는 종목 {len(_noprice)}: {' · '.join(_noprice) or '없음'}")
chk("현재가가 빈 종목은 시세 파일에 없는 종목과 정확히 같다 (있는 시세를 흘리지 않았다)",
    _noprice, sorted(set(U) - _px_have))
# 신규 5종목은 위 ①에서 이미 확인한 대로 아직 사람이 매긴 점수가 없다 — 여기서도 같은 5종목만
# 빈 값이어야 한다 (그 외 종목에 빈 점수가 생기면 그건 진짜 결함이다).
chk("점수가 빈 행은 신규 5종목뿐", [r['ticker'] for r in rows if not r['score']], _noj)
# ★ 2026-09-26 — 이 검사는 **3층과 정반대를 주장하고 있었다.** 3층(s3_signals.py)은
#   「신뢰도 점수를 지어내지 않았다 (네 축과 overall이 전부 비어 있다)」를 검사한다 —
#   환산 곡선이 2026-09-18 컨테이너 초기화로 유실됐고, 사용자 결정대로 채우지 않고 비웠다.
#   그런데 여기서는 「모든 행에 신뢰도가 있다」를 요구해 69종목 전부가 걸렸다.
#   지켜야 하는 것은 「값이 있다」가 아니라 **「3층이 비운 것과 정확히 같다」**이다 —
#   3층엔 값이 있는데 여기서 흘렸으면 그때 깨진다.
_conf_blank = sorted(r['ticker'] for r in rows if not r['confidence'])
chk("신뢰도 공란은 3층이 비운 종목과 정확히 같다 (있는 값을 흘리지도, 없는 값을 지어내지도 않는다)",
    _conf_blank, sorted(t for t in U if S['signals'].get(t, {}).get('conf', {}).get('overall') is None))
if _conf_blank:
    print(f"     신뢰도 공란 {len(_conf_blank)}종목 — 3층 환산 곡선이 2026-09-18에 유실됐다. "
          "공란은 미달이 아니다(core_gate.json 원칙 ②).")
chk("모든 행에 매매기간성향 라벨이 있다 (판단보류도 라벨이다)",
    [r['ticker'] for r in rows if not r['horizon']], [])
chk("모든 행에 매력도 등급이 있다", [r['ticker'] for r in rows if not r['attractiveness']], [])
chk("매력도는 S/A/B/C/D/평가불가 중 하나다",
    set(r['attractiveness'] for r in rows) <= {'S','A','B','C','D','평가불가'}, True)
chk("고위험 투기 판정 종목은 매력도가 C 이하다",
    all(r['attractiveness'] in ('C','D') for r in rows if r['verdict'] == '고위험 투기'), True)
# ★ 시트가 이 파일을 그대로 믿게 되므로, 사람이 고칠 값이 섞이면 안 된다.
chk("보유수량·현금 같은 **사용자 소유 값**은 내보내지 않는다 (시트가 소유한다)",
    [k for k, _ in COLS if k in ('qty', 'quantity', 'cash', 'avg_cost', 'nav')], [])
# ── 재빌드대기 열 (2026-09-07) ─────────────────────────────────────────────────
#   ★ 이 열의 위험은 「조용히 비는 것」이다. 9i층 출력이 안 오거나 키 이름이 어긋나면
#     칸이 전부 공란이 되는데, 공란은 「재빌드할 게 없다」로 읽힌다 — 좋은 소식처럼 보인다.
#     그래서 대기열 건수와 이 열의 채워진 행 수가 **같은지**를 본다.
chk("재빌드대기 열이 찬 행 수 = 9i층 대기열의 종목 수 (열이 조용히 비지 않는다)",
    sum(1 for r in rows if r['rebuild_queue']),
    len({i['ticker'] for i in (_rq_raw.get('items') or []) if i['ticker'] in set(U)}))
#   대기열에 있는데 유니버스 밖인 종목은 시트에 자리가 없다. 그런 게 생기면 값이 조용히
#   버려지는 것이므로 드러낸다(지금은 워크북=유니버스라 0이어야 한다).
chk("대기열 종목이 전부 시트에 자리가 있다 (갈 곳 없는 신호를 만들지 않는다)",
    sorted({i['ticker'] for i in (_rq_raw.get('items') or [])} - set(U)), [])
#   사유 라벨을 못 옮기면 영어 코드가 그대로 시트에 나간다. 그걸 막는다.
# ── 코어 관련 여섯 열 (2026-09-07 저녁) ───────────────────────────────────────────
chk("50일선이 있는 행 = build_ops가 가격을 가진 종목 (옮기다 흘리지 않았다)",
    sorted(r['ticker'] for r in rows if r['ma50']), sorted(t for t in MA if t in set(U)))
chk("건전성 공란인 행은 전부 사유가 있다 (사유 없는 공란은 이제 없다)",
    sorted(r['ticker'] for r in rows if not (r['health_grade'] or '').strip()
           and (r['score'] or '').strip() and not r['health_why']), [])
chk("건전성이 있는 행에는 공란 사유가 없다 (설명이 실물보다 오래 살지 않는다)",
    sorted(r['ticker'] for r in rows if (r['health_grade'] or '').strip() and r['health_why']), [])
_gate_vals = {r['core_gate'].split(' — ')[0] for r in rows}
chk("코어게이트 값이 정의된 여섯 가지 안에 있다",
    sorted(_gate_vals - {'통과', '대기(50일선 아래)', '시세 대기', '자료 대기', '관찰(투기)', '미달', '미채점'}), [])
_wait = [r['ticker'] for r in rows if r['core_gate'].startswith('시세 대기')]
# 투기 판정은 시세보다 먼저 걸린다(관찰) — 시세가 와도 코어 후보가 아니므로 대기로 세지 않는다.
chk("「시세 대기」 = 기준종가가 빈 채점 종목 중 투기가 아닌 것 (없는 값을 미달로 세지 않는다)",
    sorted(_wait), sorted(r['ticker'] for r in rows if not r['price'] and (r['score'] or '').strip()
                          and '투기' not in (r['verdict'] or '')))
chk("코어상태는 core_watch.csv에 적힌 종목에만 있다 (파이프라인이 사람 값을 만들지 않는다)",
    sorted(r['ticker'] for r in rows if r['core_status']), sorted(t for t in CW if t in set(U)))
chk("core_watch.csv의 종목이 전부 유니버스에 있다 (갈 곳 없는 사람 입력을 버리지 않는다)",
    sorted(t for t in CW if t not in set(U)), [])
# 심층분석 — 색인에 있는 종목만 값이 있고, 스킬점수는 심층분석 없이 혼자 서지 않는다.
chk("스킬점수가 있는 행 = 색인(deep_analysis_index.csv)에 있는 유니버스 종목 (파이프라인이 점수를 만들지 않는다)",
    sorted(r['ticker'] for r in rows if r['skill_score']), sorted(t for t in DA if t in set(U) and DA[t].get('skill_score')))
chk("심층분석이 비면 스킬점수도 빈다 (색인 없는 점수는 없다)",
    sorted(r['ticker'] for r in rows if r['skill_score'] and not r['deep_analysis']), [])
_stale_da = sorted(t for t in DA if t in set(U) and (TODAY - dt.date.fromisoformat(DA[t]['analyzed_on'].strip())).days > DEEP_STALE_DAYS)
chk("심층분석 분석일이 허용일(90)을 넘긴 종목은 값 앞에 ⚠만료가 붙는다 (낡은 판정이 오늘 판정처럼 앉지 않는다)",
    sorted(r['ticker'] for r in rows if r['deep_analysis'].startswith('⚠만료')), _stale_da)
print(f"     심층분석 색인 {len(DA)}종목 · 유니버스 내 {sum(1 for t in DA if t in set(U))} · 만료 {len(_stale_da)} · 허용 {DEEP_STALE_DAYS}일")
if ARK_ASOF:
    print(f"     ARK 기준일 {ARK_ASOF} · {ARK_AGE}일 경과 · 허용 {ARK_STALE_DAYS}일 → "
          f"{'⚠만료 표시' if ARK_AGE > ARK_STALE_DAYS else '유효'} · 유니버스 내 보유 {sum(1 for r in rows if r['ark_funds'])}종목")
    # 종목별로 「가진 펀드 중 최신 기준일」이 허용일을 넘긴 것만 ⚠만료여야 한다 — 전체 최신일이 아니다.
    _exp_stale = sorted(r['ticker'] for r in rows if r['ticker'] in ARK and
                        (TODAY - max(ARK_FUND_ASOF[c] for c in ARK[r['ticker']] if c in ARK_FUND_ASOF)).days > ARK_STALE_DAYS)
    chk("ARK 기준일이 허용일을 넘긴 종목에만 ⚠만료가 붙는다 (펀드별 기준일 — 낡은 신호가 오늘 신호처럼 앉지 않는다)",
        sorted(r['ticker'] for r in rows if r['ark_funds'].startswith('⚠만료')), _exp_stale)
    _fa = ' · '.join(c + ' ' + d.strftime('%m-%d') for c, d in sorted(ARK_FUND_ASOF.items()))
    print(f"     펀드별 기준일: {_fa} · 만료 종목 {len(_exp_stale)}")
else:
    print("     ARK 보유 파일 없음 — ARK편입수 열은 전부 공란 (정상)")
chk("재빌드대기 값에 옮기지 못한 영어 사유 코드가 남아 있지 않다",
    sorted({c for r in rows for c in ('filing', 'price', 'stale', 'event')
            if r['rebuild_queue'].startswith(c) or f'/ {c} ' in r['rebuild_queue']}), [])
_stale = max((TODAY - dt.date.fromisoformat(r['price_date'])).days for r in rows if r['price_date'])
print(f"     가격 최대 경과 {_stale}일 · 기준일 {TODAY}")

print("\n③ 시세 시계 분리")
# ★ 이 열이 있어야 시트가 심볼을 짐작하지 않는다. 짐작한 심볼이 틀리면 값이 사라지고,
#   사라진 값이 0으로 읽히는 순간 평가금액이 조용히 0이 된다 — 가장 나쁜 실패다.
chk("모든 행에 구글심볼이 있다", [r['ticker'] for r in rows if not r['gf_symbol']], [])
chk("구글심볼이 티커와 1:1", len({r['gf_symbol'] for r in rows}), len(rows))
# ★ 이름이 「현재가」면 시트에서 그게 실시간이라고 믿게 된다. 실제로는 파이프라인 시점의 종가다.
chk("가격 열 이름이 실시간을 참칭하지 않는다",
    [ko for k, ko in COLS if k == 'price'], ['기준종가'])
chk("실시간 가격은 이 파일이 소유하지 않는다 (시트가 GOOGLEFINANCE로 가져온다)",
    [k for k, _ in COLS if k in ('live_price', 'quote', 'last')], [])

json.dump(dict(
    generated=TODAY.isoformat(), n=len(rows),
    columns=[dict(key=k, label=ko) for k, ko in COLS],
    price_max_age_days=_stale,
    owned_by_pipeline=[ko for _, ko in COLS],
    owned_by_sheet=['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    owned_by_market=['실시간가', '실시간환율'],
    join_key='티커',
    clocks=dict(
        지표=('이 CSV. 파이프라인을 돌려 Drive에 덮어쓸 때만 움직인다.'),
        가격=('시장. 시트가 GOOGLEFINANCE로 직접 가져온다 — 약 20분 지연, 비공식.'),
    ),
    gf_symbol_default='티커 그대로',
    gf_override=GF_OVERRIDE,
    gf_unverified=GF_UNVERIFIED,
    note=('시트는 **거래내역만** 소유하고 지표는 이 파일이 매번 덮어쓴다. '
          '반대로 하면 화면 숫자와 원천이 갈라진다. '
          '시트에서 계산할 수 있게 되는 것: 보유수량·평단·실현손익·평가금액·비중·NAV — '
          '전부 지금 파이프라인에 없는 값이고, 검수에서 「해당 없음」으로 죽어 있던 항목들이다.'),
), open(f'{OUT}/sheet_schema.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  저장: sheet_export.csv ({len(rows)}행 × {len(COLS)}열) · sheet_schema.json")
import sys as _sys; _sys.exit(1 if NG else 0)


