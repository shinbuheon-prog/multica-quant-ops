# -*- coding: utf-8 -*-
"""재무건전성 v2 — 비율(derived.csv)에 루브릭(health_rubric.json)을 적용해 점수·등급·근거를 만든다 (2026-09-26 신설).

★ 왜 v2인가 — v1을 복원하지 않는다
  건전성 v1(사람이 매긴 health_points, 62종목)의 산식은 09-18 사고로 유실됐고, 살아남은 값은
  지금 수집된 비율로 재현되지 않는다(ETN 27점·ORCL 28점·LLY 45점은 유동비율·D/E·이자보상으로
  설명이 안 된다). 없는 산식을 「맞을 때까지」 맞추면 그게 지어내기다. 그래서 산식이 **전부 드러난**
  v2를 따로 만들고, 시트에 v1 옆에 놓는다. 어느 판을 투자점수에 쓸지는 사람이 rubric의 source로 정한다.

★ 하는 것
  · 정책은 health_rubric.json 한 곳(항목·경계·배점·등급·부적용 목록). 여기엔 숫자를 박지 않는다.
  · 항목별 점수 = 경계 사이 직선 보간(low→0, high→만점; invert면 반대). 비율이 비면 그 항목은 None.
  · 잰 항목이 min_items 미만이면 점수 없음(「산출불가 n/5」). 부적용 업종은 「모델 비적용」.
  · 근거 문자열: 「유동성 20(유동비율 4.96) · 레버리지 20(D/E 0.14) · …」 — 화면에서 되짚을 수 있게.
  · v1이 있는 종목은 v1과의 차이를 같이 낸다(--compare). 자동으로 v1을 바꾸지 않는다.

★ 쓰는 법
  python3 tools/health_score.py --derived ops/metrics/derived.csv --rubric ops/ledgers/health_rubric.json \\
                                --judgment ops/ledgers/judgment_scores.csv --out ops/quant/health_generated.csv
  python3 tools/health_score.py --self-test
"""
import argparse, csv, json, os, sys

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def num(v):
    try:
        s = str(v).strip()
        return float(s) if s else None
    except ValueError:
        return None


def item_points(val, spec):
    """경계 사이 직선. 밖은 0 또는 만점. None이면 None."""
    if val is None:
        return None
    lo, hi, pts = spec['low'], spec['high'], spec['points']
    if spec.get('invert'):
        if val < 0:
            # 기본: 자본잠식 등 — 최악. 단 net_cash_full 항목(순부채/EBITDA)의 음수는 순현금이라 만점이다(v2.1).
            return float(pts) if spec.get('net_cash_full') else 0.0
        if val <= lo:
            return float(pts)
        if val >= hi:
            return 0.0
        return round(pts * (hi - val) / (hi - lo), 1)
    if val <= lo:
        return 0.0
    if val >= hi:
        return float(pts)
    return round(pts * (val - lo) / (hi - lo), 1)


def grade_of(points, grades):
    for g, floor in grades:
        if points >= floor:
            return g
    return grades[-1][0]


def leverage_points(d, spec):
    """net_cash_full 항목(순부채/EBITDA) → (점수|None, 값|None, 꼬리표). 비가 비는 두 경우를 여기서 갈라 처리한다.
      · 순부채 ≤ 0(순현금)이면 EBITDA와 상관없이 만점 — 레버리지가 없다.
      · 순부채 > 0인데 EBITDA ≤ 0이면 0점 — 갚을 이익이 없다(비는 음수 나누기라 derived가 비운다).
      그 밖에는 비를 그대로 item_points에 넣는다(비가 음수면 순현금 → 만점)."""
    nd, eb, ratio = num(d.get('net_debt')), num(d.get('ebitda_ttm')), num(d.get(spec['metric']))
    if nd is not None and nd <= 0:
        return float(spec['points']), ratio, '순현금'
    if nd is not None and eb is not None and eb <= 0:
        return 0.0, ratio, 'EBITDA≤0'
    return item_points(ratio, spec), ratio, ''


