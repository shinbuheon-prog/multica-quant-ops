# -*- coding: utf-8 -*-
"""SEC 접수번호별 원시 팩트 수집 — 1b층(vintage)의 잃어버린 원천을 다시 만든다.

★ 왜 필요한가 (2026-09-18)
  1b층은 「같은 분기 값이 나중에 바뀌었는가」를 본다. 그러려면 한 (종목·항목·기간)에 대해
  **접수번호마다 다른 값**이 있어야 한다. 그 원시 저장소(약 2,181행)가 컨테이너와 함께
  사라졌고, 살아남은 `panel_merged.csv`는 (종목·기간·유형)마다 한 행뿐이라 vintage가 없다.
  화면에 박혀 있던 증거 23행은 따로 동결해 뒀지만(tools/rebuild_vintage.py) **자라지 않는다.**

  다시 받아 올 수는 있다. SEC `companyfacts` API는 한 종목의 모든 XBRL 값을
  **접수번호(accn)·양식(form)·접수일(filed)과 함께** 돌려준다 — 바로 그 모양이다.
  공시일 레지스트리(tools/collect_filings.py)와 같은 길이고, 같은 이유로 여기서만 받는다:
  data.sec.gov가 Cowork 컨테이너와 데스크톱 작업공간 양쪽에서 프록시 403으로 막혀 있다.

★ 지어내지 않는 것
  · 태그를 추측하지 않는다. 아래 CONCEPTS에 적힌 태그만 읽고, 어느 태그에서 왔는지 행에 남긴다.
    (표준 매출 태그가 안 통하는 종목이 많다는 건 이미 실측돼 있다 — MRK·COIN·PLUG는
     Revenues, RMBS는 …IncludingAssessedTax, NEE는 RegulatedAndUnregulatedOperatingRevenue.)
  · 단위를 환산하지 않는다. unit을 그대로 싣는다(USD · USD/shares 등).
  · 한 종목이 실패하면 그 사실을 세고 넘어간다. 실패를 0으로 채우지 않는다.

★ 쓰는 법
      python3 tools/collect_facts.py --self-test     # 네트워크 없이 검증
      python3 tools/collect_facts.py --limit 3 --dry-run
      python3 tools/collect_facts.py                 # 전 종목 → ops/facts/facts.csv
"""
import argparse
import csv
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
# ★ 레포 안의 유니버스 사본을 읽는다. `fundamentals_pipeline/pipeline/out/`은 **컨테이너에서만**
#   만들어지는 산출물 자리라 레포에 없다 — 형제 도구(collect_filings.py)와 같은 파일을 본다.
#   2026-09-18 첫 Actions 실행이 여기서 바로 넘어졌다(FileNotFoundError, 8초 만에 종료).
UNIVERSE = 'ops/fundamentals/universe.csv'
OUT_DIR = os.path.join(REPO, 'ops', 'facts')
OUT_CSV = os.path.join(OUT_DIR, 'facts.csv')
UA = "multica-quant-ops xbrl fact vintages (shin.buheon@classmethod.jp)"
SLEEP = 0.15          # SEC 권고 10req/s 아래로 넉넉히

