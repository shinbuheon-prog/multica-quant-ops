# -*- coding: utf-8 -*-
"""외부 리서치 적재 — KB 투자정보 PDF를 색인 한 줄과 요약 뼈대로 바꾼다.

★ 왜 이 모양인가 (2026-09-23)
  출처 사이트가 robots.txt로 자동 수집을 막아 둔다 — 내려받는 일은 사람이 한다.
  이 스크립트는 **받은 다음부터**만 맡는다: 본문 추출 → 종류·발행일 판별 → 이름 변경·이동 →
  요약 뼈대(.md) 작성 → 색인 한 줄 추가 → (월간이면) KB House View 시계열 적재.
  판단이 드는 칸(view·themes·tickers)은 비워 두고 TODO로 남긴다 — 세션이 본문을 읽고 채운다.

★ 무엇을 자동으로 하고 무엇을 안 하나
  · 한다: 파일명 규칙 적용, 중복(해시) 차단, 발행일·종류·제목 추출, 지수/유가/환율 등 표 숫자 추출,
    유니버스 종목 후보 표시, House View 표 파싱.
  · 안 한다: 한 줄 시각(view) 작성, 테마 확정, 종목 연결 확정. 사람이 승인한 것만 색인에 남는다.

★ 사람 소유 파일
  research_index.csv와 kb_house_view.csv는 append-only다. 옛 줄을 고치거나 지우지 않는다.

사용:
  python3 research_ingest.py              # _받은원본 처리
  python3 research_ingest.py --houseview  # 이미 정리된 2026/*.pdf에서 House View만 다시 적재
  python3 research_ingest.py --diff       # 최근 두 호의 House View 차이만 본다
"""
import csv
import datetime as dt
import hashlib
import os
import re
import subprocess
import unicodedata
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)                      # AI투자시스템
RES = f'{ROOT}/08_외부리서치/KB'
INBOX, FAIL = f'{RES}/_받은원본', f'{RES}/_추출실패'
LEDGER = f'{ROOT}/06_데이터·대장'
INDEX = f'{LEDGER}/research_index.csv'
HOUSE = f'{LEDGER}/kb_house_view.csv'
SHEET = f'{LEDGER}/sheet_export.csv'

INDEX_COLS = ['doc_id', 'source', 'tier', 'pub_date', 'title', 'file', 'orig_name', 'tickers',
              'macro_tags', 'themes', 'view', 'key_numbers', 'conflict', 'ingested_on', 'sha256']
HOUSE_COLS = ['doc_id', 'pub_date', '대상월', '대분류', '자산군', '단기점수', '장기점수',
              '투자의견', '주요내용', '적재일']

# 자산군 표기 — House View 표에 나오는 순서대로. 대분류는 표의 세로 병합 칸이라 텍스트로 안 나온다.
HV_ROWS = [('주식', '미국'), ('주식', '유럽'), ('주식', '일본'), ('주식', '중국'), ('주식', '인도'),
           ('주식', '한국'), ('채권', '선진'), ('채권', '한국'), ('대체', '원유'), ('대체', '금'), ('대체', '리츠')]

# 본문에 자주 나오는 회사명 → 티커. 유니버스에 있는 것만 후보로 띄운다.
NAME2TICKER = {'애플': 'AAPL', 'Apple': 'AAPL', '오라클': 'ORCL', 'Oracle': 'ORCL',
               '마이크로소프트': 'MSFT', 'Microsoft': 'MSFT', '아마존': 'AMZN', 'Amazon': 'AMZN',
               '구글': 'GOOGL', '알파벳': 'GOOGL', 'Alphabet': 'GOOGL', '테슬라': 'TSLA', 'Tesla': 'TSLA',
               '브로드컴': 'AVGO', 'Broadcom': 'AVGO', '팔란티어': 'PLTR', 'Palantir': 'PLTR',
               '엑슨': 'XOM', 'Exxon': 'XOM', '일라이릴리': 'LLY', '화이자': 'PFE', 'Pfizer': 'PFE'}

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    g = a == b
    print(('  OK ' if g else '  NG ') + name + ('' if g else f'  ({a!r} vs {b!r})'))
    OK += g
    NG += (not g)


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stdout


def text_of(pdf, first=None, last=None):
    cmd = ['pdftotext', '-layout']
    if first:
        cmd += ['-f', str(first), '-l', str(last or first)]
    return sh(cmd + [pdf, '-'])


def pub_date_of(pdf):
    """표지 발행일을 모를 때는 PDF 작성일을 쓴다 — 주간·월간 모두 작성일이 곧 배포일이었다."""
    m = re.search(r'CreationDate:\s+(.+)', sh(['pdfinfo', pdf]))
    if m:
        try:
            return dt.datetime.strptime(m.group(1).strip()[:24], '%a %b %d %H:%M:%S %Y').date()
        except ValueError:
            pass
    return dt.date.fromtimestamp(os.path.getmtime(pdf))