def score_row(d, rubric):
    """derived 행 하나 → (points100|None, grade|'', n_scored, n_total, 근거, 사유)"""
    items = rubric['items']
    got, note, tag = {}, [], {}
    for name, spec in items.items():
        if spec.get('net_cash_full'):
            p, v, tag[name] = leverage_points(d, spec)
        else:
            v = num(d.get(spec['metric']))
            p = item_points(v, spec)
        got[name] = (p, v)
    scored = {k: v for k, v in got.items() if v[0] is not None}
    n, total = len(scored), len(items)
    def _basis(k, v):
        if v[0] is None:
            return f"{k} —"
        val = f"{v[1]:.2f}" if v[1] is not None else tag.get(k, '')
        return f"{k} {v[0]:g}({items[k]['metric']} {val}{' · ' + tag[k] if tag.get(k) and v[1] is not None else ''})"
    basis = ' · '.join(_basis(k, v) for k, v in got.items())
    if n < rubric['min_items']:
        return None, '', n, total, basis, f'산출불가 {n}/{total} (잰 항목이 {rubric["min_items"]}개 미만)'
    pts = round(sum(v[0] for v in scored.values()) / sum(items[k]['points'] for k in scored) * 100, 1)
    return pts, grade_of(pts, rubric['grades']), n, total, basis, ('' if n == total else f'{n}/{total} 항목으로 환산')


# 항목(metric)이 읽는 TTM 재료 — derived.csv ttm_basis 열의 키와 같다
METRIC_TTM_INPUTS = {'interest_coverage': ('OI', 'INT'), 'altman_z': ('OI', 'REV'), 'ocf_margin': ('OCF', 'REV'),
                     'net_debt_to_ebitda': ('OI', 'DA')}


def fallback_items(d, rubric):
    """점수에 쓰인 항목 중 TTM이 아니라 연간 폴백(낡은 값)으로 만든 것의 이름. ttm_basis 열이 없으면 빈 목록."""
    basis = dict(p.split('=', 1) for p in (d.get('ttm_basis') or '').split() if '=' in p)
    out = []
    for name, spec in rubric['items'].items():
        ins = METRIC_TTM_INPUTS.get(spec['metric'], ())
        if num(d.get(spec['metric'])) is not None and any(basis.get(c, '').startswith('FY폴백') for c in ins):
            out.append(name)
    return out


def run(derived_rows, rubric, judgment_rows=None):
    J = {r['ticker']: r for r in (judgment_rows or [])}
    na = {k: v for k, v in rubric.get('not_applicable', {}).items() if not k.startswith('_')}
    out = []
    for d in derived_rows:
        t = d['ticker']
        if t in na:
            out.append(dict(ticker=t, asof=d.get('asof', ''), health_v2='', grade_v2='', n_items='0/%d' % len(rubric['items']),
                            basis='', note='모델 비적용 — ' + na[t], v1='', diff=''))
            continue
        pts, g, n, total, basis, why = score_row(d, rubric)
        fb = fallback_items(d, rubric)
        if fb:
            why = (why + ' · ' if why else '') + '연간 폴백(TTM 아님): ' + '·'.join(fb)
        v1 = num((J.get(t) or {}).get('health_points'))
        out.append(dict(ticker=t, asof=d.get('asof', ''),
                        health_v2='' if pts is None else f'{pts:g}', grade_v2=g, n_items=f'{n}/{total}',
                        basis=basis, note=why,
                        v1='' if v1 is None else f'{v1:g}',
                        diff='' if (pts is None or v1 is None) else f'{pts - v1:+g}'))
    # ★ 부적용 목록에 있는데 derived에 행이 없는 종목(CCJ — us-gaap이 없어 facts·derived에서 빠진다)도
    #   「모델 비적용」 행을 낸다. 안 내면 웹이 「유니버스 중 N종목 없음」으로 조용한 누락과 구분 못 한다.
    #   asof는 재무제표 기준일이라 지어내지 않고 비운다. 목록은 사람이 적으므로 다른 종목의 누락은 계속 드러난다.
    seen = {d['ticker'] for d in derived_rows}
    for t in sorted(na):
        if t not in seen:
            out.append(dict(ticker=t, asof='', health_v2='', grade_v2='', n_items='0/%d' % len(rubric['items']),
                            basis='', note='모델 비적용 — ' + na[t], v1='', diff=''))
    return out


COLS = ['ticker', 'asof', 'health_v2', 'grade_v2', 'n_items', 'basis', 'note', 'v1', 'diff']


