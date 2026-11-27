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

★ 한 종목이 CIK 둘일 때 (지주회사 전환 · XOM이 첫 사례)
  `ops/facts/cik_predecessors.csv`에 「이전 CIK」를 적어 두면 현재 CIK와 이전 CIK를 **둘 다** 받아 합친다.
  universe.csv에는 열을 더하지 않는다 — 그 파일은 s0_universe가 사람 소유 명단에서 매번 다시 만든다.
  · 항목(concept)의 태그는 **현재 CIK의 승자 태그**를 따른다(계보를 섞지 않는다). 현재 CIK에 그 항목이
    없을 때만 이전 CIK끼리 모은 값에서 같은 규칙으로 고른다.
  · 중복은 (항목·태그·start·end·접수번호·unit)이 같으면 한 번만 — 현재 CIK 값이 먼저 남는다.
    키는 같은데 값이 다르면 현재 CIK 값을 남기고 「값불일치」로 센다.
  · 이전 CIK 요청은 재시도한다. 끝내 실패하면 그 종목은 실패로 세지만 **현재 CIK 행은 그대로 쓴다**.
  · 이력과 현재의 이음매는 facts.csv 열을 늘리지 않고 옆 파일 `ops/facts/cik_lineage.csv`에 숫자로만 적는다.

★ 쓰는 법
      python3 tools/collect_facts.py --self-test     # 네트워크 없이 검증
      python3 tools/collect_facts.py --limit 3 --dry-run
      python3 tools/collect_facts.py --only XOM      # 한 종목만 받아 로그만 본다(파일 안 씀)
      python3 tools/collect_facts.py                 # 전 종목 → ops/facts/facts.csv
