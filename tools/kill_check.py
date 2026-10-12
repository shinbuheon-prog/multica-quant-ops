# -*- coding: utf-8 -*-
"""킬기준 판정 — 규칙(kill_rules.json)을 SEC 팩트(facts.csv)에 대 보고 종목별 킬상태를 만든다 (2026-09-26 A7 신설).

★ 왜
  밸류에이션 워크북 83종목의 킬기준 K1~K3(264문장)은 사람이 쓴 문장이라 매 실행 아무도 대 보지 않았다.
  「매출총이익률이 47% 밑으로」 같은 수치 조건은 원문 팩트로 매주 판정할 수 있다. 문장을 규칙으로 옮겨
  두면(kill_rules.json — 사람 소유 대장) 이 도구가 매 실행 판정하고, 시트 「킬상태」 열에 적는다.

★ 원칙
  · 규칙은 kill_rules.json 한 곳. 여기에는 임계값이 없다.
  · kind=quant 만 판정한다. qual(정성)·unstructured(아직 규칙으로 안 옮긴 문장)는 「정성」「미구조화」로 그대로 적는다 —
    판정한 척하지 않는다.
  · 팩트에 없는 재료(예: CAPEX 미수집)면 「판정불가 — 재료 없음」. 0으로 채우지 않는다.
  · 상태는 넷: 발동(조건이 창 길이만큼 연속 충족) · 근접(최근 분기가 임계의 근접대 안) · 미발동 · 판정불가.
    규칙이 아래 선택 필드를 가지면 둘이 더 생긴다 — 확인 대기 · 데이터 부족.

★ 규칙 규격 (kind=quant 한 행) — kill_rules.json `_kind`의 짧은 설명을 여기서 풀어 쓴다
  · metric        METRICS의 이름
  · op            < · <= · > · >=
  · threshold     문턱(숫자). 비어 있으면 옮기지 않는다 — float(None)에서 멈춘다
  · consecutive   최근 몇 분기 연속 충족이어야 발동인가(기본 1). 분기는 이웃(80~100일 간격)해야 한다
  · near          근접대 폭(기본 |문턱|×10%, 문턱 0이면 0.02)
  · direction     (선택 · 2026-10-12 B-3 2차 대표 결정) 「rising」 = 전분기보다 증가. 최근 consecutive개 분기 각각이
                  문턱을 넘고 **또** 바로 앞(이웃) 분기보다 커야 발동이다. 문턱만 넘고 방향이 아니면 「근접」.
                  이웃한 분기가 consecutive+1개가 안 되면(예: 한 분기뿐) 「데이터 부족」 — 방향을 지어내지 않는다.
                  rising 말고는 「판정불가 — 모르는 방향」(조용히 무시하지 않는다)
  · confirm_by    (선택 · 같은 결정) 날짜 YYYY-MM-DD, 한국 시간(KST) 기준. 오늘(KST) < confirm_by 이면 「발동」 대신
                  「확인 대기」를 낸다 — 근거값과 confirm_by를 detail에 적는다. confirm_by 당일부터는 평소처럼 판정한다.
                  발동이 아닌 판정(근접 · 미발동 · 판정불가)은 바꾸지 않는다. 날짜 형식이 틀리면 무시하고 발동을 그대로 낸다
                  (알림을 숨기는 쪽으로 틀리지 않는다) — detail에 「confirm_by 형식 오류」를 적는다.
  · confirm_basis_quarter  (선택 · confirm_by와 함께 · 2026-10-12 추가 결정) 결정 때 본 최신 분기 YYYY-MM(예 2026-06).
                  confirm_by가 지나도 판정에 쓰는 최신 분기가 이 분기보다 새롭지 않으면 「확인 대기」를 유지하고
                  detail에 「새 분기 없음」을 적는다 — 같은 숫자로 날짜만 지나 발동하지 않게. 새 분기가 들어온 뒤에야 평소 판정.
                  confirm_by 없이 홀로 있으면 쓰지 않는다. 실제 연-월(YYYY-MM 또는 YYYY-MM-DD)이 아니면 confirm_by 전이라도
                  곧바로 발동을 낸다(숨기지 않는다 · Codex 리뷰 #156 P1) — detail에 형식 오류를 적는다.
                  「확인 대기」는 발동으로 세지 않는다: kill_status 소비처(notify_signals KILL_NOTIFY ·
                  condition_cards A5/C1 · 대시보드 kill.fired)는 「발동」 글자 그대로만 센다. detail에도 「발동」 낱말을 쓰지 않는다
                  — 시트(gas 섀넌 검토)가 /발동/ 정규식으로 킬을 찾는다
  · 확인_예정 · 지금_판정 같은 한글 열은 제안본 메모라 여기서는 읽지 않는다

★ 분기열 만들기
  facts.csv의 기간형 값 중 80~100일짜리를 분기로 본다. 10-K에는 4분기 값이 따로 없으므로 연간(350~380일) 값이 있고
  앞 3분기가 다 있으면 Q4 = 연간 − 3분기 합으로 만든다(표준 관행 · 만든 값은 derived=True로 남긴다).

★ 쓰는 법
  python3 tools/kill_check.py --facts ops/facts/facts.csv --rules ops/ledgers/kill_rules.json --out ops/quant/kill_status.csv
  python3 tools/kill_check.py ... --today 2026-10-12   # 시험 · 재현용(기본은 오늘 KST)
  python3 tools/kill_check.py --self-test
"""
import argparse, csv, datetime as dt, json, os, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import derive_metrics as dm  # noqa: E402, I001  순부채/EBITDA — TTM(FY+YTD)·태그 이중합산 방지를 건전성과 같은 코드로 쓴다

