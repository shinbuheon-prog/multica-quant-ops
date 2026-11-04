# -*- coding: utf-8 -*-
"""투자대기 대기열 v2 — 품질 게이트를 통과한 종목에 가격 축(조정·저평가·추세)을 붙여 ops/quant/candidates.csv 를 만든다 (2026-09-27 재검수).

★ v1 → v2 (같은 날 밤)
  v1은 진입을 「워크북 목표주가 여력 ≥ 0」 하나로 판정했다. 실측: 품질 통과 23종목 전부 '가격 대기'. 원인은 워크북 목표주가가
  확률가중 **보수적 내재가치**라(AAPL $184 vs 현재 $341) 우량주에선 거의 항상 음수라는 것 — 그걸 대기 조건으로 쓰면 대기가 아니라 방치다.
  v2는 가격 이력(prices_long_history.csv)에서 직접 잰다:
    조정   52주 고점 대비 낙폭 ≤ −15%          → 좋은 회사가 눌렸다
    저평가 보수 내재가치 대비 여력 ≥ 0 (근접 ≥ −15%) → 안전마진
    추세   50일선·200일선 위                   → 지금 사도 추세가 살아 있다
  태그가 하나도 없으면 「관망」. 새 점수는 만들지 않는다 — 시트 열과 가격 이력을 정책(candidate_rules.json)대로 분류만 한다.
  관심종목(가격전용·도쿄/서울)은 재무가 없어 게이트를 못 걸고 가격 축만 붙인다(「사업질 미평가」).

★ 쓰는 법
  python3 tools/candidates.py --sheet ops/quant/sheet_export_generated.csv --watch ops/ledgers/watchlist_priceonly_export.csv \\
      --prices ops/prices/prices_long_history.csv --rules ops/ledgers/candidate_rules.json --approved ops/ledgers/quality_approved.csv \\
      --out ops/quant/candidates.csv
  python3 tools/candidates.py --self-test
"""
import argparse, collections, csv, json, os, re, sys

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def pct(v):
    m = re.match(r'\s*([+-]?\d+(?:\.\d+)?)\s*%', str(v or ''))
    return float(m.group(1)) if m else None


def num(v):
    try: return float(str(v).strip())
    except (TypeError, ValueError): return None


def fmt(v, d=1):
    return '' if v is None else f'{v:.{d}f}'


def fmt_price(v):
    """종가 표기 — 소수 4자리까지 두고 끝의 0은 지운다(276000.0000 → 276000 · 81.4400 → 81.44). 통화는 그 행 구분을 따른다."""
    return '' if v is None else f'{v:.4f}'.rstrip('0').rstrip('.')


def load_prices(path):
    """{ticker: [(date, adj_close), …] 오름차순}. adj_close 없으면 close."""
    P = collections.defaultdict(list)
    if not path or not os.path.exists(path):
        return P
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        c = num(r.get('adj_close')) or num(r.get('close'))
        if c is not None:
            P[r['ticker']].append((r['timestamp'], c))
    for t in P: P[t].sort()
    return P


def load_daily_latest(path):
    """{ticker: (date, close)} — ops/prices/daily_prices.csv(평일 수집)의 종목별 최신 close (2026-10-19 N10).
    stale=true 행(수집 실패로 옛 값을 다시 적은 행 — price_freshness.py와 같은 규칙)은 뺀다. 파일 없으면 빈 dict.
    ★ 왜 — 가격전용 행의 「기준종가」는 사람 손값 ref_price라 50종목 중 19만 차 있고, 시트 「투자대기」 현재가가
      GOOGLEFINANCE 실패(도쿄 등) 뒤 기준종가로 내려오니 31행이 빈칸이었다. 레포 시세는 49/50 있다 — 그걸 별도 열로 싣는다.
      기준종가(사람 손값)는 뜻이 다르므로 덮지 않는다."""
    D = {}
    if not path or not os.path.exists(path):
        return D
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        if (r.get('stale') or '').strip().lower() == 'true':
            continue
        c, d = num(r.get('close')), (r.get('date') or '').strip()
        if c is None or not d:
            continue
        t = (r.get('ticker') or '').strip()
        if t not in D or d > D[t][0]:
            D[t] = (d, c)
    return D


