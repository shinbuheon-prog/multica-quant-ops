# -*- coding: utf-8 -*-
"""자기 이력 대비 밸류에이션 백분위 — P/S·P/E의 「지금 값이 자기 3년 이력에서 어디쯤인가」 (2026-09-27 A, 「투자대기」 저평가 축 보강).

★ 왜
  「투자대기」의 저평가 축이 워크북 보수 내재가치 하나뿐이라 23종목 중 저평가 0개였다. 애널리스트 컨센서스는 레포에 없다(컨센서스괴리 전부 공란).
  레포에 이미 있는 두 원천 — SEC 팩트(분기 매출·순이익·희석주식수, 접수일 포함)와 가격 이력(1,500봉) — 로 각 거래일의 TTM P/S·P/E를
  「그날 시장이 알고 있던 최신 공시」 기준으로 다시 만들고, 현재 값의 자기 이력 백분위를 낸다. 낮을수록 자기 과거보다 싸다.

★ 한계 (candidate_rules.json 과 시트 머리글 메모에도 적는다)
  · "자기 과거보다 싸다"는 성장이 꺾여 싸진 경우(cheap for a reason)를 구분하지 못한다 — 조정·추세·사업질과 나란히 보는 참고 축.
  · 상장 2년 미만(ALAB·CRCL·SPCX)은 이력이 짧아 백분위가 불안정 → n_days < MIN_DAYS 면 비운다.
  · P/E는 TTM 순이익 ≤ 0 이면 정의되지 않는다(적자 구간은 비움). P/S는 매출 0이면 비움.
  · 주식수는 분기 가중평균 희석주식수(팩트 SH)를 그 분기 이후 다음 공시까지 고정 — 자사주 매입 효과는 분기 단위로만 반영.
  · Q4 분기값은 10-K 연간 − 3분기(kill_check.q_series 와 같은 규칙).

★ 산출 ops/quant/hist_multiples.csv
  ticker, asof, price, ps_now, ps_pct, ps_med, pe_now, pe_pct, pe_med, n_days, first_day, note

★ 쓰는 법
  python3 tools/hist_multiples.py --facts ops/facts/facts.csv --prices ops/prices/prices_long_history.csv --out ops/quant/hist_multiples.csv
  python3 tools/hist_multiples.py --self-test
"""
import argparse, bisect, csv, datetime as dt, os, statistics, sys
from collections import defaultdict

Q_MIN, Q_MAX, Y_MIN, Y_MAX = 80, 100, 350, 380
LOOKBACK_DAYS = 756        # 거래일 약 3년
MIN_DAYS = 250             # 이력이 이보다 짧으면 백분위를 내지 않는다
OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def num(v):
    try: return float(str(v).strip())
    except (TypeError, ValueError): return None


