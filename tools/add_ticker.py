# -*- coding: utf-8 -*-
"""종목 편입을 **한 명령**으로 — 명단이 흩어진 자리 전부에 같은 한 줄을 넣는다 (2026-09-26 신설).

★ 왜
  09-26에 ISRG는 universe.csv·tickers.txt에만 들어가고 0층 명단에는 안 들어가 시트에 못 나왔다.
  같은 날 7203·4063·6702는 관심종목 대장에는 들어갔는데 tickers_jp.txt에는 안 들어가 시세가 0건이었다.
  종목 하나가 닿아야 하는 자리가 넷인데(명단·수집 목록·미채점 사유·바구니 씨앗) 사람이 그걸 외울 수 없다.
  그래서 자리를 여기 한 곳에 적어 두고, 편입은 이 명령으로만 한다. 자리가 늘면 이 파일에 더한다.

★ 무엇을 쓰나 (전부 append · 이미 있으면 건너뜀 · 지우지 않음)
  미국(SEC 대상, --exchange US)
    · 06/universe_members.csv + repo/ops/ledgers/universe_members.csv   ← 0층 명단 (11열)
    · repo/ops/tickers.txt                                            ← 재무·공시·시세 수집 목록
    · 06/unscored_reasons.json + repo/ops/ledgers/unscored_reasons.json ← 채점 전 「미채점」 사유
    · repo/fundamentals_pipeline/baskets_seed.csv                     ← 바구니 (섹터→바구니 규칙, 사람이 바꾸면 그 값)
  도쿄(가격전용, --exchange TYO)
    · 06/watchlist_priceonly.csv + repo/ops/ledgers/watchlist_priceonly.csv  ← 관심종목 대장 (18열)
    · repo/ops/tickers_jp.txt                                              ← Yahoo 시세 수집 목록 (.T)
  홍콩(가격전용, --exchange HKG) · 상해(가격전용, --exchange SHA) — 2026-10-08 신설
  선전(--exchange SHE, .SZ → tickers_cn.txt) · 뉴욕(--exchange NYSE, tickers_us_po.txt) — 2026-10-13 신설
    · 06/watchlist_priceonly.csv + repo/ops/ledgers/watchlist_priceonly.csv  ← 관심종목 대장 (18열, 통화 HKD·CNY)
    · repo/ops/tickers_hk.txt (.HK) · repo/ops/tickers_cn.txt (.SS)         ← Yahoo 시세 수집 목록 (통화별 한 파일)
    · 행 키는 도쿄·한국처럼 접미사를 뗀 코드다(9880 · 688521). 홍콩 4자리는 도쿄와, 상해 6자리는 한국과
      모양이 같다 — 같은 코드가 이미 대장에 있으면 append_csv가 건너뛰므로, 편입 전에 --check가 겹침을 따로 센다.
  그 다음은 사람이 `tools\\push_results.ps1` 한 번 — 시트는 2시간 내 자동, 목요일 Actions가 층을 돌린다.

★ 하지 않는 것
  · 값을 지어내지 않는다 — 미국 종목의 CIK·이름·섹터는 인자로 받아야 한다(없으면 멈춘다). 기준가·목표주가는 비운다.
  · 사람 파일의 기존 행을 고치지 않는다. 퇴출도 여기서 하지 않는다(status=exited는 사람이 직접).
  · git을 부르지 않는다.

★ 쓰는 법
  python3 tools/add_ticker.py --exchange US  --ticker ISRG --name "Intuitive Surgical" --cik 0001035267 --sector heal --fye 12
  python3 tools/add_ticker.py --exchange TYO --ticker 6501 --name "Hitachi, Ltd." --name-ko 히타치제작소 --basket B2
  python3 tools/add_ticker.py --exchange HKG --ticker 9880 --name "UBTECH Robotics Corp Ltd" --name-ko 유비테크로보틱스 --basket B2
  python3 tools/add_ticker.py --exchange SHA --ticker 688521 --name "VeriSilicon Microelectronics (Shanghai) Co., Ltd." --basket B1
  python3 tools/add_ticker.py --check            # 명단 네 곳이 서로 맞는지만 본다 (Actions가 매 실행 부른다)
  python3 tools/add_ticker.py --self-test
"""
import argparse, csv, datetime as dt, io, json, os, re, sys, tempfile