def self_test():
    print('■ 자체검사')
    rub = {'items': {'유동성': {'metric': 'cr', 'low': 0.8, 'high': 2.0, 'invert': False, 'points': 20},
                     '레버리지': {'metric': 'de', 'low': 0.5, 'high': 3.0, 'invert': True, 'points': 20},
                     '이자감당': {'metric': 'ic', 'low': 1.0, 'high': 8.0, 'invert': False, 'points': 20}},
           'min_items': 2, 'grades': [['A', 85], ['B', 70], ['C', 55], ['D', 40], ['F', 0]],
           'not_applicable': {'_설명': 'x', 'BANK': '은행'}}
    sp = rub['items']['유동성']
    chk('경계 아래는 0점', item_points(0.5, sp), 0.0)
    chk('경계 위는 만점', item_points(3.0, sp), 20.0)
    chk('가운데는 직선 (1.4 → 10점)', item_points(1.4, sp), 10.0)
    chk('없으면 None (0으로 안 채운다)', item_points(None, sp), None)
    inv = rub['items']['레버리지']
    chk('역방향: 낮을수록 만점', item_points(0.2, inv), 20.0)
    chk('역방향: 높으면 0점', item_points(5.0, inv), 0.0)
    chk('자본잠식(음수 D/E)은 0점', item_points(-1.0, inv), 0.0)
    rows = run([{'ticker': 'AA', 'cr': '3', 'de': '0.1', 'ic': '20'},
                {'ticker': 'BB', 'cr': '3', 'de': '', 'ic': ''},
                {'ticker': 'CC', 'cr': '1.4', 'de': '0.1', 'ic': ''},
                {'ticker': 'BANK', 'cr': '9', 'de': '9', 'ic': '9'}], rub,
               [{'ticker': 'AA', 'health_points': '90'}])
    R = {r['ticker']: r for r in rows}
    chk('전부 만점이면 100·A', (R['AA']['health_v2'], R['AA']['grade_v2']), ('100', 'A'))
    chk('v1이 있으면 차이를 적는다', R['AA']['diff'], '+10')
    chk('잰 항목이 부족하면 점수 없음', (R['BB']['health_v2'], R['BB']['note'][:4]), ('', '산출불가'))
    chk('잰 항목만으로 환산한다 (10+20)/40 = 75 · B', (R['CC']['health_v2'], R['CC']['grade_v2'], R['CC']['n_items']), ('75', 'B', '2/3'))
    chk('부적용 업종은 계산하지 않는다', (R['BANK']['health_v2'], R['BANK']['note'][:6]), ('', '모델 비적용'))
    rows2 = run([{'ticker': 'AA', 'cr': '3', 'de': '0.1', 'ic': '20'},
                 {'ticker': 'BANK', 'cr': '9', 'de': '9', 'ic': '9'}],
                dict(rub, not_applicable={'_설명': 'x', 'BANK': '은행', 'NOFACTS': 'us-gaap 없음'}))
    R2 = {r['ticker']: r for r in rows2}
    chk('derived에 없는 부적용 종목도 행을 낸다 (asof·점수는 비운다)',
        (R2['NOFACTS']['health_v2'], R2['NOFACTS']['asof'], R2['NOFACTS']['note']), ('', '', '모델 비적용 — us-gaap 없음'))
    chk('derived에 있는 부적용 종목은 중복되지 않는다', [r['ticker'] for r in rows2].count('BANK'), 1)
    chk('부적용 목록의 _설명 키는 행이 되지 않는다', '_설명' in R2, False)
    chk('일반 종목 점수는 그대로다', R2['AA']['health_v2'], R['AA']['health_v2'])
    rub4 = dict(rub, items=dict(rub['items'], 이자감당=dict(rub['items']['이자감당'], metric='interest_coverage')))
    R4 = {r['ticker']: r for r in run([{'ticker': 'FB', 'cr': '3', 'de': '0.1', 'interest_coverage': '20', 'ttm_basis': 'OI=FY폴백(2025-12-31) INT=FY+YTD'},
                                       {'ticker': 'OK', 'cr': '3', 'de': '0.1', 'interest_coverage': '20', 'ttm_basis': 'OI=FY+YTD INT=4Q'}], rub4)}
    chk('연간 폴백으로 만든 항목은 사유에 표시한다', R4['FB']['note'], '연간 폴백(TTM 아님): 이자감당')
    chk('폴백이 없으면 표시도 없다', R4['OK']['note'], '')
    chk('근거에 항목·비율이 적힌다', '유동성 20(cr 3.00)' in R['AA']['basis'], True)
    # v2.1 레버리지 = 순부채/EBITDA — 순현금은 만점, EBITDA ≤ 0은 0점
    nc = {'metric': 'nde', 'low': 1.0, 'high': 4.0, 'invert': True, 'points': 20, 'net_cash_full': True}
    chk('순현금(음수 비)은 만점 — 자본잠식 0점 규칙에 먹히지 않는다', item_points(-0.5, nc), 20.0)
    chk('net_cash_full이 없으면 음수는 여전히 0점', item_points(-0.5, dict(nc, net_cash_full=False)), 0.0)
    chk('순부채 1.0배 이하는 만점·4.0배 이상은 0점·2.5배는 10점',
        (item_points(1.0, nc), item_points(4.0, nc), item_points(2.5, nc)), (20.0, 0.0, 10.0))
    rub5 = dict(rub, items=dict(rub['items'], 레버리지=nc))
    R5 = {r['ticker']: r for r in run([
        {'ticker': 'NC', 'cr': '3', 'nde': '-1.5', 'net_debt': '-900', 'ebitda_ttm': '600', 'ic': '20'},
        {'ticker': 'NCNE', 'cr': '3', 'nde': '', 'net_debt': '-900', 'ebitda_ttm': '-50', 'ic': '20'},
        {'ticker': 'NEG', 'cr': '3', 'nde': '', 'net_debt': '500', 'ebitda_ttm': '-50', 'ic': '20'},
        {'ticker': 'ND', 'cr': '3', 'nde': '2.5', 'net_debt': '500', 'ebitda_ttm': '200', 'ic': '20'},
        {'ticker': 'NODA', 'cr': '3', 'nde': '', 'net_debt': '500', 'ebitda_ttm': '', 'ic': '20'}], rub5)}
    chk('순현금 종목은 레버리지 20점 → 전체 100', R5['NC']['health_v2'], '100')
    chk('순현금이면 EBITDA가 음수여도 만점(레버리지는 빚이 없다는 뜻)', R5['NCNE']['health_v2'], '100')
    chk('순부채가 있는데 EBITDA ≤ 0이면 레버리지 0점 → (20+0+20)/60', R5['NEG']['health_v2'], '66.7')
    chk('EBITDA ≤ 0 근거에 사유가 적힌다', 'EBITDA≤0' in R5['NEG']['basis'], True)
    chk('보통 종목은 비로 점수를 낸다 (2.5배 → 10점 → 50/60)', R5['ND']['health_v2'], '83.3')
    chk('EBITDA 재료(감가상각)가 없으면 그 항목은 빈다 (0점으로 채우지 않는다)', R5['NODA']['n_items'], '2/3')
    rub6 = dict(rub, items=dict(rub['items'], 레버리지=dict(nc, metric='net_debt_to_ebitda')))
    R6 = {r['ticker']: r for r in run([
        {'ticker': 'FB', 'cr': '3', 'net_debt_to_ebitda': '1', 'net_debt': '10', 'ebitda_ttm': '10', 'ic': '20', 'ttm_basis': 'OI=FY폴백(2025-12-31) DA=FY+YTD'}], rub6)}
    chk('순부채/EBITDA의 영업이익·감가상각이 연간 폴백이면 표시한다', R6['FB']['note'], '연간 폴백(TTM 아님): 레버리지')
    print(f'  OK {OK} · NG {NG}')
    return NG == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--derived', default='ops/metrics/derived.csv')
    ap.add_argument('--rubric', default='ops/ledgers/health_rubric.json')
    ap.add_argument('--judgment', default='ops/ledgers/judgment_scores.csv')
    ap.add_argument('--out', default='ops/quant/health_generated.csv')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    rubric = json.load(open(a.rubric, encoding='utf-8'))
    D = list(csv.DictReader(open(a.derived, encoding='utf-8-sig')))
    J = list(csv.DictReader(open(a.judgment, encoding='utf-8-sig'))) if os.path.exists(a.judgment) else []
    rows = run(D, rubric, J)
    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator='\n'); w.writeheader(); w.writerows(rows)
    scored = [r for r in rows if r['health_v2']]
    both = [r for r in scored if r['v1']]
    print(f"■ 건전성 v2 ({rubric['version']}) — {len(rows)}종목 · 점수 {len(scored)} · 모델 비적용 {sum(1 for r in rows if r['note'].startswith('모델'))} · 산출불가 {sum(1 for r in rows if r['note'].startswith('산출불가'))}")
    from collections import Counter
    print('   등급 분포 v2:', dict(sorted(Counter(r['grade_v2'] for r in scored).items())))
    if both:
        diffs = [float(r['diff']) for r in both]
        same_grade = sum(1 for r in both if r['grade_v2'] == (next((j['health_grade'] for j in J if j['ticker'] == r['ticker']), '')))
        print(f"   v1 대조 {len(both)}종목: 등급 일치 {same_grade} · 점수차 평균 {sum(diffs)/len(diffs):+.1f} · |차| 중앙값 {sorted(abs(x) for x in diffs)[len(diffs)//2]:.0f}")
        big = sorted(both, key=lambda r: -abs(float(r['diff'])))[:8]
        print('   가장 벌어진 8:', ' · '.join(f"{r['ticker']} v1 {r['v1']}→v2 {r['health_v2']}" for r in big))
    print(f"   저장: {a.out}  (source={rubric['source']} — 투자점수는 아직 {rubric['source']}를 읽는다)")


if __name__ == '__main__':
    main()