# 내부 짧은 이름 → us-gaap 태그 후보(우선순위 순). 살아남은 vintage 스냅샷이 쓰던 이름 그대로다.
CONCEPTS = {
    'REV': ['Revenues',
            'RevenueFromContractWithCustomerExcludingAssessedTax',
            'RevenueFromContractWithCustomerIncludingAssessedTax',
            'RegulatedAndUnregulatedOperatingRevenue'],
    'OI':  ['OperatingIncomeLoss'],
    'NI':  ['NetIncomeLoss'],
    'EPS': ['EarningsPerShareDiluted'],
    'OCF': ['NetCashProvidedByUsedInOperatingActivities',
            'NetCashProvidedByUsedInOperatingActivitiesContinuingOperations'],
    'EQ':  ['StockholdersEquity',
            'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'],
    'ASSETS': ['Assets'],
    'GW':  ['Goodwill'],
    # ★ 2026-09-18 추가 — 재무비율을 벤더에서 사 오지 않고 **원문에서 계산**하기 위한 항목들.
    #   FMP 무료가 69종목 중 13개만 덮는다는 것이 실측으로 드러났고(HTTP 402는 호출 한도가
    #   아니라 종목 제한이다), 벤더 값은 공식이 우리 루브릭과 같은지 어차피 대조해야 한다
    #   (AAPL 이자보상배율이 0으로 온 것이 그 증거다). 원문에서 계산하면 둘 다 없다.
    #   태그는 여러 개를 적어 두되 **섞지 않는다** — 항목마다 가장 최근까지 오는 태그 하나만 쓴다.
    'CA':   ['AssetsCurrent'],                      # 유동자산 → 유동비율·운전자본
    'CL':   ['LiabilitiesCurrent'],                 # 유동부채 → 유동비율·운전자본
    'LIAB': ['Liabilities'],                        # 총부채 → 부채자본비율·Altman X4
    'LTD':  ['LongTermDebtNoncurrent',
             'LongTermDebt',
             'LongTermDebtAndCapitalLeaseObligations'],   # 장기차입금 → Piotroski 5번
    'INT':  ['InterestExpense',
             'InterestExpenseNonoperating',
             'InterestIncomeExpenseNet',
             'InterestExpenseDebt'],                # 이자비용 → 이자보상배율
    'RE':   ['RetainedEarningsAccumulatedDeficit'],  # 이익잉여금 → Altman X2
    'GP':   ['GrossProfit'],                        # 매출총이익 → Piotroski 8번
    'SH':   ['WeightedAverageNumberOfDilutedSharesOutstanding',
             'WeightedAverageNumberOfSharesOutstandingBasic'],  # 희석주식수 → Piotroski 7번
    # ★ 2026-09-26 A7 추가 — 킬기준 규칙(kill_rules.json)이 FCF·CAPEX/매출·현금 조건을 판정하려면 필요하다.
    #   없으면 kill_check.py가 「판정불가 — 재료 없음」으로 정직하게 비운다(0으로 안 채운다).
    'CAPEX': ['PaymentsToAcquirePropertyPlantAndEquipment',
              'PaymentsToAcquireProductiveAssets'],          # 설비투자 → FCF = OCF − CAPEX · CAPEX/매출
    'CASH':  ['CashAndCashEquivalentsAtCarryingValue',
              'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents'],  # 현금 → 존속 여력 규칙
}
HEADER = ['ticker', 'concept', 'tag', 'unit', 'start', 'end', 'val',
          'accn', 'form', 'filed', 'fy', 'fp']


def decode_body(raw, content_encoding=None):
    """gzip이면 풀고 UTF-8로 읽는다.

    ★ 공시일 레지스트리를 만들 때 여기서 한 번 당했다 — Accept-Encoding: gzip을 보내면
      urllib이 자동으로 풀어 주지 않아 UnicodeDecodeError(byte 0x8b)가 난다."""
    if (content_encoding or '').lower() == 'gzip' or raw[:2] == b'\x1f\x8b':
        raw = gzip.decompress(raw)
    return raw.decode('utf-8')


def _get_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA,
                                               'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(decode_body(r.read(), r.headers.get('Content-Encoding')))