SECTORS = {'infra': 'B3', 'soft': 'B1', 'semi': 'B1', 'heal': 'B5', 'aero': 'B2', 'power': 'B4', 'fin': 'B3'}
BASKET_NAMES = {'B1': '테크·소프트웨어·반도체', 'B2': '항공우주·방위·산업재', 'B3': '금융·인프라',
                'B4': '전력·에너지', 'B5': '헬스케어·바이오·정밀계측', 'B6': '소비·기타'}
MEMBER_COLS = ['ticker', 'name', 'sector', 'cik', 'fye_month', 'watch_added', 'list_date',
               'exit_date', 'status', 'periodic_filer', 'note']
WATCH_COLS = ['ticker', 'name', 'name_ko', 'exchange', 'gf_symbol', 'currency', 'basket', 'basket_name',
              'ref_price', 'ref_price_date', 'ref_price_note', 'target_price', 'target_price_date',
              'target_price_note', 'note', 'skill_score', 'deep_analysis', 'nbim_flag']

# 시세만 보는 거래소 — (코드 모양, 통화, 야후 접미사, 수집 목록, 나라 문구). 한 줄 더하면 편입·검사가 같이 는다.
PRICE_ONLY = {
    'TYO': (r'\d{4}[A-Z]?', 'JPY', '.T', 'tickers_jp.txt', '일본 도쿄증권거래소'),
    'HKG': (r'\d{4,5}', 'HKD', '.HK', 'tickers_hk.txt', '홍콩증권거래소'),
    'SHA': (r'6\d{5}', 'CNY', '.SS', 'tickers_cn.txt', '중국 상해증권거래소'),
    # 2026-10-08 — 한국·가격전용 미국은 처음부터 수집 목록이 없어 시세가 0건이었다(대장에만 있었다).
    # 코스피·코스닥은 접미사만 달라 한 파일(KRW)에 둔다. 가격전용 미국(SEC 채점 밖)은 접미사 없이 Yahoo로.
    'KRX': (r'\d{6}', 'KRW', '.KS', 'tickers_kr.txt', '한국거래소 코스피'),
    'KOSDAQ': (r'\d{6}', 'KRW', '.KQ', 'tickers_kr.txt', '한국거래소 코스닥'),
    'NASDAQ': (r'[A-Z][A-Z0-9-]{0,5}', 'USD', '', 'tickers_us_po.txt', '미국 나스닥(가격전용 · SEC 채점 밖)'),
    # 2026-10-13 — 뉴욕(BABA·PSTG)과 선전(BYD 002594)을 받는다. 선전의 Google Finance 거래소 코드는 SHE다.
    'NYSE': (r'[A-Z][A-Z0-9-]{0,5}', 'USD', '', 'tickers_us_po.txt', '미국 뉴욕증권거래소(가격전용 · SEC 채점 밖)'),
    'SHE': (r'[03]\d{5}', 'CNY', '.SZ', 'tickers_cn.txt', '중국 선전증권거래소'),
}

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


# ───────────────────────── 자리 찾기
def find_roots(repo, desk):
    home = os.path.expanduser('~')
    repo_c = [repo] if repo else [os.getcwd(), f'{home}/mnt/projects/multica-quant-ops',
                                   f'{home}/projects/multica-quant-ops']
    desk_c = [desk] if desk else [f'{home}/mnt/Desktop/AI투자시스템/06_데이터·대장',
                                   f'{home}/Desktop/AI투자시스템/06_데이터·대장']
    repo = next((p for p in repo_c if os.path.isfile(os.path.join(p, 'ops', 'tickers.txt'))), None)
    desk = next((p for p in desk_c if os.path.isfile(os.path.join(p, 'watchlist_priceonly.csv'))), None)
    return repo, desk


# ───────────────────────── CSV를 원래 모양대로(BOM·줄끝) 덧붙이기
def read_csv(path):
    b = open(path, 'rb').read()
    bom = b.startswith(b'\xef\xbb\xbf')
    s = b.decode('utf-8-sig')
    nl = '\r\n' if '\r\n' in s else '\n'
    rows = list(csv.DictReader(io.StringIO(s)))
    cols = list(rows[0].keys()) if rows else next(csv.reader(io.StringIO(s)))
    return rows, cols, bom, nl, s


