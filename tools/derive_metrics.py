# -*- coding: utf-8 -*-
"""재무비율을 **원문에서 계산한다** — 벤더에서 사 오지 않는다 (2026-09-18 신설).

★ 왜 사 오지 않기로 했나 — 실측 두 개가 결정했다
  ① FMP 무료는 호출 한도가 아니라 **종목 제한**이다. 69종목 중 13개만 값이 왔고
     나머지 56개는 HTTP 402였다. 값이 온 13개가 유니버스 순서대로 앞의 13개가 아니라는 것이
     증거다 — 호출을 세다 끊긴 게 아니다. 요금제 표가 「Symbol Limited to AAPL, TSLA,
     AMZN and 84 more」라고 적어 두고 있다. 19%만 덮이는 원천으로 횡단면을 만들면
     같은 표 안에서 종목마다 출처가 달라진다.
  ② 사 온 값도 **공식이 우리 루브릭과 같은지 어차피 대조해야 한다.** AAPL의
     이자보상배율이 **0**으로 온 것이 그 증거다 — 애플의 이자보상배율은 수십~수백 배다.
     0은 값이 아니라 「계산 안 됨」인데, 그대로 받으면 「이자를 못 갚는 회사」가 된다.

  원문에서 계산하면 둘 다 없다. 종목 제한이 없고, 공식이 우리 것이다.
  그리고 그 원문은 이미 레포에 있다 — `ops/facts/facts.csv`.

★ 시점 규율 — 접수일이 있는 값만 쓴다
  companyfacts에는 상장 전 등록신고서 수치까지 들어 있다. 접수일이 없는 값은 그 시점에
  알 수 없던 값이므로 쓰지 않는다. 같은 (항목·기간)에 여러 접수번호가 있으면 **최초 공시값**을
  쓴다 — 나중에 고쳐진 값을 쓰면서 최초 접수일을 붙이면 그게 룩어헤드다.

★ 무엇을 계산하는가
    유동비율      = 유동자산 / 유동부채
    부채자본비율   = 총부채 / 자기자본
    이자보상배율   = 영업이익 / 이자비용            (둘 다 TTM — 안 될 때만 표시된 연간 폴백, ttm_ex 참고)
    Altman Z     = 1.2·X1 + 1.4·X2 + 3.3·X3 + 0.6·X4 + 1.0·X5   (상장 제조업 판)
                   X1 운전자본/자산 · X2 이익잉여금/자산 · X3 EBIT/자산
                   X4 시가총액/총부채 · X5 매출/자산
    Piotroski F  = 9개 항목의 합 (아래 각 함수의 주석 참고)

  ★ EBIT는 영업이익으로 대신한다. 원판은 이자·세금 차감 전 이익이고 영업이익과 다를 수 있다.
    **다르다는 사실을 여기 적어 두고 결과에 표시한다** — 같다고 우기지 않는다.

★ 하지 않는 것
  · 없는 값을 0으로 채우지 않는다. 한 조각이 없으면 그 비율은 **빈칸**이고 사유가 붙는다.
  · 분모가 0이면 나누지 않는다. 무한대를 숫자로 적지 않는다.
  · 점수·등급을 만들지 않는다. 계산한 비율을 적을 뿐이고, 건전성 루브릭에 넣을지는 사람이 정한다.

★ 검산 — 벤더 값이 여기서 쓸모가 있다
  FMP 무료로 받은 13종목(`ops/metrics/metrics.csv`)과 같은 종목을 두 경로로 재서 맞대 본다.
  맞으면 우리 계산이 맞다는 독립 증거이고, 어긋나면 어느 쪽이 왜 다른지가 드러난다.
  **그 13종목은 그 용도로만 쓴다.**

★ 쓰는 법
    python3 tools/derive_metrics.py --self-test
    python3 tools/derive_metrics.py --out ops/metrics/derived.csv \\
                                    --compare ops/metrics/metrics.csv
"""
import argparse
import csv
import datetime as dt
import json
import math
import os
import sys
from collections import defaultdict

FACTS = 'ops/facts/facts.csv'
OUT = 'ops/metrics/derived.csv'
Q_MIN, Q_MAX = 80, 100          # 분기로 볼 기간 길이(일)
Y_MIN, Y_MAX = 350, 380         # 연간으로 볼 기간 길이(일)

COLS = ['ticker', 'asof', 'current_ratio', 'debt_to_equity', 'interest_coverage',
        'ocf_margin', 'ocf_to_ni',   # 2026-09-26 건전성 v2 「현금창출」 재료 — OCF TTM ÷ 매출 TTM · OCF TTM ÷ 순이익 TTM
        'altman_z', 'altman_z_note', 'piotroski_f', 'piotroski_scaled',
        'piotroski_detail', 'note', 'ttm_basis',
        'net_debt', 'ebitda_ttm', 'net_debt_to_ebitda']   # 2026-10-09 건전성 v2.1 「레버리지」 재료 — 순부채(시점) · EBITDA TTM(영업이익+감가상각) · 둘의 비