Q_MIN, Q_MAX = 80, 100
# ★ 2026-10-09 이상값 가드 — 아래 두 조건을 **모두** 만족하는 분기값만 판정에서 뺀다.
#   ① 같은 종목·개념의 이웃 분기 중앙값(절댓값)의 OUTLIER_RATIO배 이상
#   ② 그 종목이 보고한 총자산(ASSETS) 최대값의 OUTLIER_ASSET_MULT배를 넘는다 — 한 분기 흐름값이 역대 최대 총자산보다 큰 것은 공시 오류로 본다
#   첫 사례: GLW CAPEX 2011-03-31 val=100,000,000,000(1,000억 달러) — 이웃은 수억 달러, 총자산 최대 약 330억 달러(3.03배).
#   ①만 쓰면 실제 값을 뺀다(2026-10-09 전수 측정: 13건 중 12건이 정상 — BKR 2020-Q1 영업권 손상 −160억 · CRSP 협업 매출 · OKLO CAPEX 100배 증가).
#   ②를 더하면 전 종목·7개 흐름 개념에서 걸리는 것은 GLW 한 건뿐이다(다음으로 큰 값은 총자산의 0.31배). 총자산이 없는 종목은 판단하지 않는다.
#   원본 facts.csv는 고치지 않는다(여기서 걸러 쓸 뿐). 결측 조사(tools/quarterly_gaps.py)는 「값이 있는가」를 세므로 guard=False로 이 가드를 끈다.
OUTLIER_RATIO = 50
OUTLIER_NEIGHBORS = 4        # 시간상 가장 가까운 이웃 분기 수
OUTLIER_MIN_NEIGHBORS = 2    # 이웃이 이보다 적으면 판단하지 않는다(지어내지 않는다)
OUTLIER_FLOOR_RATIO = 0.2    # 이웃 중앙값의 하한 = 그 종목·개념 분기값 전체 절댓값 중앙값 × 이 비율 — 이웃이 우연히 0 근처여도 정상 값을 빼지 않는다
OUTLIER_ASSET_MULT = 1.0     # ② 한 분기 값이 그 종목 최대 총자산의 이 배수를 넘으면 불가능한 규모
EXCLUDED = []                # 마지막 q_series 호출들이 걸러 낸 값 [(concept, end, val, median)] — evaluate가 사유로 옮겨 적는다
Y_MIN, Y_MAX = 350, 380
OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def num(v):
    try:
        s = str(v).strip(); return float(s) if s else None
    except ValueError:
        return None