def append_csv(path, row, expect_cols, log):
    rows, cols, bom, nl, s = read_csv(path)
    if [c.strip() for c in cols] != expect_cols:
        raise SystemExit(f'{path}: 머리글이 기대와 다르다 — {cols}')
    if any(r['ticker'].strip() == row['ticker'] for r in rows):
        log.append(f'  = {path} — {row["ticker"]} 이미 있음'); return False
    if not s.endswith(nl):
        s += nl
    out = io.StringIO(); w = csv.DictWriter(out, fieldnames=cols, lineterminator=nl); w.writerow({c: row.get(c, '') for c in cols})
    open(path, 'wb').write((b'\xef\xbb\xbf' if bom else b'') + (s + out.getvalue()).encode('utf-8'))
    log.append(f'  + {path} — {row["ticker"]} 한 줄'); return True


def append_line(path, line, log, comment=None):
    s = open(path, encoding='utf-8').read() if os.path.exists(path) else ''  # 그 거래소 첫 종목이면 목록 파일이 아직 없다
    have = {l.strip() for l in s.splitlines() if l.strip() and not l.startswith('#')}
    if line in have:
        log.append(f'  = {path} — {line} 이미 있음'); return False
    if s and not s.endswith('\n'):
        s += '\n'
    if comment:
        s += f'# {comment}\n'
    s += line + '\n'
    open(path, 'w', encoding='utf-8', newline='\n').write(s)
    log.append(f'  + {path} — {line}'); return True