def days(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def load_facts(rows):
    """{ticker: {concept: {(start,end): (val, filed)}}} — 기간(duration) 팩트만 · 같은 자리는 최초 접수값."""
    D = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        v = num(r.get('val')); f = (r.get('filed') or '').strip()
        if v is None or not f or not r.get('start') or not r.get('end'):
            continue
        key = (r['start'], r['end'])
        cur = D[r['ticker']][r['concept']].get(key)
        if cur is None or f < cur[1]:
            D[r['ticker']][r['concept']][key] = (v, f)
    return D


def quarters(con, additive=True):
    """{end: (val, filed)} 분기값. 10-K의 Q4는 연간 − 3분기(접수일은 10-K의 것).
    additive=False(가중평균 주식수처럼 더할 수 없는 값)면 Q4에 연간 값을 그대로 쓴다 — 빼면 음수가 나온다(JPM −56억주 실측)."""
    qs = {en: (v, f) for (st, en), (v, f) in con.items() if Q_MIN <= days(st, en) <= Q_MAX}
    for (st, en), (v, f) in con.items():
        if Y_MIN <= days(st, en) <= Y_MAX and en not in qs:
            if not additive:
                qs[en] = (v, f); continue
            prior = [q for q in qs if st < q < en]
            if len(prior) == 3:
                qs[en] = (v - sum(qs[q][0] for q in prior), f)
    return qs


def ttm_points(flow_q, sh_q):
    """분기말마다 (filed, qend, ttm_per_share). 4개 연속 분기(각 80~100일 간격)가 있어야 한다. filed = 그 4분기·주식수 중 가장 늦은 접수일.
    매출(P/S)과 순이익(P/E)을 따로 부른다 — JPM처럼 매출 태그가 2014년에 끊긴 종목도 P/E는 살아야 한다."""
    ends = sorted(flow_q)
    out = []
    for i in range(3, len(ends)):
        w = ends[i-3:i+1]
        if any(not (Q_MIN - 10 <= days(w[j], w[j+1]) <= Q_MAX + 10) for j in range(3)):
            continue
        sh = sh_q.get(w[-1])
        if not sh or sh[0] <= 0:
            continue
        total = sum(flow_q[e][0] for e in w)
        filed = max(max(flow_q[e][1] for e in w), sh[1])
        out.append((filed, w[-1], total / sh[0]))
    out.sort()
    return out


STALE_DAYS = 400           # 그날 기준 마지막 공시가 이보다 오래됐으면 그 배수는 없는 것으로 (JPM 매출 태그 2014년 단절 실측)


def daily_series(prices, points):
    """prices [(date, close)] 오름차순 · points [(filed, qend, per_share)] → {date: multiple|None}. 그날 이전 최신 공시 기준, 공시가 STALE_DAYS 넘게 묵으면 None."""
    out = {}
    if not points:
        return out
    fdates = [p[0] for p in points]
    for d, px in prices:
        i = bisect.bisect_right(fdates, d) - 1
        if i < 0 or days(fdates[i], d) > STALE_DAYS:
            continue
        ps = points[i][2]
        out[d] = px / ps if ps and ps > 0 else None
    return out


def daily_multiples(prices, rev_pts, ni_pts):
    """→ [(date, ps|None, pe|None)] — 둘 중 하나라도 있는 날만."""
    S, E = daily_series(prices, rev_pts), daily_series(prices, ni_pts)
    return [(d, S.get(d), E.get(d)) for d, _ in prices if d in S or d in E]


def percentile(hist, now):
    """이력에서 now 보다 작은 값의 비율(%). 낮을수록 자기 과거보다 싸다."""
    h = [x for x in hist if x is not None]
    if not h or now is None:
        return None
    return round(100 * sum(1 for x in h if x < now) / len(h), 1)


def summarize(ticker, prices, D, mcap=None):
    """mcap = 현재 시가총액(ops/quant/mcap.csv)이 있으면 주식수 단위 검사에 쓴다 — TEM은 주식수를 천 단위로 적어 P/S가 0.01로 나왔다(실측)."""
    con = D.get(ticker) or {}
    rev_q, ni_q, sh_q = quarters(con.get('REV', {})), quarters(con.get('NI', {})), quarters(con.get('SH', {}), additive=False)
    row = {'ticker': ticker, 'asof': prices[-1][0] if prices else '', 'price': f'{prices[-1][1]:.2f}' if prices else '',
           'ps_now': '', 'ps_pct': '', 'ps_med': '', 'pe_now': '', 'pe_pct': '', 'pe_med': '', 'n_days': 0, 'first_day': '', 'note': ''}
    if mcap and sh_q and prices:
        last_sh = sh_q[max(sh_q)][0]; implied = prices[-1][1] * last_sh
        if implied < mcap / 5 or implied > mcap * 5:
            row['note'] = f'주식수 단위 의심(가격×주식수 {implied/1e9:.2f}B vs 시총 {mcap/1e9:.1f}B) — 보류'; return row
    rev_pts, ni_pts = ttm_points(rev_q, sh_q), ttm_points(ni_q, sh_q)
    m = daily_multiples(prices, rev_pts, ni_pts)
    row['n_days'] = len(m); row['first_day'] = m[0][0] if m else ''
    if not rev_pts and not ni_pts:
        row['note'] = 'TTM 4분기(매출·순이익·주식수)가 안 모임'; return row
    if m and m[-1][0] != prices[-1][0]:
        row['note'] = f'최근 공시 단절 — 마지막 배수 {m[-1][0]} (주식수·매출 태그가 그 뒤로 없음, BKR 2021 실측)'
        row['n_days'] = 0; return row
    if len(m) < MIN_DAYS:
        row['note'] = f'이력 {len(m)}일 < {MIN_DAYS} — 백분위 보류'; return row
    hist = m[-LOOKBACK_DAYS:]
    d, ps, pe = hist[-1]
    ni_stale = (not ni_pts) or days(ni_pts[-1][0], d) > STALE_DAYS
    ps_h = [x[1] for x in hist]; pe_h = [x[2] for x in hist]
    notes = []
    if ps is not None:
        row['ps_now'] = f'{ps:.2f}'; row['ps_pct'] = percentile(ps_h[:-1], ps); row['ps_med'] = f'{statistics.median([x for x in ps_h if x is not None]):.2f}'
    else:
        notes.append('P/S 없음(매출 팩트 단절·묵음)')
    if pe is not None:
        row['pe_now'] = f'{pe:.1f}'; row['pe_pct'] = percentile(pe_h[:-1], pe)
        pe_valid = [x for x in pe_h if x is not None]
        row['pe_med'] = f'{statistics.median(pe_valid):.1f}' if pe_valid else ''
        if len(pe_valid) < len(pe_h) * 0.5:
            notes.append('P/E 이력의 절반 이상이 적자 구간')
    else:
        notes.append('순이익 팩트 단절(태그 변경, AVGO 2019 실측)' if ni_stale else 'TTM 순이익 ≤ 0 — P/E 없음')
    row['note'] = ' · '.join(notes)
    return row


def load_prices(path):
    P = defaultdict(list)
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        c = num(r.get('close'))
        if c: P[r['ticker']].append((r['timestamp'], c))
    for t in P: P[t].sort()
    return P


def self_test():
    print('■ 자체검사')
    # 4분기 매출 100씩·순이익 10씩·주식수 10 → rev/sh 40 · eps 4. 5번째 분기부터 매출 200(성장) → rev/sh 60.
    def q(st, en, v, f): return ((st, en), (v, f))
    ends = ['2024-03-31', '2024-06-30', '2024-09-30', '2024-12-31', '2025-03-31', '2025-06-30']
    starts = ['2024-01-01', '2024-04-01', '2024-07-01', '2024-10-01', '2025-01-01', '2025-04-01']
    filed = ['2024-05-01', '2024-08-01', '2024-11-01', '2025-02-15', '2025-05-01', '2025-08-01']
    con = {'REV': {}, 'NI': {}, 'SH': {}}
    for i in range(6):
        rev = 100 if i < 4 else 200
        if i == 3:   # Q4는 10-K 연간으로만 준다 → 파생돼야 한다
            con['REV'][('2024-01-01', '2024-12-31')] = (400, filed[3]); con['NI'][('2024-01-01', '2024-12-31')] = (40, filed[3])
        else:
            con['REV'][(starts[i], ends[i])] = (rev, filed[i]); con['NI'][(starts[i], ends[i])] = (10, filed[i])
        con['SH'][(starts[i], ends[i])] = (10, filed[i])
    rq = quarters(con['REV'])
    chk('10-K 연간에서 Q4 = 400 − 300 = 100 파생', rq['2024-12-31'][0], 100)
    sq = quarters(con['SH'], additive=False)
    con['SH'][('2024-01-01', '2024-12-31')] = (10, filed[3]); del con['SH'][(starts[3], ends[3])]
    chk('주식수는 더할 수 없다 — Q4에 연간 가중평균을 그대로', quarters(con['SH'], additive=False)['2024-12-31'][0], 10)
    rev_pts, ni_pts = ttm_points(rq, sq), ttm_points(quarters(con['NI']), sq)
    chk('TTM 점: 2024-12-31(rev/sh 40) · 2025-03-31(50) · 2025-06-30(60) · eps 4', ([(p[1], round(p[2])) for p in rev_pts], [round(p[2]) for p in ni_pts]), ([('2024-12-31', 40), ('2025-03-31', 50), ('2025-06-30', 60)], [4, 4, 4]))
    chk('접수일은 4분기·주식수 중 가장 늦은 것', rev_pts[0][0], '2025-02-15')
    prices = [('2025-02-14', 100), ('2025-02-18', 100), ('2025-05-02', 100), ('2025-08-04', 120)]
    m = daily_multiples(prices, rev_pts, ni_pts)
    chk('접수 전날은 없음 · 접수 후 P/S 2.5 · 다음 공시 뒤 2.0 · 마지막 120/60=2.0, P/E 30', [(d, round(ps, 2), round(pe, 1)) for d, ps, pe in m], [('2025-02-18', 2.5, 25.0), ('2025-05-02', 2.0, 25.0), ('2025-08-04', 2.0, 30.0)])
    chk('백분위: 이력 [1,2,3,4] 에서 2.5 → 50%', percentile([1, 2, 3, 4], 2.5), 50.0)
    chk('P/E는 이익 ≤ 0 이면 None', daily_multiples([('2025-03-01', 10)], [], [('2025-02-15', '2024-12-31', -1)])[0][2], None)
    chk('공시가 400일 넘게 묵으면 그 배수는 없다(JPM 2014 매출 단절)', daily_multiples([('2027-01-01', 10)], rev_pts, ni_pts), [])
    chk('주식수 단위 의심(가격×주식수가 시총의 1/5 미만)이면 보류', '단위 의심' in summarize('T', [('2025-08-04', 120)], {'T': con}, mcap=120 * 10 * 1000)['note'], True)
    D = {'T': con}
    long = [(f'2025-{m:02d}-{d:02d}', 100) for m in range(3, 13) for d in range(1, 29)]  # 280일
    r = summarize('T', long, D)
    chk('이력 ≥ 250일이면 백분위가 난다', (r['n_days'] >= 250, r['ps_pct'] is not None and r['ps_pct'] != ''), (True, True))
    r2 = summarize('T', long[:100], D)
    chk('이력 < 250일이면 보류 사유', '보류' in r2['note'], True)
    r3 = summarize('T', long + [('2027-06-01', 100)], D)
    chk('마지막 배수가 최근 가격일이 아니면(공시 단절) 값을 내지 않는다', ('단절' in r3['note'], r3['ps_now']), (True, ''))
    print(f'  OK {OK} · NG {NG}')
    return NG == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--facts', default='ops/facts/facts.csv')
    ap.add_argument('--prices', default='ops/prices/prices_long_history.csv')
    ap.add_argument('--out', default='ops/quant/hist_multiples.csv')
    ap.add_argument('--mcap', default='ops/quant/mcap.csv', help='현재 시가총액(주식수 단위 검사용) — 없으면 검사 생략')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    D = load_facts(csv.DictReader(open(a.facts, encoding='utf-8-sig')))
    P = load_prices(a.prices)
    M = {}
    if os.path.exists(a.mcap):
        for r in csv.DictReader(open(a.mcap, encoding='utf-8-sig')):
            v = num(r.get('mcap') or r.get('market_cap') or r.get('mcap_usd'))
            if v: M[r.get('ticker')] = v
    rows = [summarize(t, P[t], D, M.get(t)) for t in sorted(D) if t in P]
    cols = ['ticker', 'asof', 'price', 'ps_now', 'ps_pct', 'ps_med', 'pe_now', 'pe_pct', 'pe_med', 'n_days', 'first_day', 'note']
    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator='\n'); w.writeheader(); w.writerows(rows)
    done = [r for r in rows if r['ps_pct'] != '']
    print(f"■ 이력 백분위 {len(done)}/{len(rows)}종목 → {a.out}")
    for r in sorted(done, key=lambda r: r['ps_pct']):
        print(f"   {r['ticker']:6s} P/S {r['ps_now']:>6s} (3y중앙 {r['ps_med']:>6s}) 백분위 {r['ps_pct']:>5}  P/E {r['pe_now']:>6s} 백분위 {str(r['pe_pct']):>5}  {r['note']}")
    for r in rows:
        if r['ps_pct'] == '': print(f"   {r['ticker']:6s} — {r['note']}")


if __name__ == '__main__':
    main()