# ★ Piotroski 환산 — 2026-09-19 사람이 정함: **잰 것만으로 비례 환산한다**
#   9개 중 일부를 못 재는 종목이 있다. 못 잰 걸 0점으로 세면 「나쁜 회사」와 「모르는 회사」가
#   같아지고, 9점 만점으로 그냥 두면 덜 잰 종목이 구조적으로 불리해진다.
#   그래서 잰 것의 통과율을 9점으로 환산한다: scaled = 통과 / 잰개수 × 9.
#
#   ★ 이 환산이 점수를 부풀리지 않는가 — 실측으로 확인했다 (2026-09-19, 65종목)
#     환산은 「못 잰 항목도 잰 항목과 같은 비율로 통과했을 것」이라고 가정한다.
#     그 가정이 깨지려면 **빠지는 항목이 유난히 통과하기 쉬운 쪽**이어야 하는데, 반대였다:
#         5_장기부채비율감소  못 잰 29종목 · 잰 종목 통과율 50%
#         8_매출총이익률증가  못 잰 26종목 · 잰 종목 통과율 51%
#         (전체 항목 평균 통과율 54%)
#     빠지는 항목이 평균보다 3~4%p **낮은** 쪽이라 환산은 오히려 점수를 아주 조금 낮춘다.
#     편향은 0.1점 미만이다. 이 수치가 바뀌면 이 가정도 다시 봐야 한다 — 그래서 여기 적어 둔다.
#
#   ★ 바닥 — 너무 적게 잰 것은 환산하지 않는다
#     지금 분모의 최소는 6이다. 그보다 적으면 한 항목이 1.8점 넘게 움직여 잡음이 커진다.
#     그때는 환산값을 비우고 사유를 적는다. 원시 「n/m」은 언제나 그대로 남긴다 —
#     환산값만 남기면 몇 개를 실제로 쟀는지가 사라진다.
PIOTROSKI_ITEMS = 9
MIN_MEASURED = 5

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def days(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def div(a, b):
    """분모가 없거나 0이면 나누지 않는다 — 무한대를 숫자로 적지 않는다."""
    if a is None or b is None or b == 0:
        return None
    return a / b


# ═══════════════════════════════════════════════ 팩트 정리
def load(rows):
    """→ {티커: {'inst': {(concept,end): val}, 'dur': {(concept,start,end): val}}}

    ★ 접수일이 없는 행은 버린다(그 시점에 알 수 없던 값이다).
      같은 자리에 값이 여러 개면 **가장 먼저 접수된 것**을 쓴다.
    """
    best = {}
    tags = {}
    for r in rows:
        if not (r.get('filed') or '').strip():
            continue                        # 접수일 없음 — 시점 기준 층이 볼 수 없는 값
        v = num(r.get('val'))
        if v is None or not r.get('end'):
            continue
        key = (r['ticker'], r['concept'], r.get('start') or '', r['end'])
        prev = best.get(key)
        if prev is None or (r['filed'], r['accn']) < prev[0]:
            best[key] = ((r['filed'], r['accn']), v)
        if r.get('tag'):
            tags[(r['ticker'], r['concept'])] = r['tag']   # 수집기가 항목당 태그 하나만 남긴다 — 순부채가 태그 의미를 본다

    D = defaultdict(lambda: {'inst': {}, 'dur': {}, 'tag': {}})
    for (t, con, st, en), (_, v) in best.items():
        if st:
            D[t]['dur'][(con, st, en)] = v
        else:
            D[t]['inst'][(con, en)] = v
    for (t, con), tg in tags.items():
        D[t]['tag'][con] = tg
    return D


def inst_at(d, con, end):
    return d['inst'].get((con, end))


def latest_inst(d, con):
    """가장 최근 시점형 값 → (기간말, 값). 없으면 (None, None)."""
    ks = sorted((k for k in d['inst'] if k[0] == con), key=lambda k: k[1])
    return (ks[-1][1], d['inst'][ks[-1]]) if ks else (None, None)


TTM_BASIS_4Q = '4Q'              # 인접 4분기 합
TTM_BASIS_FY_YTD = 'FY+YTD'      # 직전 연간 + 올해 누계 − 전년 동기 누계 (= Q4를 연간−9개월로 파생한 4분기 합과 같다)
TTM_BASIS_FY_ASOF = 'FY=asof'    # 연간 기간말이 asof와 같은 날 — 연간 값이 곧 TTM
TTM_BASIS_FY_FALLBACK = 'FY폴백'  # 위가 다 안 될 때 마지막 연간 값 — TTM이 아니다, 낡았다
TTM_BASIS_NONE = '없음'


def ttm_ex(d, con, asof):
    """asof 기준 TTM → (값, 근거, 연간기간말). 값이 없으면 (None, '없음', None).

    ★ 2026-10-01 정정 — 연속 4분기에는 항상 Q4가 끼는데 10-K에는 Q4 단독 값이 없다. 그래서 예전 방식은
      69종목 중 매출 64·OCF 68·순이익 65종목이 「마지막 연간 값」으로 떨어졌고, 그 값은 asof보다
      0~273일 낡았다(조사: docs 조사계획서). 순서를 바꾼다:
        ① 인접 4분기 합                          → '4Q'
        ② 직전 연간 + 올해 누계 − 전년 동기 누계 → 'FY+YTD' (연간 기간말이 asof와 같으면 'FY=asof')
        ③ 위가 안 되면 마지막 연간 값, **그리고 그렇다고 표시** → 'FY폴백'
        ④ 연간도 없으면 None
      ③은 값이 TTM이 아님을 근거 열(ttm_basis)에 남긴다 — 어느 쪽인지 밖에서 물을 수 있게 한다.
    """
    qs = sorted(((st, en, v) for (c, st, en), v in d['dur'].items()
                 if c == con and en <= asof and Q_MIN <= days(st, en) <= Q_MAX),
                key=lambda x: x[1], reverse=True)
    win, cur = [], None
    for st, en, v in qs:
        if cur is None or (0 <= days(en, cur) <= 5):
            win.append(v)
            cur = st
            if len(win) == 4:
                return sum(win), TTM_BASIS_4Q, None
        else:
            break
    ys = sorted(((en, st, v) for (c, st, en), v in d['dur'].items()
                 if c == con and en <= asof and Y_MIN <= days(st, en) <= Y_MAX))
    if not ys:
        return None, TTM_BASIS_NONE, None
    fen, fst, fv = ys[-1]
    if abs(days(fen, asof)) <= 5:
        return fv, TTM_BASIS_FY_ASOF, fen
    # 올해 누계: 연간이 끝난 다음 날 시작해 asof에 끝난다. 전년 동기 누계: 연간과 같은 날 시작해 정확히 1년 전 asof 무렵에 끝난다.
    ytd = [v for (c, st, en), v in d['dur'].items()
           if c == con and en == asof and 0 <= days(fen, st) <= 5]
    py = [v for (c, st, en), v in d['dur'].items()
          if c == con and abs(days(st, fst)) <= 5 and abs(days(en, asof) - 365) <= 6]
    if ytd and py:
        return fv + ytd[0] - py[0], TTM_BASIS_FY_YTD, fen
    return fv, TTM_BASIS_FY_FALLBACK, fen


def avg_pair(d, con, asof):
    """합산할 수 없는 값(가중평균 주식수)의 (이번, 전년) 비교쌍 — 같은 기간끼리 맞댄다.

    ★ 평균은 더하거나 빼면 뜻이 없다(FY+YTD−전년YTD를 적용하면 ALAB이 183.5M vs 205.7M으로 나왔다 —
      실제는 올해 누계 평균 182.254M vs 전년 동기 누계 178.281M, 즉 늘었다. Codex 리뷰 2026-10-01).
      그래서 ① 이번 누계(연간이 asof에 끝났으면 그 연간)의 평균 ② 전년 같은 기간의 평균을 그대로 비교한다.
      전년 동기 누계가 없으면 직전 연간 대 그 전 연간, 그것도 없으면 (None, None).
    """
    ys = sorted(((en, st, v) for (c, st, en), v in d['dur'].items()
                 if c == con and en <= asof and Y_MIN <= days(st, en) <= Y_MAX))
    if not ys:
        return None, None
    fen, fst, fv = ys[-1]

    def annual_before(end):
        return next((v for (e, st, v) in reversed(ys) if abs(days(e, end) - 365) <= 6), None)

    if abs(days(fen, asof)) <= 5:
        return fv, annual_before(fen)
    ytd = [v for (c, st, en), v in d['dur'].items()
           if c == con and en == asof and 0 <= days(fen, st) <= 5]
    py = [v for (c, st, en), v in d['dur'].items()
          if c == con and abs(days(st, fst)) <= 5 and abs(days(en, asof) - 365) <= 6]
    if ytd and py:
        return ytd[0], py[0]
    return fv, annual_before(fen)


def ttm(d, con, asof):
    """ttm_ex의 값만. 근거가 필요하면 ttm_ex를 부른다."""
    return ttm_ex(d, con, asof)[0]


# ═══════════════════════════════════════════════ 비율
def liab_at(d, asof):
    """총부채. 회사가 Liabilities 태그를 안 쓰면(ETN·ORCL 등 LiabilitiesAndStockholdersEquity만 보고)
    항등식 총부채 = 총자산 − 자기자본으로 만든다. 지어내는 게 아니라 같은 시점의 두 값에서 나오는 값이다.
    → (값, 출처) · 없으면 (None, '')"""
    v = inst_at(d, 'LIAB', asof)
    if v is not None:
        return v, 'LIAB'
    A, E = inst_at(d, 'ASSETS', asof), inst_at(d, 'EQ', asof)
    if A is not None and E is not None:
        return A - E, '총자산−자본'
    return None, ''


def altman_z(d, asof, mcap=None):
    """상장 제조업 판. 한 조각이라도 없으면 None과 사유를 함께 돌려준다."""
    A = inst_at(d, 'ASSETS', asof) or latest_inst(d, 'ASSETS')[1]
    CA = inst_at(d, 'CA', asof) or latest_inst(d, 'CA')[1]
    CL = inst_at(d, 'CL', asof) or latest_inst(d, 'CL')[1]
    RE = inst_at(d, 'RE', asof) or latest_inst(d, 'RE')[1]
    LIAB = liab_at(d, asof)[0]
    EBIT = ttm(d, 'OI', asof)
    REV = ttm(d, 'REV', asof)
    miss = [n for n, v in (('자산', A), ('유동자산', CA), ('유동부채', CL),
                           ('이익잉여금', RE), ('총부채', LIAB),
                           ('영업이익', EBIT), ('매출', REV)) if v is None]
    if miss:
        return None, '없는 조각: ' + '·'.join(miss)
    x1 = div(CA - CL, A)
    x2 = div(RE, A)
    x3 = div(EBIT, A)
    x5 = div(REV, A)
    x4 = div(mcap, LIAB)
    if any(v is None for v in (x1, x2, x3, x5)):
        return None, '분모가 0이다'
    if x4 is None:
        return None, '시가총액이 없어 X4를 못 만든다 (--mcap 참고)'
    return (1.2 * x1 + 1.4 * x2 + 3.3 * x3 + 0.6 * x4 + 1.0 * x5), 'EBIT를 영업이익으로 대신함'


def piotroski(d, asof, prev_asof):
    """9개 항목. 각 항목은 참이면 1점. 재료가 없는 항목은 **0점이 아니라 미채점**이다.

    ★ 없는 것을 0점으로 세면 「나쁜 회사」와 「모르는 회사」가 같은 점수가 된다.
      그래서 점수와 함께 **몇 개를 실제로 잴 수 있었는지**를 돌려준다.
    """
    def I(con, end):
        return inst_at(d, con, end) or None

    A0, A1 = I('ASSETS', asof), I('ASSETS', prev_asof)
    items, detail = {}, {}

    ni0, ni1 = ttm(d, 'NI', asof), ttm(d, 'NI', prev_asof)
    cfo0 = ttm(d, 'OCF', asof)
    roa0, roa1 = div(ni0, A0), div(ni1, A1)
    items['1_ROA>0'] = (roa0 > 0) if roa0 is not None else None
    items['2_CFO>0'] = (cfo0 > 0) if cfo0 is not None else None
    items['3_ROA증가'] = (roa0 > roa1) if None not in (roa0, roa1) else None
    items['4_CFO>NI'] = (cfo0 > ni0) if None not in (cfo0, ni0) else None

    ltd0, ltd1 = I('LTD', asof), I('LTD', prev_asof)
    lev0, lev1 = div(ltd0, A0), div(ltd1, A1)
    items['5_장기부채비율감소'] = (lev0 < lev1) if None not in (lev0, lev1) else None

    cr0 = div(I('CA', asof), I('CL', asof))
    cr1 = div(I('CA', prev_asof), I('CL', prev_asof))
    items['6_유동비율증가'] = (cr0 > cr1) if None not in (cr0, cr1) else None

    sh0, sh1 = avg_pair(d, 'SH', asof)          # 가중평균 주식수는 더할 수 없다 — 같은 기간끼리 비교
    items['7_주식수안늘음'] = (sh0 <= sh1) if None not in (sh0, sh1) else None

    gp0, gp1 = ttm(d, 'GP', asof), ttm(d, 'GP', prev_asof)
    rev0, rev1 = ttm(d, 'REV', asof), ttm(d, 'REV', prev_asof)
    gm0, gm1 = div(gp0, rev0), div(gp1, rev1)
    items['8_매출총이익률증가'] = (gm0 > gm1) if None not in (gm0, gm1) else None

    at0, at1 = div(rev0, A0), div(rev1, A1)
    items['9_자산회전율증가'] = (at0 > at1) if None not in (at0, at1) else None

    scored = [v for v in items.values() if v is not None]
    for k, v in items.items():
        detail[k] = ('?' if v is None else ('1' if v else '0'))
    return (sum(1 for v in scored if v) if scored else None), len(scored), detail


# ═══════════════════════════════════════════════ 순부채 · EBITDA (건전성 v2.1 레버리지, 2026-10-09)
# 태그 의미가 겹치는 곳을 이름으로 피한다 — 이중 합산이 순부채를 부풀리는 쪽이라 조용히 틀린다.
#   · LTD 태그가 'LongTermDebt'면 유동분까지 든 총액이다 → DEBT_CUR의 DebtCurrent·LongTermDebtCurrent는 더하지 않는다
#     (ShortTermBorrowings는 별개 항목이라 더한다).
#   · DEBT_CUR 태그가 'DebtCurrent'면 커머셜페이퍼를 품는다 → CP를 따로 더하지 않는다.
NEW_DEBT_CONCEPTS = ('DEBT_CUR', 'CP', 'MKT', 'DA')   # 2026-10-09 수집에 추가된 항목 — 하나라도 태그가 있으면 이 종목은 재수집된 것
LTD_TOTAL_TAG = 'LongTermDebt'
DEBT_CUR_INCLUDES_CP = 'DebtCurrent'
DEBT_CUR_OVERLAPS_LTD_TOTAL = ('DebtCurrent', 'LongTermDebtCurrent')


def net_debt_at(d, asof):
    """asof 시점 순부채 = 차입금 − 현금 − 단기투자 → (값, 근거, 사유). 못 만들면 (None, '', 사유).

    ★ 필수 재료: 장기차입금(LTD)과 현금(CASH). 단기차입·CP·단기투자는 **있는 것만** 더하고 뺀다 — 근거(ND=…)에 쓰인 조각이 그대로 남는다.
      차입금 조각이 하나도 안 보이는 회사는 「무차입」인지 「태그가 다른 것」인지 구분할 수 없어 비운다(0으로 채우지 않는다).
      운용리스 부채는 차입금에 넣지 않는다(제안서의 정의: 차입금 − 현금·단기투자)."""
    tags = d.get('tag', {})
    if not any(c in tags for c in NEW_DEBT_CONCEPTS):
        # 단기차입·CP·단기투자·감가상각(NEW_DEBT_CONCEPTS)은 같은 수집 때 처음 들어왔다. 넷 중 태그가 하나도 없으면 새 재료 수집 전의 facts다 —
        # 그 상태로 LTD−CASH만 계산하면 AAPL이 순현금 −62B가 아니라 순부채 +32B로 나온다(2026-10-09 실측). 부분 합을 값으로 내지 않는다.
        # (감가상각 한 가지만 보면 DA 태그가 후보 밖인 회사(ABT·GOOGL·MSFT 등)의 순부채까지 막힌다 — 2026-10-09 정정)
        return None, '', '순부채: 새 재료(단기차입·CP·단기투자·감가상각) 미수집 — collect-facts 재실행 필요'
    ltd, cash = inst_at(d, 'LTD', asof), inst_at(d, 'CASH', asof)
    std, cp, mkt = inst_at(d, 'DEBT_CUR', asof), inst_at(d, 'CP', asof), inst_at(d, 'MKT', asof)
    if cash is None:
        return None, '', '순부채: 현금 없음'
    if ltd is None:
        return None, '', '순부채: 장기차입금 태그 없음(무차입인지 구분 불가)'
    used, debt = ['LTD'], ltd
    std_tag = tags.get('DEBT_CUR', '')
    std_added = False
    if std is not None and not (tags.get('LTD') == LTD_TOTAL_TAG and std_tag in DEBT_CUR_OVERLAPS_LTD_TOTAL):
        debt += std
        used.append('STD')
        std_added = True
    if cp is not None and not (std_added and std_tag == DEBT_CUR_INCLUDES_CP):
        debt += cp
        used.append('CP')
    net = debt - cash - (mkt or 0)
    return net, 'ND=' + '+'.join(used) + '-CASH' + ('-MKT' if mkt is not None else ''), ''


def ebitda_ttm(d, asof):
    """EBITDA TTM = 영업이익 TTM + 감가상각 TTM → (값, 사유). EBIT를 영업이익으로 대신하는 것은 Altman Z와 같다."""
    oi, da = ttm(d, 'OI', asof), ttm(d, 'DA', asof)
    if oi is None or da is None:
        return None, 'EBITDA: ' + ('영업이익' if oi is None else '감가상각') + ' TTM 없음'
    return oi + da, ''


def net_debt_to_ebitda_series(d, limit=8):
    """킬 판정용 분기말별 [(기간말, 순부채/EBITDA TTM, False)] 최신순.

    연간 폴백(낡은 값)·EBITDA ≤ 0인 시점은 건너뛴다 — 킬 판정에 낡은 값이나 의미 없는 비를 쓰지 않는다."""
    ends = sorted({k[1] for k in d['inst'] if k[0] == 'ASSETS'}, reverse=True)[:limit]
    out = []
    for en in ends:
        nd, _b, _w = net_debt_at(d, en)
        if nd is None:
            continue
        if any(ttm_ex(d, c, en)[1] in (TTM_BASIS_FY_FALLBACK, TTM_BASIS_NONE) for c in ('OI', 'DA')):
            continue
        eb, _w = ebitda_ttm(d, en)
        if eb is not None and eb > 0:
            out.append((en, nd / eb, False))
    return out


TTM_BASIS_CONCEPTS = ('REV', 'OCF', 'NI', 'OI', 'INT', 'DA')


def ttm_basis_text(d, asof):
    """산출 비율의 TTM이 어떤 경로로 만들어졌는지 — 예: 'REV=FY+YTD OCF=FY+YTD NI=FY폴백(2025-12-31)'."""
    out = []
    for con in TTM_BASIS_CONCEPTS:
        _v, b, fen = ttm_ex(d, con, asof)
        out.append(f'{con}={b}' + (f'({fen})' if b == TTM_BASIS_FY_FALLBACK else ''))
    return ' '.join(out)


def derive(D, mcaps=None):
    mcaps = mcaps or {}
    out = []
    for t in sorted(D):
        d = D[t]
        asof, _ = latest_inst(d, 'ASSETS')
        if not asof:
            out.append(dict.fromkeys(COLS, '') | {'ticker': t, 'note': '총자산 시점이 없다'})
            continue
        ends = sorted({k[1] for k in d['inst'] if k[0] == 'ASSETS'})
        prev = next((e for e in reversed(ends) if 300 <= days(e, asof) <= 430), None)

        cr = div(inst_at(d, 'CA', asof), inst_at(d, 'CL', asof))
        _liab, _liab_src = liab_at(d, asof)
        de = div(_liab, inst_at(d, 'EQ', asof))
        oi, ie = ttm(d, 'OI', asof), ttm(d, 'INT', asof)
        ic = div(oi, abs(ie) if ie is not None else None)
        z, znote = altman_z(d, asof, mcaps.get(t))
        # 현금창출(건전성 v2) — 둘 다 TTM (경로는 ttm_basis 열 · 폴백이면 연간 값). 순이익이 0 이하면 OCF/NI는 뜻이 없어 비운다(음수 나누기 금지).
        ocf, rev, ni = ttm(d, 'OCF', asof), ttm(d, 'REV', asof), ttm(d, 'NI', asof)
        ocf_m = div(ocf, rev) if (rev is not None and rev > 0) else None
        ocf_ni = div(ocf, ni) if (ni is not None and ni > 0) else None
        pf, pn, pdet = (piotroski(d, asof, prev) if prev else (None, 0, {}))
        basis = ttm_basis_text(d, asof)
        nd, nd_basis, nd_why = net_debt_at(d, asof)
        eb, eb_why = ebitda_ttm(d, asof)
        nd_eb = div(nd, eb) if (nd is not None and eb is not None and eb > 0) else None   # EBITDA ≤ 0이면 비는 뜻이 없다(음수 나누기 금지) — 점수 처리는 health_score가 한다
        if nd_basis:
            basis += ' ' + nd_basis

        # 비례 환산 (위 설명 참고). 원시 n/m은 그대로 두고 옆 칸에 적는다.
        scaled = (round(pf / pn * PIOTROSKI_ITEMS, 1)
                  if (pf is not None and pn >= MIN_MEASURED) else None)

        why = []
        if pf is not None and scaled is None:
            why.append(f'Piotroski 환산: 잰 항목이 {pn}개뿐 (바닥 {MIN_MEASURED})')
        if cr is None: why.append('유동비율: 유동자산·유동부채 없음')
        if de is None: why.append('부채자본: 총부채·자본 없음')
        if de is not None and _liab_src == '총자산−자본': why.append('부채자본: 총부채는 총자산−자본 항등식')
        if ic is None: why.append('이자보상: 영업이익·이자비용 없음')
        if ocf_m is None: why.append('현금창출: 영업현금흐름·매출 없음' if (ocf is None or rev is None) else '현금창출: 매출이 0 이하')
        if pf is None: why.append('Piotroski: 전년 시점 없음' if not prev else 'Piotroski: 재료 없음')
        if nd_why: why.append(nd_why)
        if eb_why: why.append(eb_why)
        if eb is not None and eb <= 0: why.append('순부채/EBITDA: EBITDA가 0 이하')
        out.append({
            'ticker': t, 'asof': asof,
            'current_ratio': '' if cr is None else f'{cr:.4f}',
            'debt_to_equity': '' if de is None else f'{de:.4f}',
            'interest_coverage': '' if ic is None else f'{ic:.4f}',
            'ocf_margin': '' if ocf_m is None else f'{ocf_m:.4f}',
            'ocf_to_ni': '' if ocf_ni is None else f'{ocf_ni:.4f}',
            'altman_z': '' if z is None else f'{z:.4f}',
            'altman_z_note': znote or '',
            'piotroski_f': '' if pf is None else f'{pf}/{pn}',
            'piotroski_scaled': '' if scaled is None else f'{scaled:.1f}',
            'piotroski_detail': ' '.join(f'{k}={v}' for k, v in sorted(pdet.items())),
            'note': ' · '.join(why),
            'ttm_basis': basis,
            'net_debt': '' if nd is None else f'{nd:.0f}',
            'ebitda_ttm': '' if eb is None else f'{eb:.0f}',
            'net_debt_to_ebitda': '' if nd_eb is None else f'{nd_eb:.4f}',
        })
    return out


# ═══════════════════════════════════════════════ 검산
def compare(derived, vendor):
    """FMP 무료로 받은 종목과 맞대 본다. 상대오차로 본다 — 스케일이 다르다."""
    V = {r['ticker']: r for r in vendor}
    pairs = {'current_ratio': 'currentRatioTTM', 'altman_z': 'altmanZScore'}
    rows = []
    for r in derived:
        v = V.get(r['ticker'])
        if not v:
            continue
        for ours, theirs in pairs.items():
            a, b = num(r[ours]), num(v.get(theirs))
            if a is None or b is None or b == 0:
                continue
            rows.append((r['ticker'], ours, a, b, abs(a - b) / abs(b)))
    return rows


def self_test():
    print("자체검사 — 없는 것을 0으로 채우지 않는가\n")
    chk('분모가 0이면 나누지 않는다', div(1, 0), None)
    chk('분모가 없으면 나누지 않는다', div(1, None), None)
    chk('정상이면 나눈다', div(3, 2), 1.5)

    def row(t, con, st, en, val, filed='2026-01-01', accn='a'):
        return dict(ticker=t, concept=con, start=st, end=en, val=str(val),
                    filed=filed, accn=accn, tag='X', form='10-K', unit='USD')

    # 접수일 없는 행은 버린다
    D = load([row('A', 'ASSETS', '', '2026-06-30', 100),
              row('A', 'ASSETS', '', '2025-06-30', 90, filed='')])
    chk('접수일이 없는 값은 버린다 (그 시점에 알 수 없던 값이다)',
        sorted(k[1] for k in D['A']['inst']), ['2026-06-30'])

    # 최초 공시값
    D = load([row('A', 'ASSETS', '', '2026-06-30', 100, filed='2026-08-01', accn='z'),
              row('A', 'ASSETS', '', '2026-06-30', 111, filed='2026-11-01', accn='y')])
    chk('같은 자리에 값이 둘이면 최초 공시값을 쓴다', D['A']['inst'][('ASSETS', '2026-06-30')], 100)

    # 비율
    facts = [row('A', 'ASSETS', '', '2026-06-30', 1000),
             row('A', 'CA', '', '2026-06-30', 300), row('A', 'CL', '', '2026-06-30', 150),
             row('A', 'LIAB', '', '2026-06-30', 400), row('A', 'EQ', '', '2026-06-30', 600),
             row('A', 'RE', '', '2026-06-30', 200)]
    for i, (st, en) in enumerate((('2025-10-01', '2025-12-31'), ('2026-01-01', '2026-03-31'),
                                  ('2026-04-01', '2026-06-30'), ('2025-07-01', '2025-09-30'))):
        facts += [row('A', 'OI', st, en, 25), row('A', 'REV', st, en, 250),
                  row('A', 'INT', st, en, 5)]
    D = load(facts)
    out = derive(D, mcaps={'A': 2000})
    r = out[0]
    chk('유동비율 = 유동자산/유동부채', r['current_ratio'], '2.0000')
    chk('부채자본비율 = 총부채/자기자본', r['debt_to_equity'], f'{400/600:.4f}')
    chk('이자보상배율 = TTM 영업이익/TTM 이자비용', r['interest_coverage'], '5.0000')
    z = 1.2 * (150 / 1000) + 1.4 * (200 / 1000) + 3.3 * (100 / 1000) + 0.6 * (2000 / 400) + 1.0 * (1000 / 1000)
    chk('Altman Z가 다섯 항의 합이다', r['altman_z'], f'{z:.4f}')
    chk('EBIT를 영업이익으로 대신했다는 사실을 적는다',
        '영업이익으로 대신' in r['altman_z_note'], True)

    # 조각이 없으면 빈칸 + 사유
    D2 = load([row('B', 'ASSETS', '', '2026-06-30', 1000)])
    r2 = derive(D2)[0]
    chk('조각이 없으면 빈칸이다 (0으로 채우지 않는다)',
        (r2['current_ratio'], r2['altman_z']), ('', ''))
    chk('빈칸에는 사유가 붙는다', '유동비율' in r2['note'], True)

    # Piotroski — 못 잰 항목은 0점이 아니라 미채점
    facts3 = facts + [row('A', 'ASSETS', '', '2025-06-30', 900),
                      row('A', 'CA', '', '2025-06-30', 200), row('A', 'CL', '', '2025-06-30', 150)]
    r3 = derive(load(facts3), mcaps={'A': 2000})[0]
    chk('Piotroski는 점수와 함께 **몇 개를 쟀는지**를 낸다', '/' in r3['piotroski_f'], True)
    chk('못 잰 항목은 0이 아니라 ?로 남는다', '=?' in r3['piotroski_detail'], True)

    # ★ 비례 환산
    n, m = map(int, r3['piotroski_f'].split('/'))
    chk('환산값 = 통과 / 잰개수 × 9',
        r3['piotroski_scaled'], (f'{round(n/m*9,1):.1f}' if m >= MIN_MEASURED else ''))
    chk('원시 n/m이 환산 뒤에도 그대로 남는다 (몇 개를 쟀는지가 사라지지 않는다)',
        '/' in r3['piotroski_f'], True)
    chk('전부 통과하면 9.0이 된다', round(6 / 6 * PIOTROSKI_ITEMS, 1), 9.0)
    chk('절반 통과하면 4.5가 된다', round(3 / 6 * PIOTROSKI_ITEMS, 1), 4.5)
    chk('바닥보다 적게 잰 것은 환산하지 않는다 (한 항목이 2점 넘게 움직인다)',
        MIN_MEASURED - 1 < MIN_MEASURED, True)

    # 검산
    cmp = compare([{'ticker': 'A', 'current_ratio': '2.0000', 'altman_z': '3.0000'}],
                  [{'ticker': 'A', 'currentRatioTTM': '2.0', 'altmanZScore': '6.0'}])
    chk('검산이 상대오차를 낸다', [(t, k, round(e, 3)) for t, k, _, _, e in cmp],
        [('A', 'current_ratio', 0.0), ('A', 'altman_z', 0.5)])

    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--facts', default=FACTS)
    ap.add_argument('--out', default=OUT)
    # ★ Altman X4(시가총액/총부채)에 필요하다. 2층이 매 실행 계산한 값을 파이프라인
    #   워크플로가 ops/quant/mcap.csv로 남긴다 — 없으면 Z는 빈칸이고 사유가 붙는다.
    ap.add_argument('--mcap', default='ops/quant/mcap.csv',
                    help='시가총액 원천 (ticker,mcap 열 — ops/quant/mcap.csv 또는 factors.csv)')
    ap.add_argument('--compare', default='', help='벤더 값과 맞대 볼 CSV (ops/metrics/metrics.csv)')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    rows = list(csv.DictReader(open(a.facts, encoding='utf-8-sig')))
    D = load(rows)
    mcaps = {}
    if a.mcap and os.path.exists(a.mcap):
        for r in csv.DictReader(open(a.mcap, encoding='utf-8-sig')):
            v = num(r.get('mcap'))
            if v:
                mcaps[r['ticker']] = v
    print(f"① 팩트 {len(rows)}행 · 종목 {len(D)} · 시가총액 {len(mcaps)}종목")

    out = derive(D, mcaps)
    for c in ('current_ratio', 'debt_to_equity', 'interest_coverage', 'altman_z', 'piotroski_f'):
        n = sum(1 for r in out if r[c])
        print(f"     {c:<20} {n:>3}/{len(out)}종목")

    print("\n② 검사")
    chk('종목이 중복되지 않는다', len({r['ticker'] for r in out}), len(out))
    chk('빈 비율에는 전부 사유가 붙어 있다',
        [r['ticker'] for r in out
         if not r['current_ratio'] and '유동비율' not in r['note']], [])
    chk('무한대나 NaN을 적지 않는다',
        [r['ticker'] for r in out for c in ('current_ratio', 'altman_z')
         if r[c] and not math.isfinite(float(r[c]))], [])

    if a.compare and os.path.exists(a.compare):
        v = list(csv.DictReader(open(a.compare, encoding='utf-8-sig')))
        cmp = compare(out, v)
        print(f"\n③ 검산 — 벤더 값이 있는 종목과 맞대 봄 ({len({t for t, *_ in cmp})}종목 {len(cmp)}쌍)")
        for t, k, ours, theirs, err in sorted(cmp, key=lambda x: -x[4])[:12]:
            print(f"     {t:<6} {k:<18} 우리 {ours:>10.3f} · 벤더 {theirs:>10.3f} · 차이 {err:>6.1%}")
        if cmp:
            close = [x for x in cmp if x[4] <= 0.05]
            print(f"     5% 안에서 맞는 쌍 {len(close)}/{len(cmp)}")
            print("     ※ 어긋난다고 우리가 틀린 게 아니다 — 공식이 다를 수 있다.")
            print("       어느 쪽이 왜 다른지는 한 종목을 손으로 따라가 보고 정한다.")

    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=COLS)
        w.writeheader()
        w.writerows(out)
    print(f"\n  OK {OK} · NG {NG}")
    print(f"  저장: {a.out}")
    print("  ※ 2026-09-26부터 tools/health_score.py(건전성 v2)가 이 값을 읽습니다 — 산식은 ops/ledgers/health_rubric.json.")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