def sec_fetcher(cik10):
    return _get_json(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json')


def zero_row_reason(doc):
    """행이 0개일 때 왜 0개인지 한 줄로 적는다. 0행은 실패가 아니라서 이 줄이 없으면 로그에 안 남는다.

    ★ CCJ(캐나다 발행인)가 이렇게 조용히 빠졌다 — `us-gaap` 노드가 없으면 rows_from_facts가 빈 목록을
      돌려주고, 뒤 단계(derive·health)는 facts에 있는 종목만 돌아 아무 데도 경고가 안 남았다.
      IFRS 발행인이면 `ifrs-full` 노드가 있을 것이라는 것은 아직 추정이다 — 그래서 있는 노드 이름만 적는다.
    """
    nodes = sorted((doc.get('facts') or {}).keys())
    if not nodes:
        return 'facts 노드 없음'
    if 'us-gaap' not in nodes:
        return 'us-gaap 노드 없음 · 있는 노드: ' + ', '.join(nodes)
    return 'us-gaap은 있으나 CONCEPTS 태그에 걸린 값이 없음'


def rows_from_facts(ticker, doc):
    """companyfacts 문서 → 우리가 쓰는 항목만 (접수번호까지 그대로) 뽑는다.

    한 항목(concept)에 여러 태그 후보가 있으면 **기간말이 가장 최근까지 오는 태그** 하나만
    쓴다. 둘을 섞으면 같은 분기가 두 계보로 갈려 가짜 리스테이트먼트가 되므로 섞지는 않는다.

    ★ 2026-09-18 실데이터에서 고쳤다 — 처음엔 「값이 들어 있는 **첫** 태그」를 썼다.
      AVGO가 그 규칙에 걸렸다: `Revenues`에 2019년까지의 옛 값이 19행 남아 있어서 그걸
      집어 들고, 2026년까지 살아 있는 `RevenueFromContractWithCustomerExcludingAssessedTax`를
      보지 않았다. 결과로 AVGO는 최근 분기가 하나도 없어 재무 패널 보강에서 통째로 빠졌다.
      대시보드가 「표준 매출 태그가 통하는 종목이 25개 중 15개로 오히려 소수」라고 적어 둔
      그 함정이다. 태그 목록 순서에 기대지 않고 **데이터가 어디까지 살아 있는지**로 고른다.
    """
    gaap = ((doc.get('facts') or {}).get('us-gaap') or {})
    out = []
    for concept, tags in CONCEPTS.items():
        best = None                # (가장 늦은 기간말, 행 수, 태그, 행들)
        for tag in tags:
            node = gaap.get(tag)
            if not node:
                continue
            got = []
            for unit, items in (node.get('units') or {}).items():
                for it in items:
                    if it.get('val') is None or not it.get('accn'):
                        continue
                    got.append(dict(ticker=ticker, concept=concept, tag=tag, unit=unit,
                                    start=it.get('start', '') or '', end=it.get('end', '') or '',
                                    val=it['val'], accn=it['accn'], form=it.get('form', '') or '',
                                    filed=it.get('filed', '') or '', fy=it.get('fy', '') or '',
                                    fp=it.get('fp', '') or ''))
            if not got:
                continue
            cand = (max(r['end'] for r in got), len(got), tag, got)
            if best is None or cand[:2] > best[:2]:
                best = cand
        if best:
            out.extend(best[3])    # 한 항목에 한 태그 — 계보를 섞지 않는다
    return out


def dedupe(rows):
    """(종목·항목·start·end·accn·unit)이 같으면 한 행. 정렬은 접수일 순."""
    seen, out = set(), []
    for r in rows:
        k = (r['ticker'], r['concept'], r['start'], r['end'], r['accn'], r['unit'])
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    out.sort(key=lambda r: (r['ticker'], r['concept'], r['end'], r['start'], r['filed'], r['accn']))
    return out


def load_universe(path):
    pairs = []
    with open(path, encoding='utf-8-sig') as fo:
        for r in csv.DictReader(fo):
            cik = (r.get('cik') or '').strip()
            if cik:
                pairs.append((r['ticker'].strip(), cik.zfill(10)))
    return pairs


# ═════════════════════════════ 자체 검사 — 네트워크 없이 돈다
def _self_test():
    ok = ng = 0

    def chk(name, a, b):
        nonlocal ok, ng
        good = a == b
        print(('  OK ' if good else '  NG ') + name + ('' if good else f'  ({a!r} vs {b!r})'))
        ok += good
        ng += not good

    doc = {'facts': {'us-gaap': {
        'Assets': {'units': {'USD': [
            dict(start=None, end='2026-01-31', val=5453636000, accn='0001-26-025979',
                 form='10-Q', filed='2026-03-11', fy=2026, fp='Q3'),
            dict(start=None, end='2026-01-31', val=5364234000, accn='0001-26-076141',
                 form='10-Q/A', filed='2026-06-22', fy=2026, fp='Q3'),
            dict(start=None, end='2026-01-31', val=5364234000, accn='0001-26-076141',
                 form='10-Q/A', filed='2026-06-22', fy=2026, fp='Q3'),   # 같은 행 중복
            dict(start=None, end='2026-01-31', val=None, accn='0001-26-999999',
                 form='10-Q', filed='2026-07-01', fy=2026, fp='Q3'),     # 값 없음
        ]}},
        # ★ AVGO 함정 재현 — 목록의 첫 태그(Revenues)에 **옛 값만** 남아 있고,
        #   두 번째 태그가 최근까지 살아 있다. 첫 태그를 집으면 최근 분기를 통째로 놓친다.
        'Revenues': {'units': {'USD': [
            dict(start='2019-05-06', end='2019-08-04', val=100, accn='A', form='10-Q',
                 filed='2019-09-12', fy=2019, fp='Q3')]}},
        'RevenueFromContractWithCustomerExcludingAssessedTax': {'units': {'USD': [
            dict(start='2025-11-01', end='2026-01-31', val=999, accn='B', form='10-Q',
                 filed='2026-03-11', fy=2026, fp='Q3')]}},
    }}}
    rows = dedupe(rows_from_facts('AVAV', doc))
    chk('값 없는 항목은 버린다', [r for r in rows if r['val'] is None], [])
    chk('같은 (항목·기간·접수번호)는 한 행', len([r for r in rows if r['concept'] == 'ASSETS']), 2)
    chk('접수번호가 살아 있다',
        sorted(r['accn'] for r in rows if r['concept'] == 'ASSETS'),
        ['0001-26-025979', '0001-26-076141'])
    chk('같은 분기가 두 값을 갖는다 (리스테이트먼트의 전제)',
        sorted(r['val'] for r in rows if r['concept'] == 'ASSETS'), [5364234000, 5453636000])
    chk('양식이 보존된다 (10-Q/A를 수정신고로 가릴 수 있다)',
        sorted(r['form'] for r in rows if r['concept'] == 'ASSETS'), ['10-Q', '10-Q/A'])
    chk('매출은 태그 하나만 쓴다 (두 계보를 섞지 않는다)',
        len({r['tag'] for r in rows if r['concept'] == 'REV'}), 1)
    chk('재무비율 계산에 필요한 항목이 전부 수집 대상이다 (벤더 대신 원문에서 계산한다)',
        sorted(c for c in ('CA', 'CL', 'LIAB', 'INT', 'RE', 'GP', 'LTD', 'SH')
               if c not in CONCEPTS), [])
    chk('한 항목에 태그를 여러 개 적어 두되 섞지 않는다는 규칙은 그대로다',
        all(isinstance(v, list) and v for v in CONCEPTS.values()), True)
    chk('옛 태그에 값이 남아 있어도 최근까지 오는 태그를 고른다 (AVGO 함정)',
        sorted({r['tag'] for r in rows if r['concept'] == 'REV'}),
        ['RevenueFromContractWithCustomerExcludingAssessedTax'])
    chk('그래서 매출 값이 새 계보의 것이다', [r['val'] for r in rows if r['concept'] == 'REV'], [999])
    chk('없는 항목은 행을 만들지 않는다', [r for r in rows if r['concept'] == 'OCF'], [])
    chk('gzip 본문을 푼다', decode_body(gzip.compress('{"a":1}'.encode())), '{"a":1}')
    chk('안 눌린 본문도 그대로 읽는다', decode_body(b'{"a":1}'), '{"a":1}')
    chk('빈 문서는 빈 결과', rows_from_facts('X', {}), [])
    ifrs = {'facts': {'ifrs-full': {'Assets': {'units': {'CAD': []}}}}}
    chk('us-gaap 없이 ifrs-full만 있으면 0행이고 이유에 노드 이름이 나온다',
        (rows_from_facts('CCJ', ifrs), zero_row_reason(ifrs)),
        ([], 'us-gaap 노드 없음 · 있는 노드: ifrs-full'))
    chk('facts가 통째로 없어도 이유를 적는다', zero_row_reason({}), 'facts 노드 없음')
    chk('us-gaap은 있는데 태그가 안 걸리면 그렇게 적는다',
        zero_row_reason({'facts': {'us-gaap': {'Foo': {}}}}),
        'us-gaap은 있으나 CONCEPTS 태그에 걸린 값이 없음')
    chk('헤더에 접수번호·양식·접수일이 있다',
        [c for c in ('accn', 'form', 'filed') if c not in HEADER], [])
    print(f'\n  OK {ok} · NG {ng}')
    return 1 if ng else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--limit', type=int, default=0, help='앞에서 N종목만 (연기 시험용)')
    ap.add_argument('--dry-run', action='store_true', help='파일을 쓰지 않는다')
    ap.add_argument('--universe', default=UNIVERSE)
    ap.add_argument('--out', default=OUT_CSV)
    a = ap.parse_args(argv)

    if a.self_test:
        return _self_test()

    if not os.path.exists(a.universe):
        print(f'유니버스 파일이 없습니다 — {a.universe}')
        print('레포 기준 상대경로입니다. 레포 루트에서 돌리고 있는지 확인하십시오.')
        return 1
    pairs = load_universe(a.universe)
    if a.limit:
        pairs = pairs[:a.limit]
    print(f'대상 {len(pairs)}종목 (universe.csv의 cik 기준)\n')

    all_rows, failed, zero = [], [], []
    for i, (ticker, cik10) in enumerate(pairs, 1):
        try:
            doc = sec_fetcher(cik10)
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError, OSError) as e:
            failed.append((ticker, f'{type(e).__name__}: {e}'))
            print(f'  [{i}/{len(pairs)}] {ticker:<6} 실패 — {type(e).__name__}')
            continue
        rows = dedupe(rows_from_facts(ticker, doc))
        n_multi = len({(r['concept'], r['start'], r['end']) for r in rows
                       if sum(1 for x in rows if (x['concept'], x['start'], x['end'])
                              == (r['concept'], r['start'], r['end'])) > 1})
        all_rows.extend(rows)
        print(f'  [{i}/{len(pairs)}] {ticker:<6} {len(rows):>5}행 · 재공시된 (항목·기간) {n_multi}')
        if not rows:
            reason = zero_row_reason(doc)
            zero.append(ticker)
            print(f'  ⚠ {ticker} 0행 — {reason}')
        time.sleep(SLEEP)

    all_rows = dedupe(all_rows)
    keys = {(r['ticker'], r['concept'], r['start'], r['end']) for r in all_rows}
    multi = sum(1 for k in keys
                if sum(1 for r in all_rows
                       if (r['ticker'], r['concept'], r['start'], r['end']) == k) > 1)
    print(f'\n합계 {len(all_rows)}행 · (종목·항목·기간) {len(keys)}조합 '
          f'· 그중 두 번 이상 공시된 조합 {multi}')
    print(f'실패 {len(failed)}종목' + (': ' + ', '.join(t for t, _ in failed) if failed else ''))

    if zero:
        print(f'⚠ 0행 {len(zero)}종목: ' + ', '.join(zero)
              + ' — 실패로 세지 않지만 뒤 단계(derive·health)에서 조용히 빠진다')

    if a.dry_run:
        print('\n--dry-run — 파일을 쓰지 않았습니다.')
        return 0
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=HEADER)
        w.writeheader()
        w.writerows(all_rows)
    print(f'저장: {a.out}')
    return 1 if (failed and not all_rows) else 0


if __name__ == '__main__':
    sys.exit(main())
