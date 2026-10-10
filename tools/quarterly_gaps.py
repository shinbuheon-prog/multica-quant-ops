"""분기 결측 조사 — 종목 × 개념별로 최근 8분기 중 비어 있는 분기 수를 센다 (2026-10-09 신설 · 읽기 전용).

★ 왜
  PR #121 대조 중 GOOGL은 facts.csv에 3월 분기 값만, SPCX는 분기 OCF·CAPEX가 0행이었다. 10-Q의 현금흐름표는 YTD(누계)만 싣는다 —
  OCF·CAPEX는 3개월 단독 값이 원문에 없다. kill_check.q_series는 80~100일 값과 「연간 − 앞 3분기」만 쓰므로 이 개념들은 1분기(=YTD 89일)만 남는다.
  이 도구는 (a) YTD 차감 전 q_series가 채우는 분기 (b) YTD 차감까지 하면 채워지는 분기 (c) 그래도 빈 분기와 그 추정 원인을 센다.

★ 읽는 법 (CSV 열)
  · pattern  — 오래된 분기 → 최신 분기 8글자. D=3개월 단독 값 · 4=연간−앞3분기(차감 전에도 만든다) · Y=YTD 차감으로만 채워짐 · I=시점 값 있음 · -=빔
  · gaps_before_fix — YTD 차감 전 q_series가 못 채우는 분기 수(8 − D − 4 − I). gaps_after_ytd — YTD 차감까지 해도 빈 분기 수.
  · cause    — 빈 분기 원인 분류 (「분기:원인」이 아니라 원인별 분기 수)
  · 원인은 facts.csv만으로 **추정**한 것이다(SEC에 못 닿는 세션). 확정하려면 회사 문서로 대조해야 한다.

★ 분기 칸 잡는 법
  종목별 최신 시점(ASSETS 시점 중 최신)에서 3개월씩 거슬러 8칸을 잡고, 각 칸을 ±7일 안의 실제 기간말(52/53주 회계)에 맞춘다.
  재무상태표 시점이 있는 칸만 세면 반기만 보고하는 곳(SPCX)처럼 칸 자체가 빠진 것을 못 본다.

★ 쓰는 법
  python3 tools/quarterly_gaps.py --out ops/analysis/quality/quarterly_gaps_<날짜>.csv
"""
import argparse
import calendar
import csv
import datetime as dt
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kill_check as kc

FLOW = ['REV', 'OI', 'NI', 'OCF', 'CAPEX', 'GP']
INST = ['CASH']
CONCEPTS = FLOW + INST
N = 8
SNAP = 7                  # 기간말이 칸과 이 일수 안이면 같은 칸으로 본다(원인 분류용)
COLS = ['ticker', 'concept', 'latest_end', 'quarters', 'direct', 'q4_derived', 'inst', 'ytd_only',
        'gaps_before_fix', 'gaps_after_ytd', 'pattern', 'cause']


def add_months(ymd, k):
    """k개월 전 같은 일자(그 달에 없으면 말일)."""
    y, m, d = (int(x) for x in ymd.split('-'))
    i = y * 12 + (m - 1) - k
    y, m = divmod(i, 12)
    return dt.date(y, m + 1, min(d, calendar.monthrange(y, m + 1)[1]))


def slot_ends(d):
    """최신 시점에서 거슬러 8칸 → [(칸 기간말, 실제 기간말 또는 None)] 최신순. 시점이 없으면 [].

    직전 칸에서 80~100일 앞의 실제 기간말(91일에 가장 가까운 것)을 따라간다 — 52/53주 회계(LHX·AVGO 등)는 월말 기준으로 잡으면 어긋난다.
    그런 기간말이 없으면 3개월 전 같은 일자를 칸으로 잡고 실제 값은 없음(None)으로 둔다."""
    anchors = sorted({en for (c, en) in d['inst'] if c == 'ASSETS'})
    if not anchors:
        return []
    known = sorted({en for (_c, en) in d['inst']} | {en for (_c, _s, en) in d['dur']})
    cur = anchors[-1]
    out = [(cur, cur)]
    for _ in range(N - 1):
        cand = [e for e in known if kc.Q_MIN <= kc.days(e, cur) <= kc.Q_MAX]
        if cand:
            cur = min(cand, key=lambda e: abs(kc.days(e, cur) - 91))
            out.append((cur, cur))
        else:
            cur = add_months(cur, 3).isoformat()
            out.append((cur, None))
    return out