def technicals(series, min_bars=60):
    """→ {last, dd52, ma50, ma200, asof} 또는 None(봉 부족). 200일선은 봉이 모자라면 있는 만큼(주석에 남김)."""
    if len(series) < min_bars:
        return None
    c = [x[1] for x in series]; last = c[-1]
    hi52 = max(c[-252:]); w50 = c[-50:]; w200 = c[-200:]
    return {'last': last, 'dd52': (last / hi52 - 1) * 100, 'ma50': (last / (sum(w50) / len(w50)) - 1) * 100,
            'ma200': (last / (sum(w200) / len(w200)) - 1) * 100, 'asof': series[-1][0], 'n': len(c)}


def passes_gate(row, gate):
    why = []
    for col, rule in gate.items():
        v = (row.get(col) or '').strip()
        if 'in' in rule and v not in rule['in']: why.append(f"{col} {v or '공란'}")
        if 'not_in' in rule and v in rule['not_in']: why.append(f"{col} {v or '공란'}")
        if 'not_startswith' in rule and any(v.startswith(p) for p in rule['not_startswith']): why.append(f"{col} {v.split(' ')[0]}")
    return (not why), why


def tags_for(tech, iv_up, th, hist=None):
    """→ 태그 목록 (조정·저평가(내재)/근접·저평가(이력)·추세). tech None이면 가격 축 없음. hist = hist_multiples 행(자기 이력 P/S·P/E 백분위)."""
    tg = []
    if tech and tech['dd52'] <= th['drawdown_52w']: tg.append('조정')
    if iv_up is not None:
        if iv_up >= th['iv_upside']: tg.append('저평가(내재)')
        elif iv_up >= th['iv_near']: tg.append('근접')
    if hist:
        ps_p, pe_p = num(hist.get('ps_pct')), num(hist.get('pe_pct'))
        cut = th.get('hist_pct_max', 25)
        if (ps_p is not None and ps_p <= cut) or (pe_p is not None and pe_p <= cut): tg.append('저평가(이력)')
    if tech and tech['ma50'] > 0 and tech['ma200'] > 0: tg.append('추세')
    return tg


def load_approved(path):
    if not path or not os.path.exists(path): return {}
    best = {}
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        q = num(r.get('quality'))
        if q is not None and (r['ticker'] not in best or r.get('approved_on', '') >= best[r['ticker']][0]):
            best[r['ticker']] = (r.get('approved_on', ''), q)
    return {t: q for t, (_, q) in best.items()}


def load_hist(path):
    if not path or not os.path.exists(path): return {}
    return {r['ticker']: r for r in csv.DictReader(open(path, encoding='utf-8-sig'))}


def load_consensus(path):
    """세션이 WebSearch/WebFetch로 받아 넣는 애널리스트 컨센서스 목표주가 스냅샷(자동 갱신 아님 — collected_on 참고).
    자동 수집 경로 없음(WebSearch/WebFetch는 Actions에서 못 돈다) — 사람 승인 없이 세션이 주기적으로 갱신."""
    if not path or not os.path.exists(path): return {}
    return {r['ticker']: r for r in csv.DictReader(open(path, encoding='utf-8-sig'))}