def add_reason(path, ticker, today, log):
    d = json.load(open(path, encoding='utf-8'))
    if ticker in d['종목']:
        log.append(f'  = {path} — {ticker} 사유 이미 있음'); return False
    d['종목'][ticker] = {
        '보류사유': f'{today} 편입 직후 — 사람이 아직 투자점수·판정·건전성등급을 매기지 않았다.',
        '무엇이_없나': ['judgment_scores.csv에 행 없음 — 사업질·재무건전성 항목은 사람만 매긴다'],
        '왜_그런가': '편입과 채점은 다른 일이다. 채점 근거표(tools/rubric_score.py --tickers)는 재무·시세가 모인 뒤에 만든다.',
        '풀리는_조건': '사용자가 judgment_scores.csv에 행을 적으면 이 항목을 지운다(검사가 「채점됐는데 사유가 남았다」로 알려 준다).',
        '기록일': today}
    json.dump(d, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    log.append(f'  + {path} — {ticker} 미채점 사유'); return True


# ───────────────────────── 편입
def add_us(a, repo, desk, today, log):
    for k in ('name', 'cik', 'sector'):
        if not getattr(a, k):
            raise SystemExit(f'미국 종목은 --{k} 가 필요하다 (지어내지 않는다 — SEC 회사 검색에서 확인해 넣으십시오)')
    if not re.fullmatch(r'\d{10}', a.cik):
        raise SystemExit('--cik 는 10자리 숫자(앞 0 포함)여야 한다')
    if a.sector not in SECTORS:
        raise SystemExit(f'--sector 는 {sorted(SECTORS)} 중 하나')
    row = {'ticker': a.ticker, 'name': a.name, 'sector': a.sector, 'cik': a.cik, 'fye_month': a.fye,
           'watch_added': today, 'list_date': '', 'exit_date': '', 'status': 'active',
           'periodic_filer': a.filer, 'note': a.note or f'{today} 편입 (tools/add_ticker.py)'}
    for base in [p for p in (desk, os.path.join(repo, 'ops', 'ledgers')) if p]:
        append_csv(os.path.join(base, 'universe_members.csv'), row, MEMBER_COLS, log)
        rp = os.path.join(base, 'unscored_reasons.json')
        if os.path.exists(rp):
            add_reason(rp, a.ticker, today, log)
    append_line(os.path.join(repo, 'ops', 'tickers.txt'), a.ticker, log, comment=f'{today} 편입 — add_ticker.py')
    # 수집기 넷(collect_facts·collect_filings·collect_metrics·fill_panel_from_facts)은 아직 ops/fundamentals/universe.csv(18열)의
    # ticker·cik를 읽는다. 명단 원천은 universe_members.csv지만 그 넷을 고치기 전까지 여기에도 같은 줄을 둔다(재무·시세 칸은 비움).
    uni = os.path.join(repo, 'ops', 'fundamentals', 'universe.csv')
    if os.path.exists(uni):
        rows_u, cols_u, bom_u, nl_u, s_u = read_csv(uni)
        if not any(r['ticker'].strip() == a.ticker for r in rows_u):
            urow = {c: '' for c in cols_u}
            urow.update({k: row[k] for k in row if k in urow})
            urow['note'] = f'{today} 편입 — 재무·시세는 수집 전이라 비움 (add_ticker.py)'
            if not s_u.endswith(nl_u): s_u += nl_u
            out = io.StringIO(); csv.DictWriter(out, fieldnames=cols_u, lineterminator=nl_u).writerow(urow)
            open(uni, 'wb').write((b'\xef\xbb\xbf' if bom_u else b'') + (s_u + out.getvalue()).encode('utf-8'))
            log.append(f'  + {uni} — {a.ticker} 한 줄(수집기용)')
        else:
            log.append(f'  = {uni} — {a.ticker} 이미 있음')
    basket = a.basket or SECTORS[a.sector]
    seed = os.path.join(repo, 'fundamentals_pipeline', 'baskets_seed.csv')
    if os.path.exists(seed):
        rows, cols, bom, nl, s = read_csv(seed)
        if not any(r['ticker'] == a.ticker for r in rows):
            if not s.endswith(nl):
                s += nl
            s += f'{a.ticker},{basket},{BASKET_NAMES[basket]},sec,{today} 편입 — 섹터 {a.sector}→{basket} 규칙(add_ticker.py) · 사람이 바꾸면 그 값{nl}'
            open(seed, 'wb').write((b'\xef\xbb\xbf' if bom else b'') + s.encode('utf-8'))
            log.append(f'  + {seed} — {a.ticker} {basket}')
        else:
            log.append(f'  = {seed} — {a.ticker} 이미 있음')


def add_priceonly(a, repo, desk, today, log, exchange='TYO'):
    shape, currency, suffix, listfile, where = PRICE_ONLY[exchange]
    if not a.name:
        raise SystemExit(f'{exchange} 종목은 --name (영문 회사명) 이 필요하다')
    if not re.fullmatch(shape, a.ticker):
        raise SystemExit(f'{exchange} 종목 코드 모양이 아니다: {a.ticker} (기대 {shape})')
    basket = a.basket or 'B2'
    row = {c: '' for c in WATCH_COLS}
    row.update(ticker=a.ticker, name=a.name, name_ko=a.name_ko or '', exchange=exchange, gf_symbol=f'{exchange}:{a.ticker}',
               currency=currency, basket=basket, basket_name=BASKET_NAMES.get(basket, ''),
               note=a.note or f'{where} 상장 · SEC 정기보고 비대상 · {today} 편입 (tools/add_ticker.py) · 기준가·목표주가는 아직 조회하지 않아 비워 둡니다.')
    for base in [p for p in (desk, os.path.join(repo, 'ops', 'ledgers')) if p]:
        append_csv(os.path.join(base, 'watchlist_priceonly.csv'), row, WATCH_COLS, log)
    append_line(os.path.join(repo, 'ops', listfile), f'{a.ticker}{suffix}', log, comment=f'{today} 편입 — add_ticker.py')


def add_tyo(a, repo, desk, today, log):
    add_priceonly(a, repo, desk, today, log, 'TYO')


# ───────────────────────── 검사 — 네 곳이 서로 맞는가
def check(repo, desk):
    global NG
    ng0 = NG
    print('■ 명단 대조')
    L = os.path.join(repo, 'ops', 'ledgers')
    def lines(p): return {l.strip() for l in open(p, encoding='utf-8') if l.strip() and not l.startswith('#')}
    def tick(p): return {r['ticker'].strip() for r in read_csv(p)[0] if r['ticker'].strip()}
    members = tick(os.path.join(L, 'universe_members.csv'))
    tk = lines(os.path.join(repo, 'ops', 'tickers.txt'))
    chk('universe_members.csv 종목 = ops/tickers.txt 종목 (수집 목록이 명단과 같다)', sorted(members ^ tk), [])
    watch = read_csv(os.path.join(L, 'watchlist_priceonly.csv'))[0]
    for ex, (_, _, suffix, listfile, _) in PRICE_ONLY.items():
        path = os.path.join(repo, 'ops', listfile)
        # 같은 목록 파일에 같은 접미사로 적히는 거래소(NASDAQ·NYSE는 둘 다 tickers_us_po.txt)는 한 덩어리로 대조한다
        sharing = {e for e, v in PRICE_ONLY.items() if v[2] == suffix and v[3] == listfile}
        in_ledger = {r['ticker'].strip() for r in watch if r['exchange'].strip() in sharing}
        if not in_ledger and not os.path.exists(path):
            continue  # 그 거래소 종목이 아직 하나도 없다
        # 접미사가 없는 거래소(NASDAQ)는 줄 전체가 코드다 — l[:-0]은 빈 문자열이 되므로 길이로 자른다
        listed = ({l[:len(l) - len(suffix)] for l in lines(path) if l.endswith(suffix) and (suffix or '.' not in l)}
                  if os.path.exists(path) else set())
        chk(f'관심종목 대장의 {ex} 종목 = ops/{listfile} (시세 수집 목록이 대장과 같다)', sorted(in_ledger ^ listed), [])
    keys = [r['ticker'].strip() for r in watch if r['ticker'].strip()]
    chk('관심종목 대장에 같은 코드가 두 번 없다 (홍콩·도쿄 4자리, 상해·한국 6자리는 행 키가 겹칠 수 있다)',
        sorted({k for k in keys if keys.count(k) > 1}), [])
    chk('유니버스와 관심종목이 겹치지 않는다', sorted(members & {r['ticker'].strip() for r in watch}), [])
    uni = os.path.join(repo, 'ops', 'fundamentals', 'universe.csv')
    if os.path.exists(uni):
        chk('ops/fundamentals/universe.csv(수집기가 읽는 사본) 종목 = 명단', sorted(tick(uni) ^ members), [])
    seed = os.path.join(repo, 'fundamentals_pipeline', 'baskets_seed.csv')
    if os.path.exists(seed):
        chk('유니버스 종목은 전부 바구니 씨앗에 있다', sorted(members - tick(seed)), [])
    if desk:
        for n in ('universe_members.csv', 'watchlist_priceonly.csv'):
            chk(f'06/{n} 종목 = 레포 사본 종목 (push_results 전이면 06이 앞설 수 있다 — 그러면 push_results)',
                sorted(tick(os.path.join(desk, n)) ^ tick(os.path.join(L, n))), [])
    print(f'  OK {OK} · NG {NG}')
    return NG == ng0


# ───────────────────────── 자체검사
def _txt(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def self_test():
    global OK, NG
    with tempfile.TemporaryDirectory() as td:
        repo = os.path.join(td, 'repo'); desk = os.path.join(td, 'desk')
        os.makedirs(os.path.join(repo, 'ops', 'ledgers')); os.makedirs(os.path.join(repo, 'fundamentals_pipeline')); os.makedirs(desk)
        for base in (desk, os.path.join(repo, 'ops', 'ledgers')):
            open(os.path.join(base, 'universe_members.csv'), 'wb').write(('﻿' + ','.join(MEMBER_COLS) + '\r\nAAPL,Apple,soft,0000320193,9,2026-08-28,,,active,yes,\r\n').encode('utf-8'))
            open(os.path.join(base, 'watchlist_priceonly.csv'), 'wb').write(('﻿' + ','.join(WATCH_COLS) + '\r\n2802,Ajinomoto,아지노모토,TYO,TYO:2802,JPY,B2,항공우주·방위·산업재,,,,,,,,,,\r\n').encode('utf-8'))
            json.dump({'종목': {}}, open(os.path.join(base, 'unscored_reasons.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        open(os.path.join(repo, 'ops', 'tickers.txt'), 'w').write('# list\nAAPL\n')
        os.makedirs(os.path.join(repo, 'ops', 'fundamentals'))
        open(os.path.join(repo, 'ops', 'fundamentals', 'universe.csv'), 'w').write('ticker,name,sector,cik,fye_month,watch_added,list_date,exit_date,status,fin_first,fin_last,fin_quarters,px_first,px_last,px_obs,px_source,periodic_filer,note\nAAPL,Apple,soft,0000320193,9,2026-08-28,,,active,,,,,,,,yes,\n')
        open(os.path.join(repo, 'ops', 'tickers_jp.txt'), 'w').write('# jp\n2802.T\n')
        open(os.path.join(repo, 'fundamentals_pipeline', 'baskets_seed.csv'), 'w').write('ticker,basket,basket_name,group,source\nAAPL,B1,테크·소프트웨어·반도체,sec,x\n')
        print('■ 자체검사')
        chk('처음엔 네 곳이 맞는다', check(repo, desk), True)
        log = []
        a = argparse.Namespace(ticker='ISRG', name='Intuitive Surgical', cik='0001035267', sector='heal', fye='12',
                               filer='yes', note='', basket='')
        add_us(a, repo, desk, '2026-09-26', log)
        chk('미국 종목은 일곱 자리에 들어간다 (06 명단·레포 명단·06 사유·레포 사유·tickers·씨앗·수집기용 universe.csv)', sum(1 for l in log if l.startswith('  + ')), 7)
        rows = read_csv(os.path.join(desk, 'universe_members.csv'))[0]
        chk('06 명단에 ISRG 행이 생기고 CIK가 그대로다', [r['cik'] for r in rows if r['ticker'] == 'ISRG'], ['0001035267'])
        chk('BOM·CRLF가 유지된다', open(os.path.join(desk, 'universe_members.csv'), 'rb').read()[:3] == b'\xef\xbb\xbf' and b'\r\n' in open(os.path.join(desk, 'universe_members.csv'), 'rb').read(), True)
        log2 = []; add_us(a, repo, desk, '2026-09-26', log2)
        chk('두 번 넣어도 두 줄이 안 된다', sum(1 for l in log2 if l.startswith('  + ')), 0)
        b = argparse.Namespace(ticker='6501', name='Hitachi, Ltd.', name_ko='히타치제작소', basket='B2', note='')
        log3 = []; add_tyo(b, repo, desk, '2026-09-26', log3)
        chk('도쿄 종목은 세 자리에 들어간다 (06 대장·레포 대장·tickers_jp)', sum(1 for l in log3 if l.startswith('  + ')), 3)
        chk('tickers_jp에 .T 붙은 줄이 생긴다', '6501.T' in open(os.path.join(repo, 'ops', 'tickers_jp.txt')).read(), True)
        chk('넣고 나서도 네 곳이 맞는다', check(repo, desk), True)
        c = argparse.Namespace(ticker='9880', name='UBTECH Robotics Corp Ltd', name_ko='유비테크로보틱스', basket='B2', note='')
        log4 = []; add_priceonly(c, repo, desk, '2026-10-08', log4, 'HKG')
        chk('홍콩 종목은 세 자리에 들어간다 (06 대장·레포 대장·tickers_hk)', sum(1 for l in log4 if l.startswith('  + ')), 3)
        chk('tickers_hk에 .HK 붙은 줄이 생긴다', '9880.HK' in _txt(os.path.join(repo, 'ops', 'tickers_hk.txt')), True)
        hk = [r for r in read_csv(os.path.join(desk, 'watchlist_priceonly.csv'))[0] if r['ticker'] == '9880']
        chk('홍콩 행은 HKG · HKG:9880 · HKD로 적힌다', [(r['exchange'], r['gf_symbol'], r['currency']) for r in hk], [('HKG', 'HKG:9880', 'HKD')])
        d = argparse.Namespace(ticker='688521', name='VeriSilicon', name_ko='', basket='B1', note='')
        log5 = []; add_priceonly(d, repo, desk, '2026-10-08', log5, 'SHA')
        chk('상해 종목은 tickers_cn에 .SS로 들어간다', '688521.SS' in _txt(os.path.join(repo, 'ops', 'tickers_cn.txt')), True)
        chk('홍콩·상해를 넣고 나서도 맞는다', check(repo, desk), True)
        h = argparse.Namespace(ticker='002594', name='BYD Company Limited', name_ko='BYD', basket='B6', note='')
        log7 = []; add_priceonly(h, repo, desk, '2026-10-13', log7, 'SHE')
        chk('선전 종목은 tickers_cn에 .SZ로 들어간다', '002594.SZ' in _txt(os.path.join(repo, 'ops', 'tickers_cn.txt')), True)
        sz = [r for r in read_csv(os.path.join(desk, 'watchlist_priceonly.csv'))[0] if r['ticker'] == '002594']
        chk('선전 행은 SHE · SHE:002594 · CNY로 적힌다', [(r['exchange'], r['gf_symbol'], r['currency']) for r in sz], [('SHE', 'SHE:002594', 'CNY')])
        chk('선전을 넣고 나서도 맞는다', check(repo, desk), True)
        e = argparse.Namespace(ticker='009540', name='HD Korea Shipbuilding', name_ko='HD한국조선해양', basket='B6', note='')
        f = argparse.Namespace(ticker='090360', name='Robostar', name_ko='로보스타', basket='B6', note='')
        g = argparse.Namespace(ticker='ARQQ', name='Arqit Quantum', name_ko='', basket='B1', note='')
        log6 = []
        add_priceonly(e, repo, desk, '2026-10-08', log6, 'KRX')
        add_priceonly(f, repo, desk, '2026-10-08', log6, 'KOSDAQ')
        add_priceonly(g, repo, desk, '2026-10-08', log6, 'NASDAQ')
        kr = _txt(os.path.join(repo, 'ops', 'tickers_kr.txt'))
        chk('코스피는 .KS · 코스닥은 .KQ로 같은 한국 목록에 들어간다', ('009540.KS' in kr, '090360.KQ' in kr), (True, True))
        chk('가격전용 미국은 접미사 없이 들어간다', 'ARQQ' in _txt(os.path.join(repo, 'ops', 'tickers_us_po.txt')).split(), True)
        add_priceonly(argparse.Namespace(ticker='BABA', name='Alibaba Group Holding Ltd (ADR)', name_ko='알리바바', basket='B1', note=''), repo, desk, '2026-10-13', log6, 'NYSE')
        chk('뉴욕 종목도 접미사 없이 같은 가격전용 미국 목록에 들어간다', 'BABA' in _txt(os.path.join(repo, 'ops', 'tickers_us_po.txt')).split(), True)
        chk('한국·미국 가격전용을 넣고 나서도 맞는다', check(repo, desk), True)
        try:
            add_priceonly(argparse.Namespace(ticker='300750', name='CATL', name_ko='', basket='', note=''), repo, desk, '2026-10-08', [], 'SHA')
            chk('선전(300xxx) 코드는 상해로 받지 않는다', False, True)
        except SystemExit:
            chk('선전(300xxx) 코드는 상해로 받지 않는다', True, True)
        try:
            add_us(argparse.Namespace(ticker='X', name='', cik='', sector='', fye='12', filer='yes', note='', basket=''), repo, desk, '2026-09-26', [])
            chk('CIK 없는 미국 종목은 거부한다', False, True)
        except SystemExit:
            chk('CIK 없는 미국 종목은 거부한다', True, True)
        open(os.path.join(repo, 'ops', 'tickers.txt'), 'a').write('ZZZ\n')
        _ng = NG
        _caught = not check(repo, desk)        # 일부러 어긋나게 한 것 — 이 NG는 기대한 것이라 세지 않는다
        NG = _ng
        chk('수집 목록에만 있는 종목을 잡는다', _caught, True)
    print(f'\n  자체검사 OK {OK} · NG {NG}')
    return NG == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--exchange', choices=['US', *PRICE_ONLY])
    ap.add_argument('--ticker'); ap.add_argument('--name'); ap.add_argument('--name-ko', dest='name_ko')
    ap.add_argument('--cik'); ap.add_argument('--sector'); ap.add_argument('--fye', default='12')
    ap.add_argument('--filer', default='yes', choices=['yes', 'no']); ap.add_argument('--basket'); ap.add_argument('--note')
    ap.add_argument('--repo'); ap.add_argument('--desk'); ap.add_argument('--no-desk', action='store_true')
    ap.add_argument('--check', action='store_true'); ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    repo, desk = find_roots(a.repo, a.desk)
    if not repo:
        raise SystemExit('레포를 못 찾았다 — --repo 로 알려 주십시오')
    if a.no_desk:
        desk = None
    if a.check:
        sys.exit(0 if check(repo, desk) else 1)
    if not (a.exchange and a.ticker):
        ap.error('--exchange 와 --ticker 가 필요하다 (또는 --check / --self-test)')
    a.ticker = a.ticker.strip().upper()
    today = dt.date.today().isoformat()
    log = []
    if a.exchange == 'US':
        add_us(a, repo, desk, today, log)
    else:
        add_priceonly(a, repo, desk, today, log, a.exchange)
    print(f'■ {a.ticker} 편입 ({a.exchange}) — 레포 {repo}' + (f' · 06 {desk}' if desk else ' · 06 없음(레포만)'))
    print('\n'.join(log))
    ok = check(repo, desk)
    print('\n다음: PowerShell에서 .\\tools\\push_results.ps1 — 시트는 2시간 내 자동, 층은 목요일 Actions(또는 Run pipeline 수동).')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
