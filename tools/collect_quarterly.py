# -*- coding: utf-8 -*-
"""분기 수집 — 코어 종목의 실적·기관 보유·내부자 거래를 Actions에서 API로 받아 온다 (2026-09-23 신설).

★ 왜 이 파일이 생겼나
  usstock.today의 종목 페이지를 보고 우리 카드에 없는 것을 골랐다. 그중 실적 서프라이즈 추이,
  기관 보유 변화, 내부자 거래는 **새 자료가 있어야** 나온다. 1단계(요약 줄·가격 위치·기간 성과·
  섹터 비교)는 이미 있는 값만으로 끝냈고, 이 파일부터가 자료를 새로 받는 구간이다.

★ 왜 collect_metrics.py와 같은 모양인가
  같은 문제를 이미 풀어 놨기 때문이다 — 키는 Secrets에만 두고, 첫 실행은 수집이 아니라 탐침이고,
  한도를 넘을 계획이면 **시작 전에 멈춘다.** 이 파일은 그 관용구를 그대로 따른다.
  특히 collect_metrics가 배운 두 가지를 그대로 가져왔다.
    · 카나리아가 죽으면 아무 판정도 하지 않는다 (전부 403일 때 「유료라서 없다」는 가장 틀리기 쉬운 답이다).
    · HTTP 402는 한도가 아니라 **종목 제한**이다 — 내일 다시 돌려도 달라지지 않는다.

★ 왜 명단이 22종목인가 (2026-09-23 사용자 결정)
  코어게이트 기준으로 잡되, 게이트가 「통과」인 것만 쓰면 명단이 분기마다 흔들린다 —
  게이트의 「대기」는 점수·등급은 넘었고 50일선 아래라는 **가격 조건만** 미달이기 때문이다.
  가격은 분기 사이에 오르내린다. 그래서 「미달·관찰(투기)·미채점·자료 대기」가 아닌 것을 전부 담는다.
  이 명단은 `--pick`이 시트에서 다시 만들고, 만들 때 쓴 시트의 해시와 날짜를 함께 적는다.

★ 하지 않는 것
  · 점수·판정을 만들지 않는다. 받아 온 값을 그대로 옮겨 적기만 한다.
  · 응답 모양이 예상과 다르면 추측해서 맞추지 않는다. 그 종목을 빈칸으로 두고 사유를 적는다.
  · 다른 층의 파일을 건드리지 않는다. 자기 폴더(ops/quarterly/)에만 쓴다.

★ 쓰는 법
    python3 tools/collect_quarterly.py --self-test
    python3 tools/collect_quarterly.py --pick --sheet ops/fundamentals/sheet_export.csv
    python3 tools/collect_quarterly.py --probe --ticker AAPL
    python3 tools/collect_quarterly.py --collect
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = 'https://financialmodelingprep.com'
SHEET = 'ops/fundamentals/sheet_export.csv'
OUT_DIR = 'ops/quarterly'
UNIVERSE = 'ops/quarterly/core_universe.csv'
DAILY_CAP = 250                 # FMP 무료 키 하루 한도 (collect_metrics.py와 같은 값)
QUARTERS = 8                    # 실적은 최근 8분기만 남긴다 — 카드가 보여 줄 수 있는 만큼
INSIDER_DAYS = 120              # 내부자 거래는 최근 넉 달만 본다

# ★ 담을 게이트 판정 — **허용 목록**이다. 빼는 목록이 아니다.
#   2026-09-23에 빼는 목록으로 짰다가 바로 물렸다. 레포에 있던 옛 시트에는 「시세 대기」라는
#   상태가 있었는데, 빼는 목록에 없으니 **조용히 명단에 들어왔다.** 처음 보는 낱말이 생길 때마다
#   명단이 늘어나는 구조는 틀렸다 — 모르는 것은 들어오지 않고, 대신 이름이 불려 나와야 한다.
GATE_INCLUDE = ('통과', '대기(50일선')
# 뜻을 아는 제외 상태. 여기에도 허용 목록에도 없는 낱말이 나오면 **사람에게 알린다.**
GATE_KNOWN_OUT = ('미달', '관찰(투기)', '미채점', '자료 대기', '시세 대기')

# ★ 카나리아 — 어느 요금제에서나 되는 엔드포인트. 이게 죽으면 판정을 하지 않는다.
CANARY = ('profile', '/stable/profile?symbol={t}', ['symbol', 'companyName'])

# 찔러 볼 후보. (이름, 경로 틀, 우리가 찾는 열들)
#   ★ 이 목록은 「있을 것이다」가 아니라 **「있는지 확인할 것이다」**의 목록이다.
#     symbol-positions-summary 경로만 문서에서 확인했고(2026-09-23), 나머지는 확인하지 못했다.
#     그래서 같은 자료를 노리는 후보를 둘씩 넣어 두고 **어느 쪽이 살아 있는지 탐침이 기록한다.**
CANDIDATES = [
    CANARY,
    ('earnings',        '/stable/earnings?symbol={t}',
     ['date', 'epsActual', 'epsEstimated', 'revenueActual', 'revenueEstimated']),
    ('earnings_surp',   '/stable/earnings-surprises?symbol={t}',
     ['date', 'actualEarningResult', 'estimatedEarning']),
    ('inst_positions',  '/stable/institutional-ownership/symbol-positions-summary?symbol={t}',
     ['investorsHolding', 'lastInvestorsHolding', 'totalInvested', 'ownershipPercent',
      'putCallRatio', 'date']),
    ('inst_ownership',  '/stable/institutional-ownership/symbol-ownership?symbol={t}',
     ['investorsHolding', 'ownershipPercent', 'date']),
    ('insider_search',  '/stable/insider-trading/search?symbol={t}',
     ['transactionDate', 'transactionType', 'securitiesTransacted', 'price', 'reportingName']),
    ('insider_stats',   '/stable/insider-trading/statistics?symbol={t}',
     ['year', 'quarter', 'purchases', 'sales', 'buySellRatio']),
]

# 한 블록을 만드는 데 쓸 후보들 — 앞의 것이 살아 있으면 그것을 쓴다.
BLOCKS = {
    '실적': ['earnings', 'earnings_surp'],
    '기관보유': ['inst_positions', 'inst_ownership'],
    '내부자': ['insider_search', 'insider_stats'],
}

STATUS_MEANING = {
    401: '키가 거부됨',
    402: '**이 종목이 무료 티어 밖** (호출 수 문제가 아니다 — 내일 다시 돌려도 같다)',
    403: '주소 계열이 맞지 않거나 권한 없음 (/api/v3·/api/v4는 2025-08-31 이후 키에 닫혔다)',
    429: '호출 한도 초과 (하루 250회)',
}

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(('  OK ' if good else '  NG ') + name + ('' if good else f'  ({a!r} vs {b!r})'))
    OK += good
    NG += (not good)


# ═══════════════════════════════════════════════ 받아오기
def fetch(url, key, timeout=30):
    """→ (status, payload|None, note). 예외를 밖으로 던지지 않는다 — 한 종목 때문에 멈추지 않는다."""
    sep = '&' if '?' in url else '?'
    req = urllib.request.Request(f'{url}{sep}apikey={key}',
                                 headers={'User-Agent': 'multica-quant-ops/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode('utf-8', 'replace')
            return r.status, json.loads(body) if body.strip() else None, ''
    except urllib.error.HTTPError as e:
        return e.code, None, e.reason or ''
    except Exception as e:                                     # noqa: BLE001
        return 0, None, f'{type(e).__name__}: {e}'


def rows_of(payload):
    """FMP는 대개 객체들의 배열을 준다. 분기 자료는 **여러 줄이 필요하다** — 첫 줄만 보지 않는다."""
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        return [payload]
    return []


def g(row, *names):
    """이름이 요금제·판마다 다르다. 있는 것을 쓰고, 없으면 None — 추측해서 만들지 않는다."""
    for n in names:
        if n in row and row[n] not in (None, ''):
            return row[n]
    return None


# ═══════════════════════════════════════════════ 명단 고르기
def pick(sheet_path):
    with open(sheet_path, encoding='utf-8-sig') as f:
        rs = list(csv.DictReader(f))
    h = hashlib.sha256(open(sheet_path, 'rb').read()).hexdigest()[:12]
    keep, unknown = [], {}
    for r in rs:
        gate = (r.get('코어게이트') or '').strip()
        head = gate.split('—')[0].strip()
        if not head.startswith(GATE_INCLUDE):
            if head and not head.startswith(GATE_KNOWN_OUT):
                unknown.setdefault(head, []).append(r['티커'])
            continue
        keep.append({
            'ticker': r['티커'], 'name': r['종목명'], 'sector': r['섹터'],
            'gate': head, 'gate_full': gate, 'score': r['투자점수'],
            'attractiveness': r['매력도'], 'health': r['건전성등급'],
            'core_state': r['코어상태'], 'picked_on': dt.date.today().isoformat(),
            'source': os.path.basename(sheet_path), 'source_sha': h,
        })
    return keep, h, len(rs), unknown


# ═══════════════════════════════════════════════ 탐침
def probe(key, ticker):
    report = dict(probed_on=dt.date.today().isoformat(), ticker=ticker, endpoints=[])
    for name, tmpl, wanted in CANDIDATES:
        status, payload, note = fetch(BASE + tmpl.format(t=ticker), key)
        rs = rows_of(payload)
        e = dict(name=name, path=tmpl, http=status, note=note, usable=bool(rs), n_rows=len(rs),
                 fields_present=[], fields_missing=list(wanted), sample={})
        if rs:
            r0 = rs[0]
            e['fields_present'] = [c for c in wanted if c in r0]
            e['fields_missing'] = [c for c in wanted if c not in r0]
            e['sample'] = {c: r0[c] for c in e['fields_present']}
            e['all_fields'] = sorted(r0)[:60]
        report['endpoints'].append(e)
        time.sleep(0.3)
    return report


def probe_verdict(report):
    """블록마다 「어느 경로로 받을 수 있는가」를 적는다. 카나리아가 죽었으면 아무 판정도 하지 않는다."""
    by = {e['name']: e for e in report['endpoints']}
    can = by.get(CANARY[0])
    if can is not None and not can['usable']:
        return {'판정불가': (
            f"카나리아({CANARY[0]})도 HTTP {can['http']}입니다. 요금제 문제가 아니라 "
            "**키가 아직 안 살았거나 주소 계열이 맞지 않는** 것입니다 — 이 도구는 /stable/ 을 씁니다.")}
    out = {}
    for block, names in BLOCKS.items():
        live = [n for n in names if by.get(n, {}).get('usable')]
        if live:
            e = by[live[0]]
            out[block] = (f"{live[0]} 로 받을 수 있음 (HTTP {e['http']} · {e['n_rows']}줄 · "
                          f"열 {len(e['fields_present'])}/{len(e['fields_present']) + len(e['fields_missing'])})")
        else:
            codes = {n: by.get(n, {}).get('http') for n in names}
            out[block] = f"받을 수 없음 — {codes}. " + STATUS_MEANING.get(
                next((c for c in codes.values() if c in STATUS_MEANING), 0), '사유는 탐침 파일 참고')
    return out


# ═══════════════════════════════════════════════ 수집
def plan_calls(tickers, blocks):
    return len(tickers) * len(blocks)


def collect(key, universe, use_for):
    """use_for: {블록: 엔드포인트 이름} — 탐침이 살아 있다고 한 것만 넘어온다."""
    tmpl = {n: p for n, p, _ in CANDIDATES}
    earn, own, ins, notes = [], [], [], []
    today = dt.date.today().isoformat()
    cut = (dt.date.today() - dt.timedelta(days=INSIDER_DAYS)).isoformat()

    for t in universe:
        for block, name in use_for.items():
            status, payload, note = fetch(BASE + tmpl[name].format(t=t), key)
            rs = rows_of(payload)
            if not rs:
                notes.append({'ticker': t, 'block': block, 'endpoint': name,
                              'http': status, 'note': note or STATUS_MEANING.get(status, '')})
                time.sleep(0.25)
                continue

            if block == '실적':
                for r in rs[:QUARTERS]:
                    a = g(r, 'epsActual', 'actualEarningResult')
                    e = g(r, 'epsEstimated', 'estimatedEarning')
                    earn.append({
                        'ticker': t, 'fiscal_date': g(r, 'date', 'fiscalDateEnding'),
                        'eps_actual': a, 'eps_est': e,
                        'surprise_pct': (round((a - e) / abs(e) * 100, 1)
                                         if isinstance(a, (int, float)) and isinstance(e, (int, float)) and e
                                         else ''),
                        'rev_actual': g(r, 'revenueActual'), 'rev_est': g(r, 'revenueEstimated'),
                        'endpoint': name, 'fetched_on': today})
            elif block == '기관보유':
                r = rs[0]
                own.append({
                    'ticker': t, 'as_of': g(r, 'date'),
                    'investors': g(r, 'investorsHolding'),
                    'investors_prev': g(r, 'lastInvestorsHolding'),
                    'ownership_pct': g(r, 'ownershipPercent'),
                    'total_invested': g(r, 'totalInvested'),
                    'put_call': g(r, 'putCallRatio'),
                    'endpoint': name, 'fetched_on': today})
            else:
                kept = [r for r in rs if (g(r, 'transactionDate', 'filingDate') or '') >= cut]
                buys = sum(1 for r in kept if str(g(r, 'transactionType', 'acquisitionOrDisposition') or '')
                           .upper().startswith(('P', 'A')))
                sells = sum(1 for r in kept if str(g(r, 'transactionType', 'acquisitionOrDisposition') or '')
                            .upper().startswith(('S', 'D')))
                ins.append({
                    'ticker': t, 'window_from': cut, 'n_tx': len(kept),
                    'n_buy': buys, 'n_sell': sells,
                    'last_date': max((g(r, 'transactionDate', 'filingDate') or '') for r in kept) if kept else '',
                    'endpoint': name, 'fetched_on': today})
            time.sleep(0.25)
    return earn, own, ins, notes


def write_csv(path, rows, cols):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


# ═══════════════════════════════════════════════ 자체검사 (망 없이)
def self_test():
    print('자체검사 — 망을 타지 않고 모양과 한도만 본다\n')
    chk('배열에서 여러 줄을 꺼낸다 (분기 자료는 첫 줄만으로 안 된다)',
        len(rows_of([{'a': 1}, {'a': 2}])), 2)
    chk('객체 하나도 한 줄로 받는다', rows_of({'a': 1}), [{'a': 1}])
    chk('빈 배열은 없는 것으로 본다', rows_of([]), [])
    chk('문자열 응답은 없는 것으로 본다', rows_of('오류'), [])
    chk('이름이 다르면 있는 쪽을 쓴다', g({'actualEarningResult': 1.2}, 'epsActual', 'actualEarningResult'), 1.2)
    chk('둘 다 없으면 만들어 내지 않는다', g({}, 'epsActual', 'actualEarningResult'), None)
    chk('빈 문자열은 값으로 치지 않는다', g({'epsActual': ''}, 'epsActual'), None)

    dead = dict(probed_on='x', ticker='T', endpoints=[
        dict(name=CANARY[0], http=403, usable=False, n_rows=0, fields_present=[], fields_missing=[]),
        dict(name='earnings', http=403, usable=False, n_rows=0, fields_present=[], fields_missing=[])])
    chk('카나리아가 죽으면 블록 판정을 하지 않는다', '실적' in probe_verdict(dead), False)
    chk('대신 키·주소 문제일 수 있다고 적는다', '판정불가' in probe_verdict(dead), True)

    alive = dict(probed_on='x', ticker='T', endpoints=[
        dict(name=CANARY[0], http=200, usable=True, n_rows=1, fields_present=['symbol'], fields_missing=[]),
        dict(name='earnings', http=200, usable=True, n_rows=8,
             fields_present=['date', 'epsActual'], fields_missing=['revenueActual']),
        dict(name='earnings_surp', http=402, usable=False, n_rows=0, fields_present=[], fields_missing=[]),
        dict(name='inst_positions', http=402, usable=False, n_rows=0, fields_present=[], fields_missing=[]),
        dict(name='inst_ownership', http=402, usable=False, n_rows=0, fields_present=[], fields_missing=[]),
        dict(name='insider_search', http=200, usable=True, n_rows=3,
             fields_present=['transactionDate'], fields_missing=[]),
        dict(name='insider_stats', http=403, usable=False, n_rows=0, fields_present=[], fields_missing=[])])
    v = probe_verdict(alive)
    chk('앞선 후보가 살아 있으면 그것을 쓴다고 적는다', v['실적'].startswith('earnings 로'), True)
    chk('둘 다 죽은 블록은 받을 수 없다고 적는다', v['기관보유'].startswith('받을 수 없음'), True)
    chk('402는 종목 제한이라고 읽는다', '무료 티어 밖' in v['기관보유'], True)
    chk('뒤 후보만 살아 있어도 찾아낸다',
        probe_verdict(alive)['내부자'].startswith('insider_search 로'), True)

    # ★ 허용 목록이 맞는지 — 옛 시트의 「시세 대기」가 조용히 들어온 사고(2026-09-23)를 막는 검사
    import tempfile
    with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False, encoding='utf-8', newline='') as tf:
        w = csv.DictWriter(tf, fieldnames=['티커', '종목명', '섹터', '코어게이트', '투자점수',
                                           '매력도', '건전성등급', '코어상태'])
        w.writeheader()
        for t, gate in [('AAA', '통과'), ('BBB', '대기(50일선 아래) — -4.6%'), ('CCC', '미달 — 점수'),
                        ('DDD', '관찰(투기) — 판정'), ('EEE', '시세 대기'), ('FFF', '새로운상태 — ?')]:
            w.writerow({'티커': t, '종목명': t, '섹터': '', '코어게이트': gate, '투자점수': '7',
                        '매력도': 'A', '건전성등급': 'A', '코어상태': ''})
        tmp = tf.name
    keep, _, n, unk = pick(tmp)
    os.unlink(tmp)
    chk('통과와 대기(50일선)만 담는다', sorted(r['ticker'] for r in keep), ['AAA', 'BBB'])
    chk('미달·투기·시세 대기는 담지 않는다',
        sorted(set('CDE') & {r['ticker'][0] for r in keep}), [])
    chk('처음 보는 상태는 담지 않고 이름을 불러 낸다', list(unk), ['새로운상태'])
    chk('처음 보는 상태의 종목을 짚어 준다', unk.get('새로운상태'), ['FFF'])
    chk('22종목 × 3블록 = 66회로 한도 안이다',
        (plan_calls(['x'] * 22, BLOCKS), plan_calls(['x'] * 22, BLOCKS) <= DAILY_CAP), (66, True))
    chk('69종목 × 3블록도 한도 안이다 (명단이 늘어도 한 번에 된다)',
        plan_calls(['x'] * 69, BLOCKS) <= DAILY_CAP, True)
    chk('후보가 legacy(/api/v3·/api/v4)를 쓰지 않는다',
        [n for n, p, _ in CANDIDATES if '/api/v' in p], [])
    chk('카나리아가 후보 맨 앞에 있다', CANDIDATES[0][0], CANARY[0])
    chk('402와 429를 다르게 읽는다',
        ('무료 티어 밖' in STATUS_MEANING[402], '한도 초과' in STATUS_MEANING[429]), (True, True))
    print('\n' + '=' * 58)
    print(f'  OK {OK} · NG {NG}')
    return 1 if NG else 0


# ═══════════════════════════════════════════════
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sheet', default=SHEET)
    ap.add_argument('--universe', default=UNIVERSE)
    ap.add_argument('--out-dir', default=OUT_DIR)
    ap.add_argument('--ticker', default='AAPL', help='--probe 에 쓸 종목')
    ap.add_argument('--blocks', default='실적,기관보유,내부자')
    ap.add_argument('--pick', action='store_true')
    ap.add_argument('--probe', action='store_true')
    ap.add_argument('--collect', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    os.makedirs(a.out_dir, exist_ok=True)

    if a.pick:
        keep, h, n, unknown = pick(a.sheet)
        cols = ['ticker', 'name', 'sector', 'gate', 'gate_full', 'score', 'attractiveness',
                'health', 'core_state', 'picked_on', 'source', 'source_sha']
        write_csv(a.universe, keep, cols)
        from collections import Counter
        print(f'① 명단 — 시트 {n}종목 중 {len(keep)}종목 (시트 {os.path.basename(a.sheet)} · sha {h})')
        print(f'     게이트 분포: {dict(Counter(r["gate"] for r in keep))}')
        print(f'     {" ".join(r["ticker"] for r in keep)}')
        if unknown:
            print('\n     ⚠ 처음 보는 게이트 상태 — 뜻을 모르므로 명단에 넣지 않았습니다:')
            for k, v in unknown.items():
                print(f'       「{k}」 {len(v)}종목: {" ".join(v)}')
            print('       담아야 할 상태라면 GATE_INCLUDE에, 아니면 GATE_KNOWN_OUT에 적어 주십시오.')
        print('\n② 검사')
        chk('명단이 허용 목록으로만 채워졌다',
            [r['ticker'] for r in keep if not r['gate'].startswith(GATE_INCLUDE)], [])
        chk('처음 보는 게이트 상태가 없다 (있으면 위에 이름이 찍힌다)', sorted(unknown), [])
        chk('종목이 중복되지 않는다', len({r['ticker'] for r in keep}), len(keep))
        chk('한 번에 받을 수 있는 크기다', plan_calls(keep, BLOCKS) <= DAILY_CAP, True)
        print(f'\n  OK {OK} · NG {NG}\n  저장: {a.universe}')
        return 1 if NG else 0

    key = os.environ.get('FMP_API_KEY', '').strip()
    if not key:
        print('  ⚠ FMP_API_KEY 가 없습니다. 이 값은 GitHub Secrets에만 둡니다 —')
        print('     프롬프트·지시문·시트에 적지 않습니다.')
        return 2

    if a.probe:
        print(f'① 탐침 — {a.ticker} 한 종목으로 후보 {len(CANDIDATES)}개를 찔러 봅니다')
        rep = probe(key, a.ticker)
        for e in rep['endpoints']:
            print(f"     {'○' if e['usable'] else '✕'} {e['name']:<15} HTTP {e['http']:<4} "
                  f"{e['n_rows']}줄  열 {len(e['fields_present'])}/"
                  f"{len(e['fields_present']) + len(e['fields_missing'])}"
                  + (f"  {e['note']}" if e['note'] else ''))
            if e['sample']:
                print(f"         표본 {e['sample']}")
        rep['verdict'] = probe_verdict(rep)
        print('\n② 블록마다 받을 수 있는가')
        for k, v in rep['verdict'].items():
            print(f'     · {k}: {v}')
        p = os.path.join(a.out_dir, f"probe_{dt.date.today().strftime('%Y%m%d')}.json")
        json.dump(rep, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(f'\n     기록: {p}')
        print('     ※ 이 파일이 「무엇이 무료 티어에 있는가」의 근거입니다. 지우지 마십시오.')
        return 0

    if a.collect:
        if not os.path.exists(a.universe):
            print(f'  ⚠ 명단이 없습니다 — 먼저 --pick 을 돌리십시오 ({a.universe})')
            return 2
        uni = [r['ticker'] for r in csv.DictReader(open(a.universe, encoding='utf-8-sig'))]
        want = [b.strip() for b in a.blocks.split(',') if b.strip()]
        unknown = [b for b in want if b not in BLOCKS]
        if unknown:
            print(f'  ⚠ 모르는 블록: {unknown} (아는 것: {list(BLOCKS)})')
            return 2

        # 탐침 결과가 있으면 그것이 정한다 — 없으면 후보 첫 번째로 한 번 해 보고 사유를 남긴다.
        probes = sorted(f for f in os.listdir(a.out_dir) if f.startswith('probe_'))
        use_for, basis = {}, '탐침 없음 — 후보 첫 번째로 시도'
        if probes:
            rep = json.load(open(os.path.join(a.out_dir, probes[-1]), encoding='utf-8'))
            by = {e['name']: e for e in rep['endpoints']}
            basis = f'탐침 {probes[-1]}'
            for b in want:
                live = [n for n in BLOCKS[b] if by.get(n, {}).get('usable')]
                if live:
                    use_for[b] = live[0]
        else:
            use_for = {b: BLOCKS[b][0] for b in want}
        skipped = [b for b in want if b not in use_for]

        need = plan_calls(uni, use_for)
        print(f'① 계획 — {len(uni)}종목 × 블록 {len(use_for)}개 = {need}회 / 한도 {DAILY_CAP}회 ({basis})')
        if skipped:
            print(f'     건너뜀: {skipped} — 탐침에서 받을 수 없다고 나온 블록입니다. 빈칸으로 둡니다.')
        if not use_for:
            print('  ⚠ 받을 수 있는 블록이 없습니다. 먼저 --probe 로 무엇이 되는지 확인하십시오.')
            return 2
        if need > DAILY_CAP:
            print('  ⚠ 한도를 넘습니다. **시작하지 않습니다** — 절반만 긁힌 파일이 가장 나쁩니다.')
            return 2

        earn, own, ins, notes = collect(key, uni, use_for)
        print(f'\n② 받음 — 실적 {len({r["ticker"] for r in earn})}종목 {len(earn)}분기 · '
              f'기관보유 {len(own)}종목 · 내부자 {len(ins)}종목 · 사유 {len(notes)}건')

        _402 = {n['ticker'] for n in notes if n['http'] == 402}
        if _402:
            print(f'\n     ⚠ HTTP 402 {len(_402)}종목 — {STATUS_MEANING[402]}')
            print(f"       {' '.join(sorted(_402))}")

        print('\n③ 검사')
        chk('명단 밖 종목이 섞이지 않았다',
            sorted({r['ticker'] for r in earn + own + ins} - set(uni)), [])
        chk('실적에 같은 분기가 두 번 들어가지 않았다',
            len({(r['ticker'], r['fiscal_date']) for r in earn}), len(earn))
        chk('한 종목이 남기는 분기가 8개를 넘지 않는다',
            max([sum(1 for r in earn if r['ticker'] == t) for t in {r['ticker'] for r in earn}] or [0]) <= QUARTERS,
            True)
        chk('값이 하나도 없는 종목에는 사유가 붙어 있다',
            sorted({t for t in uni
                    if t not in {r['ticker'] for r in earn + own + ins}
                    and t not in {n['ticker'] for n in notes}}), [])
        chk('서프라이즈는 실적과 추정이 둘 다 있을 때만 적힌다',
            [r['ticker'] for r in earn if r['surprise_pct'] != '' and not (r['eps_actual'] and r['eps_est'])], [])

        write_csv(os.path.join(a.out_dir, 'earnings.csv'), earn,
                  ['ticker', 'fiscal_date', 'eps_actual', 'eps_est', 'surprise_pct',
                   'rev_actual', 'rev_est', 'endpoint', 'fetched_on'])
        write_csv(os.path.join(a.out_dir, 'ownership.csv'), own,
                  ['ticker', 'as_of', 'investors', 'investors_prev', 'ownership_pct',
                   'total_invested', 'put_call', 'endpoint', 'fetched_on'])
        write_csv(os.path.join(a.out_dir, 'insider.csv'), ins,
                  ['ticker', 'window_from', 'n_tx', 'n_buy', 'n_sell', 'last_date',
                   'endpoint', 'fetched_on'])
        write_csv(os.path.join(a.out_dir, 'notes.csv'), notes,
                  ['ticker', 'block', 'endpoint', 'http', 'note'])
        print(f'\n  OK {OK} · NG {NG}')
        print(f'  저장: {a.out_dir}/earnings.csv · ownership.csv · insider.csv · notes.csv')
        print('  ※ 이 값은 아직 어떤 층도 읽지 않습니다 — 화면에 붙이는 것은 다음 단계입니다.')
        return 1 if NG else 0

    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