def days(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


# ───────────────────────── 팩트 → 분기열
def load_facts(rows):
    """{ticker: {'inst': {(concept,end): v}, 'dur': {(concept,start,end): v}}} — 접수일 없는 행 제외 · 같은 자리는 최초 접수값."""
    best, tags = {}, {}
    for r in rows:
        if not (r.get('filed') or '').strip():
            continue
        v = num(r.get('val'))
        if v is None or not r.get('end'):
            continue
        key = (r['ticker'], r['concept'], r.get('start') or '', r['end'])
        prev = best.get(key)
        if prev is None or (r['filed'], r.get('accn', '')) < prev[0]:
            best[key] = ((r['filed'], r.get('accn', '')), v)
        if r.get('tag'):
            tags[(r['ticker'], r['concept'])] = r['tag']
    D = defaultdict(lambda: {'inst': {}, 'dur': {}, 'tag': {}})
    for (t, c, st, en), (_, v) in best.items():
        (D[t]['dur'] if st else D[t]['inst'])[((c, st, en) if st else (c, en))] = v
    for (t, c), tg in tags.items():
        D[t]['tag'][c] = tg
    return D


def drop_outliers(vals, concept, max_assets=None):
    """{end: val} → 이웃 분기 중앙값의 OUTLIER_RATIO배 이상이고 max_assets의 OUTLIER_ASSET_MULT배를 넘는 값을 뺀 새 dict.

    max_assets가 없으면(총자산 미수집) 아무것도 빼지 않는다. 뺀 값은 EXCLUDED에 남긴다."""
    keep = dict(vals)
    if not max_assets:
        return keep
    allm = sorted(abs(x) for x in vals.values())
    floor = OUTLIER_FLOOR_RATIO * (allm[len(allm) // 2] if len(allm) % 2 else (allm[len(allm) // 2 - 1] + allm[len(allm) // 2]) / 2) if allm else 0
    for en, v in vals.items():
        near = sorted((e for e in vals if e != en), key=lambda e: abs(days(e, en)))[:OUTLIER_NEIGHBORS]
        if len(near) < OUTLIER_MIN_NEIGHBORS:
            continue
        mags = sorted(abs(vals[e]) for e in near)
        mid = len(mags) // 2
        med = mags[mid] if len(mags) % 2 else (mags[mid - 1] + mags[mid]) / 2
        med = max(med, floor)
        if med > 0 and abs(v) >= OUTLIER_RATIO * med and abs(v) > OUTLIER_ASSET_MULT * max_assets:
            del keep[en]
            EXCLUDED.append((concept, en, v, med))
    return keep


def max_assets(d):
    """그 종목이 보고한 총자산(ASSETS) 절댓값의 최대. 없으면 None."""
    return max((abs(v) for (c, _en), v in d['inst'].items() if c == 'ASSETS'), default=None)


def q_series(d, concept, ytd=True, guard=True):
    """→ [(end, val, derived)] 최신순. 10-K의 Q4는 연간−3분기로 만든다.

    ★ 2026-10-09: 현금흐름표(OCF·CAPEX)는 10-Q에 3개월 단독 값이 없고 누계(YTD: 89·180·272일)만 있다. 연간−3분기로는 Q4가 안 만들어져
      1분기(=YTD 89일)만 남았다(GOOGL이 3월 분기만 보인 까닭). 그래서 3개월 값이 없는 분기는 「누계 − 같은 시작일의 직전 분기말 누계」로 채운다.
      원문에 있는 3개월 값·연간−3분기 값이 있으면 그것이 먼저다(이 규칙은 빈 분기만 채운다). 만든 값은 derived=True.
      ytd=False면 이 차감을 끈다(결측 조사 tools/quarterly_gaps.py가 「고치기 전」을 재는 데 쓴다).
      guard=False면 이상값 가드를 끈다(결측 조사는 값이 있는지를 세므로 걸러 내면 안 된다)."""
    ma = max_assets(d) if guard else None
    qs = drop_outliers({en: v for (c, st, en), v in d['dur'].items() if c == concept and Q_MIN <= days(st, en) <= Q_MAX}, concept, ma)
    ys = [(st, en, v) for (c, st, en), v in d['dur'].items() if c == concept and Y_MIN <= days(st, en) <= Y_MAX]
    out = {en: (v, False) for en, v in qs.items()}
    for st, en, v in ys:
        if en in out:
            continue
        prior = [q for q in qs if st < q < en]          # 연간 창 안의 분기말들
        if len(prior) == 3:
            out[en] = (v - sum(qs[q] for q in prior), True)
    cum = [(st, en, v) for (c, st, en), v in d['dur'].items() if ytd and c == concept and Q_MAX < days(st, en) <= Y_MAX]
    for st, en, v in cum:
        if en in out:
            continue
        prev = [(p_en, pv) for (c, p_st, p_en), pv in d['dur'].items()
                if c == concept and abs(days(p_st, st)) <= 5 and Q_MIN <= days(p_en, en) <= Q_MAX and p_en > p_st]
        if prev:
            out[en] = (v - min(prev, key=lambda x: abs(days(x[0], en) - 91))[1], True)
    keep = drop_outliers({en: v for en, (v, _) in out.items()}, concept, ma)     # 파생값(연간−3분기·누계 차감)에 번진 것도 거른다
    return sorted(((en, v, dv) for en, (v, dv) in out.items() if en in keep), reverse=True)


def inst_series(d, concept):
    return sorted(((en, v, False) for (c, en), v in d['inst'].items() if c == concept), reverse=True)


def ratio_series(a, b):
    """같은 분기말끼리 a/b. 분모 0·없음은 건너뛴다."""
    B = {en: v for en, v, _ in b}
    out = []
    for en, v, dv in a:
        if en in B and B[en]:
            out.append((en, v / B[en], dv))
    return out


def yoy_series(s):
    """같은 분기의 1년 전 대비 증감률. 1년 전(350~380일 전) 분기가 없으면 건너뛴다."""
    by = {en: v for en, v, _ in s}
    out = []
    for en, v, dv in s:
        prev = next((p for p in by if 350 <= days(p, en) <= 380), None)
        if prev and by[prev]:
            out.append((en, v / abs(by[prev]) - 1, dv))
    return out


def diff_series(a, b):
    B = {en: v for en, v, _ in b}
    return [(en, v - B[en], dv) for en, v, dv in a if en in B]


def yoy_change_series(s):
    """같은 분기의 1년 전 대비 변화율 (v − 전년) ÷ |전년|. 부호가 바뀌는 FCF에 쓴다.

    yoy_series는 v/|전년|−1이라 전년이 음수일 때 방향이 뒤집힌다(−100 → −50이 −150%로 나온다). FCF는 음수가 흔해서 따로 둔다."""
    by = {en: v for en, v, _ in s}
    out = []
    for en, v, dv in s:
        prev = next((p for p in by if 350 <= days(p, en) <= 380), None)
        if prev and by[prev]:
            out.append((en, (v - by[prev]) / abs(by[prev]), dv))
    return out


def qoq_diff_series(s):
    """직전 분기 대비 차이 (v − 직전). 직전 분기(80~100일 전)가 없으면 건너뛴다 — 중간 분기가 빠진 자리를 이어 붙이지 않는다."""
    by = {en: v for en, v, _ in s}
    out = []
    for en, v, dv in s:
        prev = next((p for p in by if Q_MIN <= days(p, en) <= Q_MAX), None)
        if prev is not None:
            out.append((en, v - by[prev], dv))
    return out


def gp_series(d):
    """분기 매출총이익 — 원문 GP가 있는 분기는 그 값, 없는 분기는 REV − COGS(파생 표시). 최신순.

    ★ 2026-10-10: 결측 조사(tag_move_suspects_20261009.csv)의 GP 의심 행 다수는 태그 이동이 아니라
      손익계산서에 매출총이익 줄을 두지 않는 회사(ABT · AMZN · ORCL · LHX 등)였다. 그 회사들은 매출원가(COGS)는
      공시하므로 매출 − 매출원가로 채운다. 원문 GP가 있는 분기를 덮지 않는다. 회사마다 매출원가 범위(물류비 포함 여부 등)가
      달라 종목 간 비교용이 아니라 같은 종목의 분기 추이용이다. 매출원가가 매출보다 크거나 음수인 분기는 만들지 않는다 —
      금융사(SOFI 등)의 「매출원가」 태그는 다른 개념이라 그대로 빼면 음의 이익률이 나온다(2026-10-10 실측 −30%)."""
    gp = {en: (v, dv) for en, v, dv in q_series(d, 'GP')}
    rev = {en: (v, dv) for en, v, dv in q_series(d, 'REV')}
    for en, c, _ in q_series(d, 'COGS'):
        if en not in gp and en in rev and rev[en][0] > 0 and 0 <= c <= rev[en][0]:
            gp[en] = (rev[en][0] - c, True)
    return sorted(((en, v, dv) for en, (v, dv) in gp.items()), reverse=True)


def dio_series(d):
    """재고일수 = 분기말 재고 ÷ 그 분기 매출원가 × 91. 재고·매출원가 미수집이면 빈 열."""
    cogs = {en: (v, dv) for en, v, dv in q_series(d, 'COGS')}
    # 파생 표시는 분모(매출원가)에서 온다 — 재고는 시점 값이라 항상 원문. ratio_series는 분자 표시만 따라가서 직접 센다.
    return [(en, v / cogs[en][0] * 91, cogs[en][1]) for en, v, _ in inst_series(d, 'INV') if en in cogs and cogs[en][0]]


def cash_runway_series(d):
    """현금 런웨이(개월) = 분기말 현금 ÷ (−분기 FCF) × 3. 분기 FCF ≥ 0(소진 없음)이면 빈칸 = 해당 없음.

    최신 분기부터 이어진 소진 분기만 돌려준다 — 최신 분기 FCF가 0 이상이면 빈 열이다.
    (건너뛰고 옛 소진 분기를 내놓으면 낡은 값으로 지금을 판정하게 된다.)"""
    cash = {en: v for en, v, _ in inst_series(d, 'CASH')}
    out = []
    for en, f, dv in diff_series(q_series(d, 'OCF'), q_series(d, 'CAPEX')):    # fcf_q와 같은 정의 · 최신순
        if f >= 0 or en not in cash:
            break
        out.append((en, cash[en] / -f * 3, dv))
    return out


METRICS = {
    # 이름: (설명, 계산) — 계산은 d(팩트) → [(end, val, derived)] 최신순
    'gross_margin_q': ('분기 매출총이익률 GP/REV (GP 미공시 분기는 REV−COGS · 파생 표시)', lambda d: ratio_series(gp_series(d), q_series(d, 'REV'))),
    'op_margin_q':    ('분기 영업이익률 OI/REV',   lambda d: ratio_series(q_series(d, 'OI'), q_series(d, 'REV'))),
    'net_margin_q':   ('분기 순이익률 NI/REV',     lambda d: ratio_series(q_series(d, 'NI'), q_series(d, 'REV'))),
    'rev_yoy_q':      ('분기 매출 전년동기 대비',   lambda d: yoy_series(q_series(d, 'REV'))),
    'ni_yoy_q':       ('분기 순이익 전년동기 대비', lambda d: yoy_series(q_series(d, 'NI'))),
    'oi_yoy_q':       ('분기 영업이익 전년동기 대비', lambda d: yoy_series(q_series(d, 'OI'))),
    'ocf_q':          ('분기 영업현금흐름',          lambda d: q_series(d, 'OCF')),
    'fcf_q':          ('분기 FCF = OCF − CAPEX (CAPEX 미수집이면 빈 열)', lambda d: diff_series(q_series(d, 'OCF'), q_series(d, 'CAPEX'))),
    'capex_to_rev_q': ('분기 CAPEX/매출 (CAPEX 미수집이면 빈 열)', lambda d: ratio_series(q_series(d, 'CAPEX'), q_series(d, 'REV'))),
    'goodwill_to_equity': ('영업권/자기자본(시점)', lambda d: ratio_series(inst_series(d, 'GW'), inst_series(d, 'EQ'))),
    'debt_to_equity':     ('총부채/자기자본(시점)', lambda d: ratio_series(inst_series(d, 'LIAB'), inst_series(d, 'EQ'))),
    'cash_q':             ('현금및현금성자산(시점 · CASH 미수집이면 빈 열)', lambda d: inst_series(d, 'CASH')),
    'op_margin_q_chg':    ('분기 영업이익률의 직전 분기 대비 변화(%p)', lambda d: qoq_diff_series(ratio_series(q_series(d, 'OI'), q_series(d, 'REV')))),
    'fcf_yoy_q':          ('분기 FCF 전년동기 대비 (CAPEX 미수집이면 빈 열)', lambda d: yoy_change_series(diff_series(q_series(d, 'OCF'), q_series(d, 'CAPEX')))),
    'dio_q':              ('재고일수 INV÷분기 COGS×91 (재고·매출원가 미수집이면 빈 열)', dio_series),
    'cash_runway_q':      ('현금 런웨이(개월) CASH÷(−분기 FCF)×3 (FCF≥0이면 빈칸 = 해당 없음)', cash_runway_series),
    'net_debt_to_ebitda': ('순부채/EBITDA TTM (차입금−현금−단기투자 ÷ 영업이익+감가상각 · 재료·TTM이 안 되면 빈 열)', dm.net_debt_to_ebitda_series),
}
OPS = {'<': lambda a, b: a < b, '<=': lambda a, b: a <= b, '>': lambda a, b: a > b, '>=': lambda a, b: a >= b}


def fmt(v, metric):
    if metric == 'net_debt_to_ebitda':
        return f'{v:.2f}배'
    if metric == 'op_margin_q_chg':
        return f'{v*100:+.2f}%p'
    if metric == 'dio_q':
        return f'{v:.0f}일'
    if metric == 'cash_runway_q':
        return f'{v:.1f}개월'
    if metric.endswith('_q') and metric not in ('ocf_q', 'fcf_q', 'cash_q') or metric in ('goodwill_to_equity', 'debt_to_equity'):
        return f'{v*100:.1f}%' if ('margin' in metric or 'yoy' in metric or 'to_rev' in metric) else f'{v:.2f}'
    return f'{v:,.0f}'


KST = dt.timezone(dt.timedelta(hours=9))
DIRECTIONS = {'rising': ('전분기 대비 증가', lambda cur, prev: cur > prev)}
PENDING, SHORT = '확인 대기', '데이터 부족'


def today_kst():
    return dt.datetime.now(KST).date()


def evaluate(rule, d, today=None):
    """→ (status, detail). today는 confirm_by 비교용(기본 오늘 KST)."""
    if rule.get('kind') != 'quant':
        return ('정성' if rule.get('kind') == 'qual' else '미구조화'), ''
    m = rule['metric']
    if m not in METRICS:
        return '판정불가', f'모르는 지표 {m}'
    del EXCLUDED[:]
    s = METRICS[m][1](d)
    cut = ''.join(f' · 이상값 제외: {c} {en[:7]} {v:,.0f}(이웃 중앙값 {med:,.0f}의 {OUTLIER_RATIO}배 이상)'
                  for c, en, v, med in dict.fromkeys(EXCLUDED))
    st, detail = _judge(rule, s, m)
    if st == '발동' and rule.get('confirm_by'):
        st, detail = _confirm_gate(rule['confirm_by'], detail, today or today_kst(),
                                   rule.get('confirm_basis_quarter'), s[0][0])
    return st, detail + cut


def _basis_month(v):
    """confirm_basis_quarter → 'YYYY-MM'. 실제 달력의 연-월(YYYY-MM · YYYY-MM-DD)이 아니면 None."""
    v = str(v).strip()
    try:
        return dt.date.fromisoformat(v if len(v) == 10 else v + '-01').isoformat()[:7] if len(v) in (7, 10) else None
    except ValueError:
        return None


def _confirm_gate(confirm_by, detail, today, basis=None, latest_end=''):
    """발동 → 오늘(KST) < confirm_by 이면 확인 대기. 지나도 최신 분기가 basis(YYYY-MM)보다 새롭지 않으면 확인 대기(새 분기 없음).
    형식이 틀리면 발동 그대로(숨기지 않는다)."""
    try:
        cb = dt.date.fromisoformat(str(confirm_by).strip())
    except ValueError:
        return '발동', f'{detail} · confirm_by 형식 오류({confirm_by!r}) — 무시'
    bq = _basis_month(basis) if basis else ''
    if bq is None:      # 형식 오류는 confirm_by 전이라도 곧바로 발동 — 숨기지 않는다(Codex 리뷰 #156 P1)
        return '발동', f'{detail} · confirm_basis_quarter 형식 오류({basis!r}) — 무시'
    until = f'confirm_by {cb.isoformat()}(KST)'
    if today < cb:
        tail = f' · 그 뒤에도 {bq}보다 새 분기가 들어와야 평소 판정' if bq else ' — 당일부터 평소 판정'
        return PENDING, f'{detail} 문턱 충족 · {until} 전까지 확인 대기{tail}'
    if bq and latest_end[:7] <= bq:
        return PENDING, f'{detail} 문턱 충족 · 확인 대기(새 분기 없음 — 최신 {latest_end[:7]} ≤ 결정 기준 {bq}) · {until} 지남'
    return '발동', detail


def _judge(rule, s, m):
    n = int(rule.get('consecutive', 1))
    if len(s) < n:
        return '판정불가', f'재료 없음 ({METRICS[m][0]} · 분기 {len(s)}개 < {n})'
    op, thr = OPS[rule['op']], float(rule['threshold'])
    recent = s[:n]
    # 「n분기 연속」은 이웃한 분기여야 한다. 중간 분기가 빠진 열(예: 3월 분기만 수집된 종목)을 이어 붙이면 연속이 아닌 것을 연속으로 센다.
    if n > 1 and any(not Q_MIN <= days(recent[i + 1][0], recent[i][0]) <= Q_MAX for i in range(n - 1)):
        return '판정불가', f"재료 없음 (최근 {n}개 분기가 이웃하지 않음: " + ' · '.join(en[:7] for en, _, _ in recent) + ')'
    hit = all(op(v, thr) for _, v, _ in recent)
    latest_en, latest_v, latest_dv = s[0]
    obs = ' · '.join(f"{en[:7]} {fmt(v, m)}{'*' if dv else ''}" for en, v, dv in recent)
    if rule.get('direction'):
        dr = DIRECTIONS.get(rule['direction'])
        if dr is None:
            return '판정불가', f"모르는 방향 {rule['direction']!r} (rising만)"
        # 방향은 최근 n개 분기 각각을 바로 앞 이웃 분기와 비교한다 → 이웃 분기 n+1개가 있어야 한다
        if len(s) < n + 1 or not Q_MIN <= days(s[n][0], s[n - 1][0]) <= Q_MAX:
            got = '문턱 충족' if hit else '문턱 미충족'
            return SHORT, f"{obs} {rule['op']} {fmt(thr, m)} {got} · 방향({dr[0]})을 볼 직전 분기 없음"
        pairs = [(s[i][1], s[i + 1][1]) for i in range(n)]
        moved = all(dr[1](cur, prev) for cur, prev in pairs)
        trend = ' → '.join(fmt(v, m) for _, v, _ in reversed(s[:n + 1]))     # 옛 분기 → 최신
        if hit and not moved:
            return '근접', f"{obs} {rule['op']} {fmt(thr, m)} 문턱 충족 · 방향 미충족({dr[0]} 아님: {trend})"
        if hit:
            return '발동', f"{obs} {rule['op']} {fmt(thr, m)} · {dr[0]}({trend})"
    if hit:
        return '발동', f"{obs} {rule['op']} {fmt(thr, m)}"
    near = rule.get('near')
    if near is None:
        near = abs(thr) * 0.1 if thr else 0.02
    if abs(latest_v - thr) <= near and not op(latest_v, thr):
        return '근접', f"{obs} (임계 {fmt(thr, m)} ± {fmt(near, m)})"
    return '미발동', f"{obs} vs {rule['op']} {fmt(thr, m)}"


def run(rules, D, today=None):
    out = []
    for r in rules:
        d = D.get(r['ticker'], {'inst': {}, 'dur': {}})
        st, detail = evaluate(r, d, today)
        out.append({'ticker': r['ticker'], 'id': r['id'], 'kind': r.get('kind', 'unstructured'),
                    'status': st, 'metric': r.get('metric', ''), 'detail': detail,
                    'source_text': (r.get('source_text') or '')[:120]})
    return out


def summarize(rows):
    """종목별 한 줄: 「K1 근접 · K2 미발동 · K3 정성」 + 전체 판정."""
    by = defaultdict(list)
    for r in rows:
        by[r['ticker']].append(r)
    out = {}
    for t, rs in by.items():
        parts = [f"{r['id']} {r['status']}" for r in rs]
        sts = [r['status'] for r in rs]
        head = next((h for h in ('발동', PENDING, '근접', '미발동', '판정불가', SHORT, '정성') if h in sts), '미구조화')
        out[t] = {'head': head, 'line': ' · '.join(parts), 'n_quant': sum(1 for s in sts if s in ('발동', PENDING, '근접', '미발동')),
                  'n_total': len(rs), 'fired': [r['id'] for r in rs if r['status'] == '발동']}
    return out


COLS = ['ticker', 'id', 'kind', 'status', 'metric', 'detail', 'source_text']


def self_test():
    print('■ 자체검사')
    def row(t, c, st, en, v):
        return dict(ticker=t, concept=c, start=st, end=en, val=str(v), filed='2026-01-01', accn='a')
    F = []
    # 4분기 매출·매출총이익 (Q4는 연간에서 파생)
    qs = [('2025-01-01', '2025-03-31'), ('2025-04-01', '2025-06-30'), ('2025-07-01', '2025-09-30')]
    for i, (st, en) in enumerate(qs):
        F += [row('A', 'REV', st, en, 100), row('A', 'GP', st, en, 48 - i)]     # 48, 47, 46
    F += [row('A', 'REV', '2025-01-01', '2025-12-31', 400), row('A', 'GP', '2025-01-01', '2025-12-31', 185)]  # Q4 GP = 185-141 = 44
    D = load_facts(F)
    s = q_series(D['A'], 'GP')
    chk('연간−3분기로 Q4를 만든다 (파생 표시)', (s[0][0], s[0][1], s[0][2]), ('2025-12-31', 44.0, True))
    chk('분기열은 최신순 4개', [x[1] for x in s], [44.0, 46.0, 47.0, 48.0])
    gm = METRICS['gross_margin_q'][1](D['A'])
    chk('매출총이익률 최신 44%', round(gm[0][1], 2), 0.44)
    r1 = {'ticker': 'A', 'id': 'K1', 'kind': 'quant', 'metric': 'gross_margin_q', 'op': '<', 'threshold': 0.47, 'consecutive': 1}
    chk('47% 밑이면 발동', evaluate(r1, D['A'])[0], '발동')
    r2 = dict(r1, consecutive=3)
    chk('3분기 연속은 아직 아니면 미발동/근접 중 하나', evaluate(r2, D['A'])[0] in ('미발동', '근접'), True)
    r3 = dict(r1, threshold=0.43, near=0.02)
    chk('임계 근접대(43%±2%)에 있으면 근접', evaluate(r3, D['A'])[0], '근접')
    r4 = dict(r1, threshold=0.30)
    chk('멀면 미발동', evaluate(r4, D['A'])[0], '미발동')
    r5 = {'ticker': 'A', 'id': 'K2', 'kind': 'quant', 'metric': 'capex_to_rev_q', 'op': '>', 'threshold': 0.2, 'consecutive': 4}
    chk('재료(CAPEX)가 없으면 판정불가 — 0으로 안 채운다', evaluate(r5, D['A'])[0], '판정불가')
    # 순부채/EBITDA — 2026년 분기 4개로 TTM(4Q)이 서는 시험 자료
    def inst(c, en, v):
        return {'ticker': 'N', 'concept': c, 'start': '', 'end': en, 'val': str(v), 'filed': '2026-01-01', 'accn': 'a',
                'tag': {'LTD': 'LongTermDebtNoncurrent'}.get(c, 'T')}
    F2 = [inst('ASSETS', '2026-12-31', 1), inst('LTD', '2026-12-31', 900), inst('CASH', '2026-12-31', 300), inst('DEBT_CUR', '2026-12-31', 100)]
    for st, en in (('2026-01-01', '2026-03-31'), ('2026-04-01', '2026-06-30'), ('2026-07-01', '2026-09-30'), ('2026-10-01', '2026-12-31')):
        F2 += [row('N', 'OI', st, en, 100), dict(row('N', 'DA', st, en, 50), tag='DepreciationDepletionAndAmortization')]
    D2 = load_facts(F2)
    nde = METRICS['net_debt_to_ebitda'][1](D2['N'])
    chk('순부채/EBITDA = (900+100−300) ÷ (400+200) = 1.1667', [(en, round(v, 4)) for en, v, _ in nde], [('2026-12-31', 1.1667)])
    rn = {'ticker': 'N', 'id': 'K3', 'kind': 'quant', 'metric': 'net_debt_to_ebitda', 'op': '>', 'threshold': 1.0, 'consecutive': 1}
    chk('순부채/EBITDA가 1배를 넘으면 발동', evaluate(rn, D2['N'])[0], '발동')
    chk('재료(감가상각)가 없으면 판정불가 — 0으로 안 채운다', evaluate(rn, D['A'])[0], '판정불가')
    chk('정성 규칙은 판정하지 않는다', evaluate({'ticker': 'A', 'id': 'K3', 'kind': 'qual'}, D['A'])[0], '정성')
    chk('규칙으로 안 옮긴 문장은 미구조화', evaluate({'ticker': 'A', 'id': 'K4'}, D['A'])[0], '미구조화')
    S = summarize(run([r1, r5, {'ticker': 'A', 'id': 'K3', 'kind': 'qual'}], D))
    chk('종목 요약은 발동이 하나라도 있으면 발동', (S['A']['head'], S['A']['fired']), ('발동', ['K1']))
    chk('종목 요약 한 줄', S['A']['line'], 'K1 발동 · K2 판정불가 · K3 정성')
    # ── confirm_by(확인 대기) — 2026-10-12 B-3 2차 대표 결정. 날짜는 시험 입력이다
    cb = dict(r1, confirm_by='2026-10-23')
    before, on_day = dt.date(2026, 10, 12), dt.date(2026, 10, 23)
    st, de = evaluate(cb, D['A'], before)
    chk('confirm_by 전이면 문턱을 넘어도 확인 대기', st, '확인 대기')
    chk('확인 대기 detail에 근거값 · confirm_by가 있고 「발동」 낱말은 없다',
        ('44.0%' in de, 'confirm_by 2026-10-23' in de, '발동' in de), (True, True, False))
    chk('confirm_by 당일부터는 평소처럼 발동', evaluate(cb, D['A'], on_day)[0], '발동')
    chk('confirm_by 형식이 틀리면 숨기지 않고 발동', evaluate(dict(cb, confirm_by='10/23'), D['A'], before)[0], '발동')
    chk('발동이 아닌 판정은 confirm_by가 바꾸지 않는다', evaluate(dict(r3, confirm_by='2026-10-23'), D['A'], before)[0], '근접')
    Sc = summarize(run([cb], D, before))
    chk('확인 대기는 종목 요약에서도 발동으로 세지 않는다', (Sc['A']['head'], Sc['A']['fired']), ('확인 대기', []))
    # ── direction=rising — A의 이익률은 48 → 47 → 46 → 44로 내려오는 중
    rd = dict(r1, direction='rising')
    chk('문턱은 넘었는데 내려오는 중이면 근접', evaluate(rd, D['A'])[0], '근접')
    F3 = []
    for (st_, en_), g in zip(qs, (40, 42, 45)):
        F3 += [row('B', 'REV', st_, en_, 100), row('B', 'GP', st_, en_, g)]
    D3 = load_facts(F3 + [row('C', 'REV', *qs[0], 100), row('C', 'GP', *qs[0], 50)])
    ru = {'ticker': 'B', 'id': 'K1', 'kind': 'quant', 'metric': 'gross_margin_q', 'op': '>', 'threshold': 0.44,
          'consecutive': 1, 'direction': 'rising'}
    chk('문턱과 방향(42 → 45 증가)을 둘 다 만족하면 발동', evaluate(ru, D3['B'])[0], '발동')
    chk('2분기 연속 rising은 이웃 분기 3개(40 → 42 → 45)가 각각 증가해야 발동',
        evaluate(dict(ru, consecutive=2, threshold=0.41), D3['B'])[0], '발동')
    chk('한 분기뿐이면 데이터 부족', evaluate(dict(ru, ticker='C'), D3['C'])[0], '데이터 부족')
    chk('모르는 방향은 판정불가', evaluate(dict(ru, direction='up'), D3['B'])[0], '판정불가')
    chk('방향 발동도 confirm_by 전이면 확인 대기', evaluate(dict(ru, confirm_by='2026-10-23'), D3['B'], before)[0], '확인 대기')
    # ── confirm_basis_quarter — A의 최신 분기는 2025-12(파생 Q4)
    after = dt.date(2026, 10, 24)
    st, de = evaluate(dict(cb, confirm_basis_quarter='2025-12'), D['A'], after)
    chk('날짜 지남 + 새 분기 없음(최신 2025-12 ≤ 기준 2025-12) → 확인 대기', st, '확인 대기')
    chk('그 detail은 「새 분기 없음」이고 「발동」 낱말이 없다', ('새 분기 없음' in de, '발동' in de), (True, False))
    chk('날짜 지남 + 새 분기(2025-12 > 기준 2025-09) → 발동',
        evaluate(dict(cb, confirm_basis_quarter='2025-09'), D['A'], after)[0], '발동')
    for bad in ('Q2', '2025-99', '2025-13-01'):
        for day in (before, after):
            chk(f'confirm_basis_quarter {bad!r}는 confirm_by 전후 모두 숨기지 않고 발동({day})',
                evaluate(dict(cb, confirm_basis_quarter=bad), D['A'], day)[0], '발동')
    chk('confirm_by 없이 confirm_basis_quarter만 있으면 쓰지 않는다',
        evaluate(dict(r1, confirm_basis_quarter='2025-12'), D['A'], after)[0], '발동')
    print(f'  OK {OK} · NG {NG}')
    return NG == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--facts', default='ops/facts/facts.csv')
    ap.add_argument('--rules', default='ops/ledgers/kill_rules.json')
    ap.add_argument('--out', default='ops/quant/kill_status.csv')
    ap.add_argument('--today', type=dt.date.fromisoformat, default=None, help='confirm_by 비교일(기본 오늘 KST) — 재현용')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    rules = json.load(open(a.rules, encoding='utf-8'))['rules']
    D = load_facts(list(csv.DictReader(open(a.facts, encoding='utf-8-sig'))))
    rows = run(rules, D, a.today)
    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator='\n'); w.writeheader(); w.writerows(rows)
    from collections import Counter
    c = Counter(r['status'] for r in rows)
    print(f"■ 킬기준 판정 — 규칙 {len(rows)}건 / 종목 {len({r['ticker'] for r in rows})} · " + ' · '.join(f'{k} {v}' for k, v in c.most_common()))
    for r in rows:
        if r['status'] in ('발동', PENDING, '근접'):
            print(f"   {r['status']} {r['ticker']} {r['id']} — {r['detail']}")
    print(f"   저장: {a.out}")


if __name__ == '__main__':
    main()