def build(sheet_rows, watch_rows, prices, rules, approved=None, judgment=None, hist=None, consensus=None, daily=None):
    """→ (rows_out, rejected). judgment = {ticker: rubric_사업질(사람값)} — 승인값보다 우선. hist = {ticker: hist_multiples 행}.
    daily = {ticker: (date, close)} (load_daily_latest) — 가격전용 행의 「최근종가 · 최근종가일」. 없는 종목은 빈칸 + 「시세 없음」(지어내지 않음)."""
    th, gate, approved, judgment, hist, consensus, daily = rules['thresholds'], rules['quality_gate'], approved or {}, judgment or {}, hist or {}, consensus or {}, daily or {}
    out, rejected = [], []
    for r in sheet_rows:
        t = (r.get('티커') or '').strip()
        ok, why = passes_gate(r, gate)
        if not ok: rejected.append((t, why)); continue
        tech = technicals(prices.get(t, []))
        iv_up = pct(r.get('현재가여력'))
        h = hist.get(t) or {}
        cs = consensus.get(t) or {}
        tg = tags_for(tech, iv_up, th, h)
        q = judgment.get(t) if judgment.get(t) is not None else approved.get(t)
        out.append({'구분': 'US', '티커': t, '종목명': r.get('종목명', ''), '투자점수': r.get('투자점수', ''), '매력도': r.get('매력도', ''),
                    '건전성등급': r.get('건전성등급', ''), '건전성v2등급': r.get('건전성v2등급', ''), '사업질': fmt(q, 2) if q is not None else '',
                    '판정': r.get('판정', ''), '관심신호': r.get('관심신호', ''), '킬상태': (r.get('킬상태') or '').split(' —')[0],
                    '52주낙폭%': fmt(tech['dd52']) if tech else '', '50일선%': fmt(tech['ma50']) if tech else '', '200일선%': fmt(tech['ma200']) if tech else '',
                    '내재가치여력%': fmt(iv_up), '목표주가(보수)': (r.get('목표주가') or '').split(' (')[0],
                    'P/S': h.get('ps_now', ''), 'P/S백분위': h.get('ps_pct', ''), 'P/E': h.get('pe_now', ''), 'P/E백분위': h.get('pe_pct', ''), '이력메모': h.get('note', ''),
                    '코어게이트': (r.get('코어게이트') or '').split(' —')[0],
                    '코어상태': r.get('코어상태', ''), '가격일': tech['asof'] if tech else '',
                    '구글심볼': r.get('구글심볼', ''), '기준종가': r.get('기준종가', ''), '기준종가일': r.get('가격일', ''),
                    '최근종가': '', '최근종가일': '',
                    '컨센서스목표주가': cs.get('consensus_mean', ''), '컨센서스최저': cs.get('consensus_low', ''), '컨센서스최고': cs.get('consensus_high', ''),
                    '컨센서스n': cs.get('n_analysts', ''), '컨센서스수집일': cs.get('collected_on', ''),
                    '태그': ' · '.join(tg) if tg else rules.get('watch_label', '관망'), 'n_tags': len(tg)})
    for r in watch_rows:
        t = (r.get('ticker') or '').strip()
        tech = technicals(prices.get(t, []))
        tg = tags_for(tech, None, th)
        dl = daily.get(t)   # N10: 레포 일별 시세의 최신 종가 — 기준종가(사람 손값)와 별도 열
        out.append({'구분': r.get('exchange', ''), '티커': t, '종목명': r.get('name_ko') or r.get('name', ''), '투자점수': '', '매력도': '', '건전성등급': '', '건전성v2등급': '',
                    '사업질': '미평가', '판정': '', '관심신호': '', '킬상태': '',
                    '52주낙폭%': fmt(tech['dd52']) if tech else '', '50일선%': fmt(tech['ma50']) if tech else '', '200일선%': fmt(tech['ma200']) if tech else '',
                    '내재가치여력%': '', '목표주가(보수)': '', 'P/S': '', 'P/S백분위': '', 'P/E': '', 'P/E백분위': '', '이력메모': '재무 팩트 없음', '코어게이트': '가격전용', '코어상태': '', '가격일': tech['asof'] if tech else '이력 없음',
                    '구글심볼': r.get('gf_symbol', ''), '기준종가': r.get('ref_price', ''), '기준종가일': r.get('ref_price_date', ''),
                    '최근종가': fmt_price(dl[1]) if dl else '', '최근종가일': dl[0] if dl else '시세 없음',
                    '태그': (' · '.join(tg) if tg else rules.get('watch_label', '관망')) if tech else '가격 이력 없음', 'n_tags': len(tg)})
    def key(o):
        return (0 if o['구분'] == 'US' else 1, -o['n_tags'], -(num(o['투자점수']) or 0))
    out.sort(key=key)
    return out, rejected