"""
import argparse
import csv
import datetime as dt
import gzip
import json
import os
import re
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
PREDECESSORS = os.path.join('ops', 'facts', 'cik_predecessors.csv')
LINEAGE_CSV = os.path.join(OUT_DIR, 'cik_lineage.csv')
PRED_COLS = ['ticker', 'predecessor_cik', 'successor_cik', 'basis']
LINEAGE_COLS = ['ticker', 'cik', 'role', 'status', 'rows', 'forms', 'first_end', 'last_end',
                'overlap_rows', 'gap_days']
PRED_TRIES = 3        # 이전 CIK 요청 시도 횟수
PRED_BACKOFF = 2      # 초 — 2, 4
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
    # ★ 2026-11-27 추가 — 테마 「시대의 주식」의 주주환원 조건(tools/era_theme.py 환원 대조)의 재료.
    #   태그는 후보일 뿐이다 — 이 세션은 SEC에 못 닿아(프록시) 실제로 걸리는지 아직 못 봤다. 다음 collect-facts 회차가
    #   받아 오면 era_theme.csv의 「실측_배당지급 · 실측_자사주매입」 칸이 채워지고, 안 걸리는 종목은 「미측정」으로 남는다.
    'BUYBACK': ['PaymentsForRepurchaseOfCommonStock',
                'PaymentsForRepurchaseOfEquity'],            # 자사주 매입(현금흐름표 · 유출을 양수로 보고)
    'DIVPAID': ['PaymentsOfDividendsCommonStock',
                'PaymentsOfDividends'],                      # 배당 지급(현금흐름표)
    # ★ 2026-10-09 추가 — 건전성 v2.1 「레버리지 = 순부채 ÷ EBITDA」(결정함 2026-10-08 승인)의 재료.
    #   순부채 = LTD(위) + 단기차입 + 커머셜페이퍼 − CASH(위) − 단기투자. 태그 의미가 겹치는 곳(DebtCurrent는 CP를 품는다 ·
    #   LongTermDebt는 유동분을 품는다)은 tools/derive_metrics.py net_debt_at 이 태그 이름을 보고 이중 합산을 피한다.
    'DEBT_CUR': ['DebtCurrent',
                 'LongTermDebtCurrent',
                 'ShortTermBorrowings'],            # 단기차입(유동 차입금 합계 또는 유동성 장기차입금)
    'CP':    ['CommercialPaper'],                   # 커머셜페이퍼 — AAPL처럼 별도 보고하는 회사용
    'MKT':   ['MarketableSecuritiesCurrent',
              'ShortTermInvestments',
              'AvailableForSaleSecuritiesDebtSecuritiesCurrent'],   # 단기투자(유동 시장성 증권)
    'DA':    ['DepreciationDepletionAndAmortization',
              'DepreciationAndAmortization',
              'DepreciationAmortizationAndAccretionNet'],           # 감가상각(현금흐름표 · YTD 누계로 오므로 TTM은 ttm_ex가 만든다)
    # ★ 2026-10-09 추가 — 킬 지표 dio_q(재고일수 = 재고 ÷ 분기 매출원가 × 91)의 재료. 태그는 후보일 뿐이다 —
    #   이 세션은 SEC에 못 닿아(프록시 403) 실제 회사 문서로 걸리는지 아직 못 봤다. collect-facts full 로 받은 뒤
    #   probe/후보 진단으로 확인한다. 안 걸리는 종목은 dio_q가 「판정불가 — 재료 없음」으로 남는다(0으로 안 채운다).
    'INV':   ['InventoryNet'],                      # 재고자산(시점)
    'COGS':  ['CostOfGoodsAndServicesSold',
              'CostOfRevenue',
              'CostOfGoodsSold'],                   # 매출원가(기간 · 분기 값, 10-K Q4는 kill_check가 연간−3분기로 만든다)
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


def _span(it):
    """값 하나의 기간 종류 — 시점형(start 없음) · 연간(350~380일) · 분기(80~100일) · 기타."""
    if not it.get('start') or not it.get('end'):
        return 'inst'
    d = (dt.date.fromisoformat(it['end']) - dt.date.fromisoformat(it['start'])).days
    return 'Y' if 350 <= d <= 380 else 'Q' if 80 <= d <= 100 else 'etc'


def ifrs_diag_lines(doc):
    """us-gaap이 없는 문서의 us-gaap 아닌 노드(ifrs-full 등)를 태그별 한 줄로 요약한다 — 진단 전용.

    ★ 2026-10-01 A단계: CCJ에 어떤 ifrs-full 태그가 어떤 단위·양식·기간 길이로 있는지 **보기 위한** 것이다.
      행을 만들지 않고 값도 싣지 않는다(출력 파일 불변). 연간(Y)뿐인지 분기(Q)가 있는지가 핵심 질문이다.
      형식: 노드:태그  단위=행수 · 시점/연간/분기/기타 · 양식 · 최근 기간말"""
    lines = []
    for node in sorted((doc.get('facts') or {})):
        if node in ('us-gaap', 'dei'):
            continue
        tags = (doc['facts'][node] or {})
        lines.append(f'      [{node}] 태그 {len(tags)}개')
        for tag in sorted(tags):
            units, forms, spans, last = {}, {}, {}, ''
            for unit, items in (tags[tag].get('units') or {}).items():
                for it in items:
                    units[unit] = units.get(unit, 0) + 1
                    forms[it.get('form', '') or '-'] = forms.get(it.get('form', '') or '-', 0) + 1
                    k = _span(it)
                    spans[k] = spans.get(k, 0) + 1
                    last = max(last, it.get('end', '') or '')
            lines.append(
                f'        {node}:{tag}  '
                + ','.join(f'{u}={n}' for u, n in sorted(units.items())) + ' · '
                + '/'.join(f'{k}{spans[k]}' for k in ('inst', 'Y', 'Q', 'etc') if k in spans) + ' · '
                + ','.join(f'{f}:{n}' for f, n in sorted(forms.items())) + f' · 최근 {last or "-"}')
    return lines


def probe_tag_lines(doc, pattern):
    """us-gaap 태그 중 이름이 정규식(대소문자 무시)에 맞는 것을 태그별 한 줄로 요약한다 — 진단 전용.

    ★ 2026-10-09: ABT·GOOGL·MSFT 등이 CONCEPTS의 DA 후보(감가상각)에 한 행도 안 걸려 EBITDA가 비었다.
      실제로 어떤 태그를 쓰는지는 SEC에서만 보인다 — 후보를 추측으로 늘리지 않으려고 먼저 **본다**.
      행을 만들지 않고 값도 싣지 않는다(출력 파일 불변). 형식은 ifrs_diag_lines와 같다.
      CONCEPTS 후보에 이미 든 태그는 끝에 「[후보 ○○]」로 표시한다."""
    rx = re.compile(pattern, re.IGNORECASE)
    known = {t: c for c, tags in CONCEPTS.items() for t in tags}
    tags = ((doc.get('facts') or {}).get('us-gaap') or {})
    lines = []
    for tag in sorted(t for t in tags if rx.search(t)):
        units, forms, spans, last = {}, {}, {}, ''
        for unit, items in (tags[tag].get('units') or {}).items():
            for it in items:
                units[unit] = units.get(unit, 0) + 1
                f = it.get('form', '') or '-'
                forms[f] = forms.get(f, 0) + 1
                k = _span(it)
                spans[k] = spans.get(k, 0) + 1
                last = max(last, it.get('end', '') or '')
        lines.append(
            f'        {tag}  ' + ','.join(f'{u}={n}' for u, n in sorted(units.items())) + ' · '
            + '/'.join(f'{k}{spans[k]}' for k in ('inst', 'Y', 'Q', 'etc') if k in spans) + ' · '
            + ','.join(f'{f}:{n}' for f, n in sorted(forms.items())) + f' · 최근 {last or "-"}'
            + (f' [후보 {known[tag]}]' if tag in known else ''))
    return lines


def _items(ticker, concept, tag, node):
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
    return got


def _gaap(doc):
    return ((doc.get('facts') or {}).get('us-gaap') or {})


def _best_tag(ticker, concept, gaaps):
    """gaaps(문서 하나 이상)의 값을 태그별로 모아 가장 최근까지 오는 태그 하나를 고른다.
    (가장 늦은 기간말, 행 수)가 큰 쪽 — 기존 규칙 그대로다. 없으면 None."""
    best = None
    for tag in CONCEPTS[concept]:
        got = []
        for g in gaaps:
            node = g.get(tag)
            if node:
                got.extend(_items(ticker, concept, tag, node))
        if not got:
            continue
        cand = (max(r['end'] for r in got), len(got), tag)
        if best is None or cand[:2] > best[:2]:
            best = cand
    return best[2] if best else None


def rows_by_source(ticker, docs, stats=None):
    """docs[0]이 현재 CIK, 나머지는 이전 CIK. 문서마다 행 목록을 돌려준다(현재 CIK가 앞).

    항목마다 태그는 **하나**다. 현재 CIK에 그 항목이 있으면 현재 CIK의 승자 태그, 없으면 이전 CIK
    문서들을 모아 같은 규칙으로 고른다. 이전 CIK에서 다른 태그로 달려 있던 값은 가져오지 않고
    stats['tag_dropped']로 센다 — 두 계보를 섞으면 가짜 리스테이트먼트가 된다.
    항목별 내역(승자 태그·버려진 태그와 행 수·그중 10-K 행)은 stats['concepts'][항목]에 남긴다."""
    gaaps = [_gaap(d) for d in docs]
    out = [[] for _ in docs]
    for concept, tags in CONCEPTS.items():
        tag = _best_tag(ticker, concept, gaaps[:1]) or _best_tag(ticker, concept, gaaps[1:])
        info = {'winner': tag or '', 'dropped': {}, 'dropped_10k': {}}
        for i, g in enumerate(gaaps):
            for t in tags:
                node = g.get(t)
                if not node:
                    continue
                got = _items(ticker, concept, t, node)
                if t == tag:
                    out[i].extend(got)
                elif stats is not None and i:
                    stats['tag_dropped'] = stats.get('tag_dropped', 0) + len(got)
                    info['dropped'][t] = info['dropped'].get(t, 0) + len(got)
                    info['dropped_10k'][t] = info['dropped_10k'].get(t, 0) + sum(
                        1 for r in got if r['form'].startswith('10-K'))
        if stats is not None and tag:
            stats.setdefault('concepts', {})[concept] = info
    return out


def rows_from_facts(ticker, doc):
    """companyfacts 문서 하나 → 우리가 쓰는 항목만 (접수번호까지 그대로) 뽑는다.

    한 항목(concept)에 여러 태그 후보가 있으면 **기간말이 가장 최근까지 오는 태그** 하나만
    쓴다. 둘을 섞으면 같은 분기가 두 계보로 갈려 가짜 리스테이트먼트가 되므로 섞지는 않는다.

    ★ 2026-09-18 실데이터에서 고쳤다 — 처음엔 「값이 들어 있는 **첫** 태그」를 썼다.
      AVGO가 그 규칙에 걸렸다: `Revenues`에 2019년까지의 옛 값이 19행 남아 있어서 그걸
      집어 들고, 2026년까지 살아 있는 `RevenueFromContractWithCustomerExcludingAssessedTax`를
      보지 않았다. 결과로 AVGO는 최근 분기가 하나도 없어 재무 패널 보강에서 통째로 빠졌다.
      대시보드가 「표준 매출 태그가 통하는 종목이 25개 중 15개로 오히려 소수」라고 적어 둔
      그 함정이다. 태그 목록 순서에 기대지 않고 **데이터가 어디까지 살아 있는지**로 고른다.
    """
    return rows_by_source(ticker, [doc])[0]


def _key(r):
    return (r['ticker'], r['concept'], r['tag'], r['start'], r['end'], r['accn'], r['unit'])


def _sort(rows):
    rows.sort(key=lambda r: (r['ticker'], r['concept'], r['end'], r['start'], r['filed'], r['accn']))
    return rows


def dedupe(rows):
    """(종목·항목·태그·start·end·접수번호·unit)이 같으면 한 행. 정렬은 접수일 순.

    항목마다 태그가 하나라 태그를 키에 넣어도 한 CIK 안의 결과는 예전과 같다."""
    seen, out = set(), []
    for r in rows:
        k = _key(r)
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return _sort(out)


def merge_sources(by_source):
    """문서별 행 목록(현재 CIK가 앞)을 한 목록으로. 앞에서 본 행이 이긴다.

    돌려주는 것: (행들, 출처별 남은 행 목록, 통계). 통계의 dup은 이미 있던 키가 다시 나온 수,
    conflict는 그중 값이 다른 수(현재 CIK 값을 남겼다), overlap[i]는 i번째 출처 행 중 앞 출처와 겹친 수(같은 출처 안의 반복은 dup에만 센다)."""
    seen, kept = {}, [[] for _ in by_source]
    st = {'dup': 0, 'conflict': 0, 'overlap': [0] * len(by_source)}
    for i, rows in enumerate(by_source):
        for r in rows:
            k = _key(r)
            if k in seen:
                src, val = seen[k]
                st['dup'] += 1
                if src != i:
                    st['overlap'][i] += 1
                if val != r['val']:
                    st['conflict'] += 1
                continue
            seen[k] = (i, r['val'])
            kept[i].append(r)
    merged = _sort([r for part in kept for r in part])
    return merged, kept, st


def form_counts(rows):
    c = {}
    for r in rows:
        c[r['form']] = c.get(r['form'], 0) + 1
    return ';'.join(f'{f or "?"}:{n}' for f, n in sorted(c.items()))


def fetch_with_retry(fetcher, cik10, tries=PRED_TRIES, backoff=PRED_BACKOFF, sleep=time.sleep):
    """이전 CIK 요청 — 일시 오류를 흡수한다. 마지막 시도도 실패하면 예외를 그대로 올린다."""
    for n in range(1, tries + 1):
        try:
            return fetcher(cik10)
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError, OSError):
            if n == tries:
                raise
            sleep(backoff * (2 ** (n - 1)))


def collect_ticker(ticker, cik10, preds, fetcher, sleep=time.sleep):
    """한 종목을 받아 합친다. 현재 CIK 요청이 실패하면 예외(호출부가 종목 실패로 센다).

    돌려주는 것: dict(rows, docs, pred_errors, stats, kept).
    이전 CIK가 끝내 실패해도 현재 CIK 행은 rows에 그대로 있다 — pred_errors가 비지 않았을 뿐이다."""
    cur = fetcher(cik10)
    docs, errors = [cur], {}
    for pc in preds:
        try:
            docs.append(fetch_with_retry(fetcher, pc, sleep=sleep))
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError, OSError) as e:
            docs.append({})
            errors[pc] = f'{type(e).__name__}: {e}'
        if sleep is time.sleep:
            time.sleep(SLEEP)
    gstats = {}
    by_src = rows_by_source(ticker, docs, gstats)
    merged, kept, mst = merge_sources(by_src)
    mst['tag_dropped'] = gstats.get('tag_dropped', 0)
    mst['concepts'] = gstats.get('concepts', {})
    return dict(rows=merged, docs=docs, pred_errors=errors, stats=mst, kept=kept,
                ciks=[cik10] + list(preds))


def annual_periods(rows):
    """{항목: 10-K 계열 행이 가진 서로 다른 (start, end) 수}. 연간·TTM 복구가 항목별로 되는지 보는 눈금이다."""
    per = {}
    for r in rows:
        if r['form'].startswith('10-K'):
            per.setdefault(r['concept'], set()).add((r['start'], r['end']))
    return {c: len(v) for c, v in per.items()}


def concept_report(res):
    """항목별 태그 내역 — 정책 결정 재료(태그 규칙은 바꾸지 않고 보이기만 한다).

    행: dict(concept, winner, dropped(태그→행 수), dropped_rows, dropped_10k_rows, annual_periods).
    annual_periods는 합친 뒤 그 항목에 남은 10-K 기간 수다. 버려진 행이 없는 항목도 싣는다."""
    ann = annual_periods(res['rows'])
    out = []
    for concept, info in res['stats'].get('concepts', {}).items():
        out.append(dict(concept=concept, winner=info['winner'], dropped=dict(info['dropped']),
                        dropped_rows=sum(info['dropped'].values()),
                        dropped_10k_rows=sum(info['dropped_10k'].values()),
                        annual_periods=ann.get(concept, 0)))
    return out


def concept_report_lines(res):
    lines = ['      항목별 태그(현재 CIK 승자 / 버려진 이전 태그[행]) · 버려진 행(그중 10-K) · 합친 뒤 10-K 기간 수']
    for c in concept_report(res):
        d = ', '.join(f'{t}[{n}]' for t, n in sorted(c['dropped'].items())) or '-'
        lines.append(f"      · {c['concept']:<7} {c['winner']} / {d} · 버림 {c['dropped_rows']}"
                     f"(10-K {c['dropped_10k_rows']}) · 10-K 기간 {c['annual_periods']}")
    return lines


def lineage_rows(ticker, res):
    """cik_lineage.csv 행들 — 판정어 없이 숫자만. gap_days = 현재 CIK 첫 기간말 − 이전 CIK 마지막 기간말
    (음수면 기간이 겹친다). 이전 CIK 행에만 적는다."""
    out = []
    ends = [[r['end'] for r in part if r['end']] for part in res['kept']]
    for i, cik in enumerate(res['ciks']):
        role = 'current' if i == 0 else 'predecessor'
        status = 'fetch_failed' if cik in res['pred_errors'] else 'ok'
        gap = ''
        if i and ends[i] and ends[0]:
            gap = (dt.date.fromisoformat(min(ends[0])) - dt.date.fromisoformat(max(ends[i]))).days
        out.append(dict(ticker=ticker, cik=cik, role=role, status=status, rows=len(res['kept'][i]),
                        forms=form_counts(res['kept'][i]),
                        first_end=min(ends[i]) if ends[i] else '', last_end=max(ends[i]) if ends[i] else '',
                        overlap_rows=res['stats']['overlap'][i], gap_days=gap))
    return out


def load_predecessors(path, universe_pairs):
    """{ticker: [이전 CIK…]}, 경고 목록. 머리글이 다르거나 predecessor==successor면 멈춘다(SystemExit).
    successor_cik가 universe의 cik와 다르거나 ticker가 universe에 없는 행은 경고하고 건너뛴다."""
    if not os.path.exists(path):
        return {}, []
    cur = dict(universe_pairs)
    out, warn = {}, []
    with open(path, encoding='utf-8-sig', newline='') as fo:
        rd = csv.DictReader(fo)
        if [c.strip() for c in (rd.fieldnames or [])] != PRED_COLS:
            raise SystemExit(f'{path}: 머리글이 기대와 다르다 — {rd.fieldnames} (기대 {PRED_COLS})')
        for ln, r in enumerate(rd, 2):
            t = (r['ticker'] or '').strip()
            pc = (r['predecessor_cik'] or '').strip().zfill(10)
            sc = (r['successor_cik'] or '').strip().zfill(10)
            if pc == sc:
                raise SystemExit(f'{path}:{ln} {t}: predecessor_cik와 successor_cik가 같다')
            if t not in cur:
                warn.append(f'{path}:{ln} {t}: universe에 없는 종목 — 건너뜀')
            elif cur[t] != sc:
                warn.append(f'{path}:{ln} {t}: successor_cik {sc} != universe cik {cur[t]} — 건너뜀')
            else:
                out.setdefault(t, []).append(pc)
    return out, warn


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
    diag = ifrs_diag_lines({'facts': {'dei': {'X': {}}, 'ifrs-full': {
        'Assets': {'units': {'CAD': [dict(end='2025-12-31', val=1, accn='a', form='40-F')]}},
        'Revenue': {'units': {'CAD': [dict(start='2025-01-01', end='2025-12-31', val=1, accn='a', form='40-F'),
                                      dict(start='2025-10-01', end='2025-12-31', val=1, accn='b', form='6-K')]}}}}})
    chk('ifrs 진단: 노드·태그·단위·기간종류·양식·최근 기간말을 한 줄로', diag, [
        '      [ifrs-full] 태그 2개',
        '        ifrs-full:Assets  CAD=1 · inst1 · 40-F:1 · 최근 2025-12-31',
        '        ifrs-full:Revenue  CAD=2 · Y1/Q1 · 40-F:1,6-K:1 · 최근 2025-12-31'])
    chk('ifrs 진단은 us-gaap·dei 노드를 건너뛴다', ifrs_diag_lines({'facts': {'us-gaap': {'A': {}}}}), [])
    chk('facts가 통째로 없어도 이유를 적는다', zero_row_reason({}), 'facts 노드 없음')
    chk('us-gaap은 있는데 태그가 안 걸리면 그렇게 적는다',
        zero_row_reason({'facts': {'us-gaap': {'Foo': {}}}}),
        'us-gaap은 있으나 CONCEPTS 태그에 걸린 값이 없음')
    chk('헤더에 접수번호·양식·접수일이 있다',
        [c for c in ('accn', 'form', 'filed') if c not in HEADER], [])

    # ───────── CIK 둘 (지주회사 전환) — 합성 문서, 네트워크 없음
    import tempfile

    def D(tag, *items):
        return {'facts': {'us-gaap': {tag: {'units': {'USD': [
            dict(start=i[0], end=i[1], val=i[2], accn=i[3], form=i[4], filed=i[5], fy=2026, fp='Q')
            for i in items]}}}}}

    REVT = 'Revenues'
    CUR = D(REVT, ('2026-04-01', '2026-06-30', 300, 'N-1', '10-Q', '2026-08-03'),
            ('2026-01-01', '2026-03-31', 200, 'O-1', '10-Q', '2026-05-04'))   # O-1은 이전 CIK와 겹친다
    OLD = D(REVT, ('2026-01-01', '2026-03-31', 200, 'O-1', '10-Q', '2026-05-04'),
            ('2025-01-01', '2025-12-31', 800, 'O-0', '10-K', '2026-02-18'))
    docs = {'CUR': CUR, 'OLD': OLD}
    def fetch(cik):
        return docs[cik]

    def nosleep(_):
        return None

    r = collect_ticker('XOM', 'CUR', ['OLD'], fetch, sleep=nosleep)
    chk('CIK 둘: 겹치는 접수번호는 한 번만 (3행 = 현재 2 + 이전 고유 1)', len(r['rows']), 3)
    chk('연간(10-K)이 이전 CIK에서 채워진다', sorted(x['form'] for x in r['rows']), ['10-K', '10-Q', '10-Q'])
    chk('중복·값불일치 수', (r['stats']['dup'], r['stats']['conflict']), (1, 0))
    chk('현재 CIK 행이 합친 결과에 전부 남는다 (정답지: 현행 행 ⊂ 합친 행)',
        {_key(x) for x in rows_from_facts('XOM', CUR)} <= {_key(x) for x in r['rows']}, True)
    lr = lineage_rows('XOM', r)
    chk('이음매 표: 역할·행수·겹침', [(x['role'], x['rows'], x['overlap_rows']) for x in lr],
        [('current', 2, 0), ('predecessor', 1, 1)])
    chk('이음매 표: 이전 CIK 마지막 기간말과 현재 첫 기간말의 간격(일, 음수는 겹침)', lr[1]['gap_days'], 90)

    OLD_BAD = D(REVT, ('2026-01-01', '2026-03-31', 999, 'O-1', '10-Q', '2026-05-04'))
    docs['OLD'] = OLD_BAD
    r = collect_ticker('XOM', 'CUR', ['OLD'], fetch, sleep=nosleep)
    chk('키는 같고 값이 다르면 현재 CIK 값을 남기고 값불일치로 센다',
        ([x['val'] for x in r['rows'] if x['accn'] == 'O-1'], r['stats']['conflict']), ([200], 1))
    docs['OLD'] = OLD

    docs['OLD'] = {}
    r = collect_ticker('XOM', 'CUR', ['OLD'], fetch, sleep=nosleep)
    chk('이전 CIK가 비어 있으면 현재 CIK 행 그대로', len(r['rows']), 2)
    docs['OLD'] = OLD
    docs['CUR'] = {}
    r = collect_ticker('XOM', 'CUR', ['OLD'], fetch, sleep=nosleep)
    chk('현재 CIK가 비어 있으면 이전 CIK 행이 남는다', len(r['rows']), 2)
    chk('두 쪽 다 비면 0행', len(collect_ticker('XOM', 'E1', ['E2'], lambda c: {}, sleep=nosleep)['rows']), 0)
    docs['CUR'] = CUR

    # 태그 갈림 — 현재 CIK의 승자 태그를 따르고 이전 CIK의 다른 태그 행은 섞지 않는다
    NEWTAG = 'RevenueFromContractWithCustomerExcludingAssessedTax'
    docs['CUR'] = D(NEWTAG, ('2026-04-01', '2026-06-30', 300, 'N-1', '10-Q', '2026-08-03'))
    docs['OLD'] = D(REVT, ('2025-01-01', '2025-12-31', 800, 'O-0', '10-K', '2026-02-18'))
    r = collect_ticker('XOM', 'CUR', ['OLD'], fetch, sleep=nosleep)
    chk('태그가 갈리면 항목당 태그 하나 (현재 CIK 승자)', {x['tag'] for x in r['rows']}, {NEWTAG})
    chk('버린 이전 CIK 행을 센다', r['stats']['tag_dropped'], 1)
    docs['CUR'] = {}
    r = collect_ticker('XOM', 'CUR', ['OLD'], fetch, sleep=nosleep)
    chk('현재 CIK에 항목이 없으면 이전 CIK의 태그로 고른다', {x['tag'] for x in r['rows']}, {REVT})
    docs['CUR'], docs['OLD'] = CUR, OLD

    chk('CIK 하나인 종목은 예전 경로와 같은 행 (회귀)',
        [_key(x) for x in collect_ticker('AVAV', 'CUR', [], fetch, sleep=nosleep)['rows']],
        [_key(x) for x in dedupe(rows_from_facts('AVAV', CUR))])

    # 항목별 내역 — REV는 태그가 갈리고(이전 10-K 2기간이 버려진다), NI는 같은 태그로 이어진다
    NI_T = 'NetIncomeLoss'

    def two(*tags_items):
        facts = {}
        for tag, items in tags_items:
            facts[tag] = {'units': {'USD': [dict(start=i[0], end=i[1], val=i[2], accn=i[3], form=i[4],
                                                 filed=i[5], fy=2026, fp='Q') for i in items]}}
        return {'facts': {'us-gaap': facts}}
    docs['CUR'] = two((NEWTAG, [('2026-04-01', '2026-06-30', 300, 'N-1', '10-Q', '2026-08-03')]),
                      (NI_T, [('2026-04-01', '2026-06-30', 30, 'N-2', '10-Q', '2026-08-03')]))
    docs['OLD'] = two((REVT, [('2024-01-01', '2024-12-31', 700, 'O-0', '10-K', '2025-02-18'),
                              ('2025-01-01', '2025-12-31', 800, 'O-9', '10-K/A', '2026-02-18'),
                              ('2026-01-01', '2026-03-31', 200, 'O-1', '10-Q', '2026-05-04')]),
                      (NI_T, [('2024-01-01', '2024-12-31', 70, 'O-3', '10-K', '2025-02-18'),
                              ('2025-01-01', '2025-12-31', 80, 'O-4', '10-K', '2026-02-18')]))
    r = collect_ticker('XOM', 'CUR', ['OLD'], fetch, sleep=nosleep)
    rep = {c['concept']: c for c in concept_report(r)}
    chk('항목별 내역: 태그가 갈린 REV — 승자·버려진 태그와 행 수·그중 10-K·남은 10-K 기간',
        (rep['REV']['winner'], rep['REV']['dropped'], rep['REV']['dropped_rows'],
         rep['REV']['dropped_10k_rows'], rep['REV']['annual_periods']), (NEWTAG, {REVT: 3}, 3, 2, 0))
    chk('항목별 내역: 같은 태그로 이어진 NI — 버린 것 없고 이전 10-K 2기간이 남는다',
        (rep['NI']['winner'], rep['NI']['dropped'], rep['NI']['dropped_rows'], rep['NI']['annual_periods']),
        (NI_T, {}, 0, 2))
    chk('항목별 버린 행의 합 = 전체 tag_dropped 수',
        sum(c['dropped_rows'] for c in rep.values()), r['stats']['tag_dropped'])
    chk('값이 없는 항목은 보고에 안 나온다', sorted(rep), ['NI', 'REV'])
    lines = concept_report_lines(r)
    chk('로그 줄: 머리 1줄 + 항목마다 1줄, REV 줄에 태그·버림·10-K 기간이 나온다',
        (len(lines), 'REV' in lines[2] or 'REV' in lines[1], NEWTAG in ''.join(lines), f'{REVT}[3]' in ''.join(lines),
         '버림 3(10-K 2)' in ''.join(lines), '10-K 기간 0' in ''.join(lines)), (3, True, True, True, True, True))
    docs['CUR'] = {}
    r0 = collect_ticker('XOM', 'CUR', ['OLD'], fetch, sleep=nosleep)
    chk('현재 CIK에 항목이 없으면 버림 0·이전 태그가 승자·10-K 기간이 그대로 센다',
        {c['concept']: (c['winner'], c['dropped_rows'], c['annual_periods']) for c in concept_report(r0)},
        {'REV': (REVT, 0, 2), 'NI': (NI_T, 0, 2)})
    docs['CUR'], docs['OLD'] = CUR, OLD

    # 재시도 — 이전 CIK
    calls, naps = {'OLD': 0}, []

    def flaky(cik):
        if cik == 'OLD':
            calls['OLD'] += 1
            if calls['OLD'] < 3:
                raise urllib.error.URLError('일시 오류')
            return OLD
        return CUR
    r = collect_ticker('XOM', 'CUR', ['OLD'], flaky, sleep=naps.append)
    chk('이전 CIK는 두 번 실패해도 세 번째에 받는다', (calls['OLD'], r['pred_errors'], len(r['rows'])), (3, {}, 3))
    chk('재시도 사이에 2초 · 4초 쉰다', naps, [PRED_BACKOFF, PRED_BACKOFF * 2])

    calls, naps = {'OLD': 0}, []

    def dead(cik):
        if cik == 'OLD':
            calls['OLD'] += 1
            raise urllib.error.HTTPError('u', 503, 'busy', None, None)
        return CUR
    r = collect_ticker('XOM', 'CUR', ['OLD'], dead, sleep=naps.append)
    chk('이전 CIK가 끝내 실패해도 현재 CIK 행은 보존된다 (실패 3회 시도)',
        (calls['OLD'], len(r['rows']), sorted(x['accn'] for x in r['rows']), list(r['pred_errors'])),
        (PRED_TRIES, 2, ['N-1', 'O-1'], ['OLD']))
    chk('끝내 실패한 이전 CIK는 이음매 표에 fetch_failed로 남는다',
        [(x['role'], x['status'], x['rows']) for x in lineage_rows('XOM', r)],
        [('current', 'ok', 2), ('predecessor', 'fetch_failed', 0)])

    def cur_dead(cik):
        raise urllib.error.URLError('x') if cik == 'CUR' else OLD
    try:
        collect_ticker('XOM', 'CUR', ['OLD'], cur_dead, sleep=nosleep)
        chk('현재 CIK 요청이 실패하면 종목 실패(예외)', 'no error', 'raised')
    except urllib.error.URLError:
        chk('현재 CIK 요청이 실패하면 종목 실패(예외)', 'raised', 'raised')

    # main() 종료코드 — 이전 CIK가 끝내 실패하면 현재 CIK 행이 있어도 비0 (커밋 단계 미실행의 근거)
    with tempfile.TemporaryDirectory() as td:
        up, mp2, op, lp2 = (os.path.join(td, n) for n in ('u.csv', 'm.csv', 'f.csv', 'l.csv'))
        with open(up, 'w', encoding='utf-8', newline='') as fo:
            fo.write('ticker,cik\r\nXOM,0000000002\r\n')
        with open(mp2, 'w', encoding='utf-8', newline='') as fo:
            fo.write(','.join(PRED_COLS) + '\r\nXOM,0000000001,0000000002,시험\r\n')
        real_fetcher, real_sleep, real_nap = sec_fetcher, time.sleep, globals()['SLEEP']
        argv = ['--universe', up, '--predecessors', mp2, '--out', op, '--lineage', lp2]

        def run(fetcher, extra=()):
            globals()['sec_fetcher'] = fetcher
            time.sleep = lambda _s: None
            globals()['SLEEP'] = 0
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                try:
                    return main(argv + list(extra))
                finally:
                    globals()['sec_fetcher'] = real_fetcher
                    time.sleep = real_sleep
                    globals()['SLEEP'] = real_nap

        def pred_dead(cik):
            if cik == '0000000001':
                raise urllib.error.URLError('끝내 실패')
            return CUR
        rc = run(pred_dead)
        kept_rows = list(csv.DictReader(open(op, encoding='utf-8-sig')))
        chk('이전 CIK 끝내 실패 → 종료코드 1', rc, 1)
        chk('  그래도 현재 CIK 행은 로컬 출력에 보존된다', sorted(r['accn'] for r in kept_rows), ['N-1', 'O-1'])
        chk('  이음매 표에 fetch_failed가 남는다',
            [(r['role'], r['status']) for r in csv.DictReader(open(lp2, encoding='utf-8-sig'))],
            [('current', 'ok'), ('predecessor', 'fetch_failed')])
        chk('  smoke(--only, 파일 안 씀)도 같은 종료코드', run(pred_dead, ['--only', 'XOM']), 1)

        def both_ok(cik):
            return OLD if cik == '0000000001' else CUR
        chk('이전 CIK가 성공하면 종료코드 0', run(both_ok), 0)
        chk('  합친 행이 쓰인다 (현재 2 + 이전 고유 1)', len(list(csv.DictReader(open(op, encoding='utf-8-sig')))), 3)

    # 매핑 파일 — CRLF 원문을 읽고, 틀린 행은 건너뛰거나 멈춘다
    with tempfile.TemporaryDirectory() as td:
        mp = os.path.join(td, 'm.csv')
        hdr = ','.join(PRED_COLS)

        def wr(*lines):
            with open(mp, 'w', encoding='utf-8', newline='') as fo:
                fo.write('\r\n'.join([hdr, *lines]) + '\r\n')
        uni = [('XOM', '0000000002'), ('AAA', '0000000009')]
        wr('XOM,1,2,근거', 'XOM,0000000005,0000000002,체인', 'ZZZ,3,4,없는 종목', 'AAA,7,8,successor 불일치')
        m, w = load_predecessors(mp, uni)
        chk('매핑: 자릿수를 맞추고(zfill) 한 종목에 이전 CIK 여럿을 받는다', m, {'XOM': ['0000000001', '0000000005']})
        chk('매핑: 없는 종목·successor 불일치는 경고하고 건너뛴다', len(w), 2)
        wr('XOM,2,2,같은 CIK')
        try:
            load_predecessors(mp, uni)
            chk('매핑: predecessor == successor면 멈춘다', 'no exit', 'exit')
        except SystemExit:
            chk('매핑: predecessor == successor면 멈춘다', 'exit', 'exit')
        with open(mp, 'w', encoding='utf-8', newline='') as fo:
            fo.write('ticker,cik\r\nXOM,1\r\n')
        try:
            load_predecessors(mp, uni)
            chk('매핑: 머리글이 다르면 멈춘다', 'no exit', 'exit')
        except SystemExit:
            chk('매핑: 머리글이 다르면 멈춘다', 'exit', 'exit')
        chk('매핑 파일이 없으면 빈 매핑', load_predecessors(os.path.join(td, 'none.csv'), uni), ({}, []))
        lp = os.path.join(td, 'l.csv')
        _write_csv(lp, LINEAGE_COLS, lineage_rows('XOM', collect_ticker('XOM', 'CUR', ['OLD'], fetch, sleep=nosleep)))
        raw = open(lp, 'rb').read()
        chk('이음매 표는 CRLF로 쓴다', (b'\r\n' in raw, raw.count(b'\n') == raw.count(b'\r\n')), (True, True))
        repo_map = os.path.join(REPO, PREDECESSORS)
        if os.path.exists(repo_map):
            raw = open(repo_map, 'rb').read()
            m, w = load_predecessors(repo_map, load_universe(os.path.join(REPO, UNIVERSE)))
            chk('레포 매핑 파일: CRLF · 경고 없음 · XOM이 들어 있다',
                (raw.count(b'\n') == raw.count(b'\r\n') > 0, w, 'XOM' in m), (True, [], True))
    pdoc = {'facts': {'us-gaap': {
        'DepreciationDepletionAndAmortization': {'units': {'USD': [{'start': '2025-01-01', 'end': '2025-12-31', 'val': 1, 'form': '10-K'}]}},
        'DepreciationAmortizationAndOther': {'units': {'USD': [{'start': '2025-01-01', 'end': '2025-12-31', 'val': 2, 'form': '10-K'},
                                                               {'start': '2026-01-01', 'end': '2026-03-31', 'val': 1, 'form': '10-Q'}]}},
        'Assets': {'units': {'USD': [{'end': '2025-12-31', 'val': 9, 'form': '10-K'}]}}}}}
    pl = probe_tag_lines(pdoc, 'deprec')
    chk('태그 진단: 이름이 맞는 us-gaap 태그만 (대소문자 무시)', len(pl), 2)
    chk('태그 진단: 후보에 든 태그는 항목 이름을 단다', '[후보 DA]' in pl[1] and '[후보' not in pl[0], True)
    chk('태그 진단: 기간 종류·양식·최근 기간말을 보인다', 'Y1/Q1' in pl[0] and '10-Q:1' in pl[0] and '최근 2026-03-31' in pl[0], True)
    print(f'\n  OK {ok} · NG {ng}')
    return 1 if ng else 0


def _write_csv(path, cols, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--limit', type=int, default=0, help='앞에서 N종목만 (연기 시험용)')
    ap.add_argument('--only', default='', help='이 종목만 (쉼표로 여러 개). 파일을 쓰지 않는다')
    ap.add_argument('--dry-run', action='store_true', help='파일을 쓰지 않는다')
    ap.add_argument('--probe-tags', default='', help='--only와 함께 — us-gaap 태그 이름이 이 정규식에 맞는 것을 보여 준다(진단 전용 · 파일 안 씀)')
    ap.add_argument('--universe', default=UNIVERSE)
    ap.add_argument('--predecessors', default=PREDECESSORS)
    ap.add_argument('--out', default=OUT_CSV)
    ap.add_argument('--lineage', default=LINEAGE_CSV)
    a = ap.parse_args(argv)

    if a.self_test:
        return _self_test()

    if not os.path.exists(a.universe):
        print(f'유니버스 파일이 없습니다 — {a.universe}')
        print('레포 기준 상대경로입니다. 레포 루트에서 돌리고 있는지 확인하십시오.')
        return 1
    all_pairs = load_universe(a.universe)
    preds, warns = load_predecessors(a.predecessors, all_pairs)
    for w in warns:
        print(f'  ⚠ {w}')
    pairs = all_pairs
    if a.probe_tags and not a.only:
        print('--probe-tags는 --only와 함께 쓴다 (전 종목 진단은 로그가 너무 길다)')
        return 1
    if a.only:
        want = {t.strip() for t in a.only.split(',') if t.strip()}
        pairs = [p for p in pairs if p[0] in want]
        missing = sorted(want - {p[0] for p in pairs})
        if missing:
            print(f'--only: universe에 없는 종목 {missing}')
            return 1
        a.dry_run = True       # 일부 종목만 받은 결과로 facts.csv를 덮어쓰지 않는다
    if a.limit:
        pairs = pairs[:a.limit]
    if a.probe_tags:
        print(f'■ 태그 진단 /{a.probe_tags}/ — {len(pairs)}종목 (파일 안 씀)')
        bad = 0
        for ticker, cik10 in pairs:
            try:
                doc = sec_fetcher(cik10)
            except (urllib.error.URLError, urllib.error.HTTPError, ValueError, OSError) as e:
                bad += 1
                print(f'  {ticker:<6} 실패 — {type(e).__name__}: {e}')
                continue
            ls = probe_tag_lines(doc, a.probe_tags)
            print(f'  {ticker:<6} CIK {cik10} · 맞는 us-gaap 태그 {len(ls)}개')
            for ln in ls:
                print(ln)
            time.sleep(SLEEP)
        return 1 if bad else 0
    print(f'대상 {len(pairs)}종목 (universe.csv의 cik 기준) · 이전 CIK 매핑 '
          f'{sum(1 for t, _ in pairs if t in preds)}종목\n')

    all_rows, failed, zero, lineage, pred_failed = [], [], [], [], []
    for i, (ticker, cik10) in enumerate(pairs, 1):
        try:
            res = collect_ticker(ticker, cik10, preds.get(ticker, []), sec_fetcher)
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError, OSError) as e:
            failed.append((ticker, f'{type(e).__name__}: {e}'))
            print(f'  [{i}/{len(pairs)}] {ticker:<6} 실패 — {type(e).__name__}')
            continue
        rows = res['rows']
        n_multi = len({(r['concept'], r['start'], r['end']) for r in rows
                       if sum(1 for x in rows if (x['concept'], x['start'], x['end'])
                              == (r['concept'], r['start'], r['end'])) > 1})
        all_rows.extend(rows)
        print(f'  [{i}/{len(pairs)}] {ticker:<6} {len(rows):>5}행 · 재공시된 (항목·기간) {n_multi}')
        if len(res['ciks']) > 1:
            lr = lineage_rows(ticker, res)
            lineage.extend(lr)
            st = res['stats']
            parts = ' + '.join(f"{c} {len(k)}행" for c, k in zip(res['ciks'], res['kept']))
            print(f'      CIK 합치기: {parts} → 합 {len(rows)}행 '
                  f'(중복 {st["dup"]} · 값불일치 {st["conflict"]} · 다른 태그라 버린 이전 CIK 행 {st["tag_dropped"]})')
            for line in concept_report_lines(res):
                print(line)
            for r_ in lr:
                print(f'      · {r_["role"]:<11} {r_["cik"]} {r_["status"]:<12} '
                      f'기간말 {r_["first_end"] or "-"}~{r_["last_end"] or "-"} · 양식 {r_["forms"] or "-"}'
                      f' · 겹친 행 {r_["overlap_rows"]}'
                      + (f' · gap {r_["gap_days"]}일' if r_['gap_days'] != '' else ''))
            for pc, err in res['pred_errors'].items():
                failed.append((ticker, f'이전 CIK {pc} 끝내 실패({PRED_TRIES}회): {err}'))
                pred_failed.append(ticker)
                print(f'  ⚠ {ticker} 이전 CIK {pc} 실패 — 현재 CIK 행만 썼다(시계열이 비어 있을 수 있다): {err}')
        if not rows:
            reason = zero_row_reason(res['docs'][0])
            zero.append(ticker)
            print(f'  ⚠ {ticker} 0행 — {reason}')
            for line in ifrs_diag_lines(res['docs'][0]):
                print(line)
        time.sleep(SLEEP)

    all_rows = dedupe(all_rows)
    keys = {(r['ticker'], r['concept'], r['start'], r['end']) for r in all_rows}
    multi = sum(1 for k in keys
                if sum(1 for r in all_rows
                       if (r['ticker'], r['concept'], r['start'], r['end']) == k) > 1)
    print(f'\n합계 {len(all_rows)}행 · (종목·항목·기간) {len(keys)}조합 '
          f'· 그중 두 번 이상 공시된 조합 {multi}')
    print(f'실패 {len(failed)}건' + (': ' + ', '.join(f'{t}({m[:40]})' for t, m in failed) if failed else ''))

    if zero:
        print(f'⚠ 0행 {len(zero)}종목: ' + ', '.join(zero)
              + ' — 실패로 세지 않지만 뒤 단계(derive·health)에서 조용히 빠진다')

    if a.dry_run:
        print('\n--dry-run — 파일을 쓰지 않았습니다.')
        return 1 if pred_failed else 0
    _write_csv(a.out, HEADER, all_rows)
    print(f'저장: {a.out}')
    _write_csv(a.lineage, LINEAGE_COLS, lineage)
    print(f'저장: {a.lineage} ({len(lineage)}행)')
    # ★ 이전 CIK가 끝내 실패하면 현재 CIK 행이 있어도 종료코드는 비0이다. 파일은 위에서 이미 로컬에 썼지만
    #   종료코드가 0이면 collect-facts.yml 커밋 단계가 이력 없는 facts.csv를 그대로 올린다
    #   (Codex P1) — 연간·TTM이 빈 채로 main에 들어가는 것이 이 변경이 막으려던 상태다.
    if pred_failed:
        print(f'⚠ 이전 CIK 실패 {len(set(pred_failed))}종목({", ".join(sorted(set(pred_failed)))}) — '
              '종료코드 1 (커밋 단계가 돌지 않는다). 현재 CIK 행은 로컬 파일에 남아 있다.')
        return 1
    return 1 if (failed and not all_rows) else 0


if __name__ == '__main__':
    sys.exit(main())