def classify(txt):
    """종류와 제목. 못 가리면 (None, None) — 사람이 정한다."""
    head = '\n'.join(l.strip() for l in txt.splitlines()[:40] if l.strip())
    if '주간 금융시장 동향' in head or '주간금융시장동향' in head:
        wk = re.search(r'(\d{1,2})월\s*(\d)주차', head)
        sub = ''
        for l in head.splitlines():
            if '주목해야 할 한 주' in l or '한 주' in l and '동향' not in l:
                sub = l.strip()
                break
        label = f'{wk.group(1)}월{wk.group(2)}주차' if wk else ''
        return '주간', f'주간 금융시장 동향 {label}' + (f' — {sub}' if sub else ''), f'금융시장동향_{label}'
    if '온국민 투자가이드' in head:
        mo = re.search(r'(\d{1,2})월\s*온국민', head)
        label = f'{mo.group(1)}월호' if mo else ''
        return '월간', f'온국민 투자가이드 {label}', f'온국민투자가이드_{label}'
    return None, None, None


def sha16(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()[:16]


def read_rows(path, cols):
    if not os.path.exists(path):
        with open(path, 'w', encoding='utf-8', newline='') as f:
            csv.writer(f, lineterminator='\r\n').writerow(cols)
        return []
    with open(path, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def append_rows(path, cols, rows):
    with open(path, 'a', encoding='utf-8', newline='') as f:
        csv.DictWriter(f, fieldnames=cols, lineterminator='\r\n').writerows(rows)


def universe():
    if not os.path.exists(SHEET):
        return set()
    with open(SHEET, encoding='utf-8-sig') as f:
        return {r[0].strip() for r in csv.reader(f) if r and r[0].strip()} - {'티커'}


def ticker_candidates(txt, uni):
    hits = {t for name, t in NAME2TICKER.items() if name in txt and t in uni}
    hits |= {t for t in uni if re.search(rf'\b{re.escape(t)}\b', txt)}
    return sorted(hits)


def numbers_of(txt):
    """주간 자료의 표에서 반복되는 숫자 — 요약 뼈대에 붙여 사람이 고르게 한다."""
    out = []
    for pat, label in [(r'WTI\)?\s*([\d,]+\.\d+)', 'WTI'), (r'S&P500\s*\n?\s*([\d,]+\.\d+)', 'S&P500'),
                       (r'KOSPI\s*\n?\s*([\d,]+\.\d+)', 'KOSPI'), (r'USDKRW\s+([\d,]+~[\d,]+)', 'USDKRW 주간범위'),
                       (r'원/달러\s*\n?\s*([\d,]+\.\d+)', '원/달러')]:
        m = re.search(pat, txt)
        if m:
            out.append(f'{label} {m.group(1)}')
    return '; '.join(out)


def _w(ch):
    return 2 if unicodedata.east_asian_width(ch) in 'WF' else 1


def _dcol(line, idx):
    """문자 인덱스 → 화면 칸(한글은 두 칸)."""
    return sum(_w(c) for c in line[:idx])


def _dsplit(line, col):
    """화면 칸 기준으로 자른다 — 한글이 섞이면 문자 인덱스로는 칸이 어긋난다."""
    w = 0
    for i, c in enumerate(line):
        if w >= col:
            return line[:i], line[i:]
        w += _w(c)
    return line, ''


def parse_house_view(txt):
    """House View 표 파싱.

    한 행이 세 줄에 걸쳐 나온다(의견 윗줄 · 자산군+점수 줄 · 의견 아랫줄). 「▪」가 시작되는
    가로 위치가 「투자 의견」과 「주요 내용」 칸의 경계다 — 그 위치로 잘라야 두 칸이 섞이지 않는다.
    """
    lines = txt.splitlines()
    got = {}
    for i, l in enumerate(lines):
        s = re.sub(r'\s+', ' ', l).strip()
        m = re.match(r'^(?:주식|채권|대체)?\s*(미국|유럽|일본|중국|인도|한국|선진|원유|금|리츠)\s+(\d)\s+(\d)\b', s)
        if not m:
            continue
        name = m.group(1)
        key = '한국(채권)' if (name == '한국' and '한국' in got) else name
        if key in got:
            continue
        block = [lines[i - 1] if i else '', lines[i], lines[i + 1] if i + 1 < len(lines) else '']
        cols = [_dcol(x, x.index('▪')) for x in block if '▪' in x]
        col = min(cols) if cols else None
        # 점수 줄에서는 자산군 이름과 점수 두 개를 걷어낸다
        head = re.sub(r'^(?:\s*(?:주식|채권|대체))?\s*' + name + r'\s+\d\s+\d', '', block[1])
        left, right = [], []
        for j, x in enumerate(block):
            src = head if j == 1 else x
            if col is None:
                left.append(src.strip())
                continue
            a, b = _dsplit(src, col)
            left.append(a.strip())
            right.append(b.replace('▪', ' ').strip())
        opinion = ' '.join(p for p in left if p)
        detail = ' '.join(p for p in right if p)
        got[key] = (re.sub(r'\s+', ' ', opinion).strip(), re.sub(r'\s+', ' ', detail).strip())
    return got


def skeleton_md(meta, txt, cands):
    return f"""# {meta['title']}

| 항목 | 내용 |
|---|---|
| doc_id | {meta['doc_id']} |
| 발행 | KB국민은행 WM고객그룹 WM투자상품부 · {meta['tier']} |
| 발행일 | {meta['pub_date']} |
| 분량 | {meta['pages']}쪽 |
| 원본 | {meta['orig_name']} |

## 한 줄 시각

TODO — 강세/중립/약세 + 근거 한 마디

## 핵심 숫자 (자동 추출 — 쪽수는 확인해서 채운다)

{meta['numbers'] or 'TODO'}

## 내 유니버스 연결

자동 후보: {', '.join(cands) if cands else '없음'}
TODO — 실제로 의견이 실린 종목만 남기고, 차트 라벨 수준이면 그렇게 적는다.

## 매크로

TODO — macro_series.csv의 계열명으로만 (cpi · fedfunds · t10y · t3m · unemp · umcsent · durables · permit · wti)

## 시트와의 충돌

TODO

## 인용 주의

원문에 무단 배포·복사 금지 문구가 있다. 사내 참고용. 「행내한」 표시 페이지는 인용하지 않는다.
"""


def ingest():
    uni = universe()
    idx = read_rows(INDEX, INDEX_COLS)
    known = {r['sha256'] for r in idx}
    pend = sorted(f for f in os.listdir(INBOX) if f.lower().endswith('.pdf')) if os.path.isdir(INBOX) else []
    print(f'받은원본 {len(pend)}건')
    new_idx, new_house = [], []
    for fn in pend:
        src = f'{INBOX}/{fn}'
        txt = text_of(src)
        if len(txt.strip()) < 200:
            os.makedirs(FAIL, exist_ok=True)
            os.rename(src, f'{FAIL}/{fn}')
            print(f'  ⚠ 본문 추출 실패 → _추출실패/{fn}')
            continue
        tier, title, slug = classify(txt)
        if not tier:
            print(f'  ⚠ 종류를 못 가렸다(사람이 정한다): {fn}')
            continue
        d = pub_date_of(src)
        h = sha16(src)
        if h in known:
            print(f'  · 이미 색인에 있다(해시 일치): {fn}')
            continue
        pages = int(re.search(r'Pages:\s+(\d+)', sh(['pdfinfo', src])).group(1))
        newname = f'{d.isoformat()}_{tier}_{slug}.pdf'
        ydir = f'{RES}/{d.year}'
        os.makedirs(ydir, exist_ok=True)
        os.rename(src, f'{ydir}/{newname}')
        meta = {'doc_id': f"KB-{d.strftime('%Y%m%d')}-{ {'일간': 'D', '주간': 'W', '월간': 'M'}[tier] }",
                'title': title, 'tier': tier, 'pub_date': d.isoformat(), 'pages': pages,
                'orig_name': fn, 'numbers': numbers_of(txt)}
        cands = ticker_candidates(txt, uni)
        md = f'{ydir}/{newname[:-4]}.md'
        if not os.path.exists(md):
            open(md, 'w', encoding='utf-8').write(skeleton_md(meta, txt, cands))
        new_idx.append({'doc_id': meta['doc_id'], 'source': 'KB', 'tier': tier, 'pub_date': meta['pub_date'],
                        'title': title, 'file': f'KB/{d.year}/{newname}', 'orig_name': fn,
                        'tickers': '', 'macro_tags': '', 'themes': '', 'view': 'TODO',
                        'key_numbers': meta['numbers'], 'conflict': '',
                        'ingested_on': dt.date.today().isoformat(), 'sha256': h})
        print(f'  → {newname}  (종목 후보: {", ".join(cands) or "없음"})')
        if tier == '월간':
            new_house += house_rows(f'{ydir}/{newname}', meta)
    if new_idx:
        append_rows(INDEX, INDEX_COLS, new_idx)
    if new_house:
        append_rows(HOUSE, HOUSE_COLS, new_house)
    chk('색인 열 수가 15개다', len(INDEX_COLS), 15)
    rows = read_rows(INDEX, INDEX_COLS)
    chk('색인에 중복 해시가 없다', len({r['sha256'] for r in rows}), len(rows))
    chk('색인 파일이 모두 실재한다', all(os.path.exists(f"{ROOT}/08_외부리서치/{r['file']}") for r in rows), True)
    print(f'\n색인 {len(rows)}줄 · 새로 {len(new_idx)}줄 · House View 새로 {len(new_house)}줄')
    print(f'  OK {OK} · NG {NG}')
    return NG


def house_rows(pdf, meta):
    got = parse_house_view(text_of(pdf, 3, 3))
    rows = []
    for big, name in HV_ROWS:
        key = '한국(채권)' if (big == '채권' and name == '한국') else name
        if key not in got:
            print(f'  ⚠ House View에서 {big}/{name}을 못 찾았다')
            continue
        opinion, detail = got[key]
        sc = parse_scores(text_of(pdf, 3, 3), key)
        rows.append({'doc_id': meta['doc_id'], 'pub_date': meta['pub_date'],
                     '대상월': meta['title'].split()[-1], '대분류': big, '자산군': name,
                     '단기점수': sc[0], '장기점수': sc[1], '투자의견': opinion, '주요내용': detail,
                     '적재일': dt.date.today().isoformat()})
    print(f'  House View {len(rows)}행 ({meta["doc_id"]})')
    return rows


def parse_scores(txt, key):
    name = '한국' if key == '한국(채권)' else key
    seen = 0
    for l in txt.splitlines():
        s = re.sub(r'\s+', ' ', l).strip()
        m = re.match(rf'^(?:주식|채권|대체)?\s*{name}\s+(\d)\s+(\d)\b', s)
        if m:
            seen += 1
            if key != '한국(채권)' or seen == 2:
                return int(m.group(1)), int(m.group(2))
    return '', ''


def houseview_only():
    idx = {r['file']: r for r in read_rows(INDEX, INDEX_COLS)}
    have = {r['doc_id'] for r in read_rows(HOUSE, HOUSE_COLS)}
    rows = []
    for f, r in sorted(idx.items()):
        if r['tier'] != '월간' or r['doc_id'] in have:
            continue
        pdf = f"{ROOT}/08_외부리서치/{f}"
        rows += house_rows(pdf, {'doc_id': r['doc_id'], 'pub_date': r['pub_date'], 'title': r['title']})
    if rows:
        append_rows(HOUSE, HOUSE_COLS, rows)
    all_rows = read_rows(HOUSE, HOUSE_COLS)
    chk('House View 자산군 11종이 호별로 모두 있다',
        all(len([r for r in all_rows if r['doc_id'] == d]) == 11 for d in {r['doc_id'] for r in all_rows}), True)
    chk('점수가 1~5 범위다', all(1 <= int(r['단기점수']) <= 5 and 1 <= int(r['장기점수']) <= 5 for r in all_rows), True)
    print(f'\nHouse View {len(all_rows)}행 (새로 {len(rows)}행)')
    print(f'  OK {OK} · NG {NG}')
    return NG


def houseview_diff():
    """전월비 변화 보기 — 점수가 그대로여도 투자 의견 문장이 바뀌면 그게 신호다."""
    rows = read_rows(HOUSE, HOUSE_COLS)
    if not rows:
        print('kb_house_view.csv가 비어 있다')
        return 0
    issues = sorted({(r['pub_date'], r['doc_id']) for r in rows})
    if len(issues) < 2:
        print(f'호가 {len(issues)}개뿐이라 비교할 것이 없다')
        return 0
    (pd0, d0), (pd1, d1) = issues[-2], issues[-1]
    key = lambda r: (r['대분류'], r['자산군'])
    a = {key(r): r for r in rows if r['doc_id'] == d0}
    b = {key(r): r for r in rows if r['doc_id'] == d1}
    print(f'{d0}({pd0}) → {d1}({pd1})\n')
    for k in [kk for kk in a if kk in b]:
        o, n = a[k], b[k]
        sc = ('점수 그대로' if (o['단기점수'], o['장기점수']) == (n['단기점수'], n['장기점수'])
              else f"점수 {o['단기점수']}/{o['장기점수']} → {n['단기점수']}/{n['장기점수']}")
        print(f"[{k[0]}/{k[1]}] {sc}")
        if o['투자의견'] != n['투자의견']:
            print(f"   이전: {o['투자의견']}")
            print(f"   이번: {n['투자의견']}")
    return 0


if __name__ == '__main__':
    if '--diff' in sys.argv:
        sys.exit(houseview_diff())
    sys.exit(1 if (houseview_only() if '--houseview' in sys.argv else ingest()) else 0)