def classify(d, con, slot, st, forms, ends_all):
    """빈 칸 하나의 원인(추정). st는 이 칸이 YTD 차감으로 메워지는지('Y')."""
    if st == 'Y':
        return 'YTD만 공시'
    if not (forms & {'10-Q', '10-K', '10-KT'}):
        return '외국 발행사(20-F/6-K)'
    rows = [en for (c, en) in d['inst'] if c == con] + [en for (c, _s, en) in d['dur'] if c == con]
    if not rows:
        return '개념 행 0(태그 후보 밖이거나 회사가 미보고)'
    first, last = min(rows), max(rows)
    if slot < first:
        return '개념 시작 이전(상장·수집 범위·태그 교체)'
    if slot > last:
        return '개념 최신값 없음(태그 후보 밖으로 이동 의심)'
    if any(c == con and abs(kc.days(en, slot)) <= SNAP and kc.days(st2, en) > kc.Q_MAX
           for (c, st2, en) in d['dur']):
        return 'YTD만 공시(직전 누계가 없어 차감 불가)'
    near = [e for e in ends_all if abs(kc.days(slot, e)) <= SNAP]
    if not near:
        return '재무제표 자체가 없는 칸(반기 보고·상장 전·미제출)'
    if not any(abs(kc.days(en, slot)) <= SNAP for (_c, _s, en) in d['dur']):
        return '대차대조표 시점만 있음(기간 값 없음)'
    return '중간 결측(원인 미상)'


def analyse(rows, tickers):
    D = kc.load_facts(rows)
    forms_by = defaultdict(set)
    for r in rows:
        forms_by[r['ticker']].add(r['form'])
    out = []
    for t in sorted(tickers):
        d = D.get(t)
        if d is None:
            out.append({'ticker': t, 'concept': '(전체)', 'latest_end': '', 'quarters': 0, 'direct': 0, 'q4_derived': 0,
                        'inst': 0, 'ytd_only': 0, 'gaps_before_fix': N, 'gaps_after_ytd': N, 'pattern': '-' * N,
                        'cause': f'수집 0행:{N}'})
            continue
        slots = slot_ends(d)
        ends_all = sorted({en for (_c, en) in d['inst']} | {en for (_c, _s, en) in d['dur']})
        forms = forms_by[t]
        latest = max((en for (c, en) in d['inst'] if c == 'ASSETS'), default='')
        for con in CONCEPTS:
            if con in FLOW:
                before = {en: dv for en, _v, dv in kc.q_series(d, con, ytd=False, guard=False)}      # 고치기 전 규칙(3개월 값 · 연간−3분기)
                after = {en for en, _v, _dv in kc.q_series(d, con, guard=False)}                     # + YTD 차감
            else:
                before = after = {en: False for en, _v, _dv in kc.inst_series(d, con)}
                after = set(after)
            cells, causes = [], Counter()
            for slot, hit in slots[::-1]:                       # 오래된 → 최신
                if hit is not None and hit in before:
                    st = 'I' if con in INST else ('4' if before[hit] else 'D')
                elif hit is not None and hit in after:
                    st = 'Y'
                else:
                    st = '-'
                cells.append(st)
                if st in ('-', 'Y'):
                    causes[classify(d, con, slot, st, forms, ends_all)] += 1
            pat = ''.join(cells)
            if len(slots) < N:                                   # 재무상태표 시점이 없는 종목
                pat = '-' * (N - len(pat)) + pat
                causes['재무상태표 시점 없음'] += N - len(slots)
            c = Counter(pat)
            out.append({'ticker': t, 'concept': con, 'latest_end': latest, 'quarters': len(slots), 'direct': c['D'],
                        'q4_derived': c['4'], 'inst': c['I'], 'ytd_only': c['Y'],
                        'gaps_before_fix': c['-'] + c['Y'], 'gaps_after_ytd': c['-'], 'pattern': pat,
                        'cause': ';'.join(f'{k}:{v}' for k, v in causes.most_common())})
    return out


def write(out_rows, path):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator='\n')
        w.writeheader()
        w.writerows(out_rows)


def summary(out_rows):
    by = defaultdict(lambda: [0, 0, 0])
    cause = defaultdict(Counter)
    for r in out_rows:
        b = by[r['concept']]
        b[0] += r['gaps_before_fix']; b[1] += r['gaps_after_ytd']; b[2] += 1
        for part in filter(None, r['cause'].split(';')):
            k, n = part.rsplit(':', 1)
            cause[r['concept']][k] += int(n)
    lines = ['개념 | 종목수 | 빈 분기(차감 전) | 빈 분기(YTD 차감 후)']
    for con in CONCEPTS + ['(전체)']:
        if con in by:
            lines.append(f'{con} | {by[con][2]} | {by[con][0]} | {by[con][1]}')
    return lines, cause


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--facts', default='ops/facts/facts.csv')
    ap.add_argument('--universe', default='ops/fundamentals/universe.csv')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    with open(a.facts, encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    with open(a.universe, encoding='utf-8-sig') as f:
        tickers = {r['ticker'] for r in csv.DictReader(f)} | {r['ticker'] for r in rows}
    out = analyse(rows, tickers)
    write(out, a.out)
    lines, cause = summary(out)
    print('\n'.join(lines))
    for con in CONCEPTS:
        print(f'  {con} 원인: ' + ' · '.join(f'{k} {v}' for k, v in cause[con].most_common()))
    print(f'저장: {a.out} ({len(out)}행)')


if __name__ == '__main__':
    main()