# N10(2026-10-19): 「최근종가 · 최근종가일」은 코드가 붙이는 열이다 — candidate_rules.json은 사람 소유 파일이라 columns_out을 여기서
# 고치지 않는다. 사람이 columns_out에 같은 이름을 넣으면 그 자리를 따르고(중복 없음), 넣지 않으면 태그 바로 앞에 붙는다.
TOOL_COLS = ['최근종가', '최근종가일']


def write(out, path, rules):
    cols = rules['columns_out'] + [c for c in TOOL_COLS if c not in rules['columns_out']] + ['태그']
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator='\n', extrasaction='ignore'); w.writeheader(); w.writerows(out)


def self_test():
    print('■ 자체검사')
    rules = {'quality_gate': {'매력도': {'in': ['S', 'A', 'B']}, '판정': {'not_in': ['투기적', '미채점', '']}, '킬상태': {'not_startswith': ['발동']}},
             'thresholds': {'drawdown_52w': -15, 'iv_upside': 0, 'iv_near': -15}, 'watch_label': '관망',
             'columns_out': ['구분', '티커', '투자점수', '사업질', '52주낙폭%', '50일선%', '200일선%', '내재가치여력%']}
    def series(path):
        return [(f'2026-{i//28+1:02d}-{i%28+1:02d}', p) for i, p in enumerate(path)]
    prices = {'DIP': series([100]*200 + [80]*60),            # 고점 100 → 80: 낙폭 −20, 50·200일선 아래
              'UP':  series([50 + i*0.2 for i in range(260)]),  # 꾸준히 상승: 낙폭 0, 이동평균 위
              'JP1': series([100]*200 + [70]*60)}
    sheet = [{'티커': 'DIP', '투자점수': '7.0', '매력도': 'A', '판정': '중립', '킬상태': '미구조화 — K1', '현재가여력': '-40% (x)', '구글심볼': 'NASDAQ:DIP', '기준종가': '80.0', '가격일': '2026-09-25'},
             {'티커': 'UP', '투자점수': '8.0', '매력도': 'S', '판정': '중립 상단', '킬상태': '', '현재가여력': '+5% (x)', '구글심볼': 'NASDAQ:UP', '기준종가': '102.0', '가격일': '2026-09-25'},
             {'티커': 'FLAT', '투자점수': '6.5', '매력도': 'B', '판정': '중립', '킬상태': '', '현재가여력': '-10% (x)'},
             {'티커': 'BAD', '투자점수': '3.0', '매력도': 'D', '판정': '투기적', '킬상태': '발동 — K1', '현재가여력': '+90% (x)'}]
    watch = [{'ticker': 'JP1', 'exchange': 'TYO', 'name_ko': '일본1', 'gf_symbol': 'TYO:1234', 'ref_price': '3752', 'ref_price_date': '2026-09-02'},
             {'ticker': 'KR1', 'exchange': 'KRX', 'name_ko': '한국1'}]
    hist = {'DIP': {'ps_now': '3.0', 'ps_pct': '12.0', 'pe_now': '', 'pe_pct': '', 'note': ''}, 'UP': {'ps_now': '9', 'ps_pct': '95.0', 'pe_now': '40', 'pe_pct': '90.0', 'note': ''}}
    consensus = {'DIP': {'consensus_mean': '120.5', 'consensus_low': '90', 'consensus_high': '150', 'n_analysts': '12', 'collected_on': '2026-09-28'}}
    daily = {'JP1': ('2026-10-14', 3812.0), 'DIP': ('2026-10-14', 79.5)}     # KR1은 일부러 없음(PSTG 같은 시세 0건)
    out, rej = build(sheet, watch, prices, rules, approved={'DIP': 1.5}, judgment={'UP': 1.9}, hist=hist, consensus=consensus, daily=daily)
    T = {o['티커']: o for o in out}
    chk('게이트 탈락 BAD · 통과 3 + 가격전용 2', ([t for t, _ in rej], len(out)), (['BAD'], 5))
    chk('DIP: 낙폭 −20 → 조정 · P/S 백분위 12 → 저평가(이력) · 이동평균 아래 → 추세 없음', (T['DIP']['태그'], T['DIP']['52주낙폭%'], T['DIP']['P/S백분위']), ('조정 · 저평가(이력)', '-20.0', '12.0'))
    chk('UP: 여력 +5 → 저평가(내재) · 백분위 95 → 이력 태그 없음 · 이동평균 위 → 추세', T['UP']['태그'], '저평가(내재) · 추세')
    chk('FLAT: 가격 이력 없음 · 여력 −10 → 근접만', (T['FLAT']['태그'], T['FLAT']['52주낙폭%']), ('근접', ''))
    chk('사업질: 사람값(judgment) > 승인값', (T['UP']['사업질'], T['DIP']['사업질']), ('1.90', '1.50'))
    chk('가격전용: 게이트 없이 가격 축만 · 사업질 미평가 · 이력 없으면 표시', (T['JP1']['태그'], T['JP1']['사업질'], T['KR1']['태그']), ('조정', '미평가', '가격 이력 없음'))
    chk('현재가 폴백용 구글심볼·기준종가 그대로 전달(US·가격전용 둘 다)', (T['DIP']['구글심볼'], T['DIP']['기준종가'], T['JP1']['구글심볼'], T['JP1']['기준종가'], T['JP1']['기준종가일']),
        ('NASDAQ:DIP', '80.0', 'TYO:1234', '3752', '2026-09-02'))
    chk('구글심볼·기준종가 없으면 빈 문자열(지어내지 않음)', (T['FLAT']['구글심볼'], T['KR1']['기준종가']), ('', ''))
    chk('컨센서스 목표주가 있으면 통과, 없으면 빈 문자열(지어내지 않음)', (T['DIP']['컨센서스목표주가'], T['DIP']['컨센서스최저'], T['UP']['컨센서스목표주가']), ('120.5', '90', ''))
    chk('정렬: US 먼저 · 태그 수 · 투자점수 (DIP·UP 2개씩 → 점수 8.0 UP 먼저)', [o['티커'] for o in out], ['UP', 'DIP', 'FLAT', 'JP1', 'KR1'])
    chk('technicals: 봉 부족이면 None', technicals(series([1]*10)), None)
    chk('N10 최근종가: 가격전용은 일별 시세 최신 close · 기준종가(사람 손값)는 그대로 · 시세 없으면 빈칸+「시세 없음」 · US 행은 빈칸',
        (T['JP1']['최근종가'], T['JP1']['최근종가일'], T['JP1']['기준종가'], T['KR1']['최근종가'], T['KR1']['최근종가일'], T['DIP']['최근종가']),
        ('3812', '2026-10-14', '3752', '', '시세 없음', ''))
    chk('fmt_price: 끝의 0 제거 · None은 빈칸', (fmt_price(276000.0), fmt_price(81.44), fmt_price(3752.5), fmt_price(None)), ('276000', '81.44', '3752.5', ''))
    import tempfile
    with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False, encoding='utf-8', newline='') as f:
        f.write('ticker,date,close,stale\nA,2026-10-13,10.0,false\nA,2026-10-14,11.5,false\nB,2026-10-14,99.0,true\nB,2026-10-10,90.0,false\nC,2026-10-14,,false\n')
    chk('load_daily_latest: 종목별 최신일 · stale=true 행 제외 · close 없는 행 제외 · 없는 파일은 빈 dict',
        (load_daily_latest(f.name), load_daily_latest('/nonexistent/daily.csv')), ({'A': ('2026-10-14', 11.5), 'B': ('2026-10-10', 90.0)}, {}))
    os.unlink(f.name)
    import io
    buf = io.StringIO(); w = csv.DictWriter(buf, fieldnames=rules['columns_out'] + [c for c in TOOL_COLS if c not in rules['columns_out']] + ['태그'], lineterminator='\n'); w.writeheader()
    chk('write 열: 규칙 columns_out 뒤 · 태그 앞에 최근종가 · 최근종가일 (규칙 파일은 손대지 않는다)', buf.getvalue().strip().split(',')[-3:], ['최근종가', '최근종가일', '태그'])
    print(f'  OK {OK} · NG {NG}')
    return NG == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sheet', default='ops/quant/sheet_export_generated.csv')
    ap.add_argument('--watch', default='ops/ledgers/watchlist_priceonly_export.csv')
    ap.add_argument('--prices', default='ops/prices/prices_long_history.csv')
    ap.add_argument('--rules', default='ops/ledgers/candidate_rules.json')
    ap.add_argument('--approved', default='ops/ledgers/quality_approved.csv')
    ap.add_argument('--judgment', default='ops/ledgers/judgment_scores.csv')
    ap.add_argument('--hist', default='ops/quant/hist_multiples.csv', help='자기 이력 P/S·P/E 백분위(tools/hist_multiples.py)')
    ap.add_argument('--consensus', default='ops/quant/analyst_consensus.csv', help='애널리스트 컨센서스 목표주가 스냅샷(세션이 WebSearch로 수집·갱신 — Actions 자동수집 아님)')
    ap.add_argument('--daily', default='ops/prices/daily_prices.csv', help='일별 시세(평일 수집) — 가격전용 행의 「최근종가·최근종가일」(N10 2026-10-19). 없으면 빈칸')
    ap.add_argument('--out', default='ops/quant/candidates.csv')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    rules = json.load(open(a.rules, encoding='utf-8'))
    sheet = list(csv.DictReader(open(a.sheet, encoding='utf-8-sig')))
    watch = list(csv.DictReader(open(a.watch, encoding='utf-8-sig'))) if os.path.exists(a.watch) else []
    judgment = {}
    if os.path.exists(a.judgment):
        for r in csv.DictReader(open(a.judgment, encoding='utf-8-sig')):
            q = num(r.get('rubric_사업질'))
            if q is not None: judgment[r['ticker']] = q
    out, rej = build(sheet, watch, load_prices(a.prices), rules, load_approved(a.approved), judgment, load_hist(a.hist), load_consensus(a.consensus), load_daily_latest(a.daily))
    write(out, a.out, rules)
    us = [o for o in out if o['구분'] == 'US']
    po = [o for o in out if o['구분'] != 'US']
    c = collections.Counter(o['태그'] for o in us)
    print(f"■ 투자대기 US {len(us)}/{len(sheet)} + 가격전용 {len(po)} → {a.out}")
    print(f"   가격전용 최근종가 {sum(1 for o in po if o['최근종가'])}/{len(po)} (시세 없음: {' · '.join(o['티커'] for o in po if not o['최근종가']) or '없음'})")
    print('   태그 분포(US): ' + ' · '.join(f'{k} {v}' for k, v in c.most_common()))
    for o in out:
        print(f"   {o['구분']:3s} {o['티커']:6s} {o['투자점수']:4s} 사업질 {o['사업질'] or '—':5s} 낙폭 {o['52주낙폭%']:>6s} 50일 {o['50일선%']:>6s} 200일 {o['200일선%']:>6s} 내재 {o['내재가치여력%']:>6s} P/S백분위 {str(o['P/S백분위']):>5s} P/E백분위 {str(o['P/E백분위']):>5s}  {o['태그']}")


if __name__ == '__main__':
    main()
