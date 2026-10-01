# -*- coding: utf-8 -*-
"""IR 본문 수집 — 회사가 낸 원문(10-K·10-Q·실적발표 8-K / 決算短信·決算説明資料)을 텍스트로 레포에 둔다 (2026-09-26 A8 신설).

★ 왜
  사업질 채점과 심층분석은 원문을 읽어야 하는데, Cowork 세션·데스크톱은 SEC와 회사 IR에 닿지 못한다(프록시 · 실측).
  GitHub Actions만 닿는다. 그래서 시세·공시·팩트와 같은 방식으로 **Actions가 원문 텍스트를 레포에 두고**, 세션은 그걸 읽어
  초안을 만든다. 사람이 PDF를 찾아 올리던 자리가 없어진다.

★ 무엇을
  미국(SEC, universe_members.csv의 cik): submissions JSON에서 최신 10-K · 최신 10-Q · 최신 실적 8-K(항목 2.02, EX-99 첨부)를 골라
    본문 HTML을 받아 텍스트로. 종목당 그 셋만 두고 이전 판은 지운다(레포 크기 — 같은 form의 옛 파일은 교체).
  도쿄·서울(ops/ledgers/ir_sources.csv의 ir_url): IR 페이지에서 決算短信·決算説明 PDF 링크를 찾아 최신 2개를 받아 pdfplumber로 텍스트로.
    글자가 거의 없으면(스캔본) OCR이 있으면 돌리고, 없으면 「scan_needs_ocr」로 남긴다. ir_url이 비면 「ir_url 없음」 — 사람이 채운다.
  결과: ops/ir/<TICKER>/<YYYY-MM-DD>_<종류>.txt.gz + ops/ir/ir_index.csv(티커·시장·종류·기간·접수일·출처 URL·파일·글자수·상태).

★ 한 종목이 CIK 둘일 때 (지주회사 전환 · XOM이 첫 사례)
  ops/facts/cik_predecessors.csv(collect_facts.py와 같은 파일·같은 읽기 함수)에 이전 CIK가 적힌 종목은 두 CIK의 submissions를 모두 받아,
  종류별로 접수일(filed)이 가장 늦은 것을 고른다(동률이면 현재 CIK). URL은 그 문서를 찾은 CIK로 만든다.
  이전 법인에만 10-K가 있어 XOM 색인에 10-K가 없었다. 이전 CIK 요청은 재시도하고, 끝내 실패하면 현재 CIK 문서는 그대로 저장하고
  색인에 doc_type이 빈 「pred_submissions 실패」 줄을 남긴다(종료코드는 0). 같은 종목이 다음에 성공하면 그 줄은 지워진다.

★ 하지 않는 것
  · 요약·판단하지 않는다. 텍스트만 둔다.
  · 링크를 추측해 만들지 않는다 — IR 페이지에 실제로 있는 링크만 따라간다. 못 찾으면 그렇게 적는다.
  · 원문을 레포에 통째로 쌓지 않는다 — 종류별 최신만.

★ 쓰는 법
  python3 tools/collect_ir.py --self-test
  python3 tools/collect_ir.py --members ops/ledgers/universe_members.csv --sources ops/ledgers/ir_sources.csv --out ops/ir [--limit 3] [--only US|JP] [--ticker XOM]
"""
import argparse, csv, datetime as dt, gzip, html, io, json, os, re, sys, time, urllib.request, urllib.parse, urllib.error
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect_facts import fetch_with_retry, load_predecessors  # noqa: E402  (이전 CIK 읽기·재시도는 한 벌만 둔다)

UA = "multica-quant-ops ir-text collector (shin.buheon@classmethod.jp)"
SLEEP = 0.2
INDEX_COLS = ['ticker', 'market', 'doc_type', 'period', 'filed', 'source_url', 'file', 'chars', 'fetched_on', 'status']
OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


# ───────────────────────── HTTP
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"


def get(url, binary=False, timeout=60, browser=False, _retry=2):
    # SEC는 연락처가 든 UA를 요구한다. 회사 IR 사이트는 반대로 봇 UA를 막는 곳이 있어(TDK 403) 브라우저형 UA를 쓴다.
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA if browser else UA, "Accept": "*/*"})
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code == 429 and _retry > 0:          # 富士通 429 — 잠깐 쉬고 다시
            time.sleep(8); return get(url, binary, timeout, browser, _retry - 1)
        raise
    with resp:
        raw = resp.read()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        if binary:
            return raw
        enc = 'utf-8'
        ct = resp.headers.get('Content-Type', '')
        m = re.search(r'charset=([\w-]+)', ct)
        if m:
            enc = m.group(1)
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            return raw.decode('utf-8', errors='replace')


# ───────────────────────── HTML → 텍스트
class _Text(HTMLParser):
    SKIP = {'script', 'style', 'head', 'title', 'ix:header'}   # ix:header = 인라인 XBRL 숨은 머리(화면에 안 보이는 태그 덩어리 — AAPL 10-Q 첫머리 「false2026Q3…」)
    BLOCK = {'p', 'div', 'br', 'tr', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'table', 'section'}

    def __init__(self):
        super().__init__(); self.out = []; self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP: self.skip += 1
        if tag in self.BLOCK: self.out.append('\n')
        if tag == 'td': self.out.append(' | ')
    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip: self.skip -= 1
        if tag in self.BLOCK: self.out.append('\n')
    def handle_data(self, data):
        if not self.skip: self.out.append(data)


def html_to_text(s):
    p = _Text(); p.feed(s)
    t = html.unescape(''.join(p.out))
    t = re.sub(r'[ \t\xa0]+', ' ', t)
    t = re.sub(r'\n\s*\n+', '\n\n', t)
    return t.strip()


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []; self._href = None; self._txt = []
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            d = dict(attrs); self._href = d.get('href'); self._txt = []
    def handle_data(self, data):
        if self._href is not None: self._txt.append(data)
    def handle_endtag(self, tag):
        if tag == 'a' and self._href is not None:
            self.links.append((self._href, ' '.join(''.join(self._txt).split()))); self._href = None


def find_links(page_html, base_url):
    p = _Links(); p.feed(page_html)
    return [(urllib.parse.urljoin(base_url, h), t) for h, t in p.links if h]


# ───────────────────────── 저장
def save_text(out_dir, ticker, stem, text):
    d = os.path.join(out_dir, ticker); os.makedirs(d, exist_ok=True)
    path = os.path.join(d, stem + '.txt.gz')
    with gzip.open(path, 'wt', encoding='utf-8') as f:
        f.write(text)
    return path


def drop_older(out_dir, ticker, doc_type, keep_path):
    """같은 종류의 옛 파일은 지운다(종류별 최신만 둔다)."""
    d = os.path.join(out_dir, ticker)
    if not os.path.isdir(d):
        return
    for n in os.listdir(d):
        p = os.path.join(d, n)
        if n.endswith(f'_{doc_type}.txt.gz') and os.path.abspath(p) != os.path.abspath(keep_path):
            os.remove(p)


# ───────────────────────── 미국 (SEC)
def sec_pick(doc):
    """submissions JSON → {'10-K': (accn, filed, report, primary), '10-Q': ..., '8-K-ER': ...} 최신 각 1건."""
    r = (doc.get('filings') or {}).get('recent') or {}
    forms, accns, fileds, reports, prims, items = (r.get(k) or [] for k in ('form', 'accessionNumber', 'filingDate', 'reportDate', 'primaryDocument', 'items'))
    pick = {}
    for i, f in enumerate(forms):
        key = None
        if f in ('10-K', '10-Q', '20-F', '40-F'):
            key = f
        elif f == '8-K' and '2.02' in (items[i] if i < len(items) else ''):
            key = '8-K-ER'
        if key and key not in pick:            # recent는 최신순
            pick[key] = (accns[i], fileds[i] if i < len(fileds) else '', reports[i] if i < len(reports) else '', prims[i] if i < len(prims) else '')
    return pick


def merge_picks(picks):
    """[(cik10, pick)…] (현재 CIK가 먼저) → {종류: (accn, filed, report, primary, cik10)}. 종류별 filed가 가장 늦은 것, 동률이면 앞(현재 CIK)."""
    out = {}
    for cik, pick in picks:
        for key, (accn, filed, report, prim) in pick.items():
            if key not in out or filed > out[key][1]:
                out[key] = (accn, filed, report, prim, cik)
    return out


def sec_doc_url(cik10, accn, name):
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik10)}/{accn.replace('-', '')}/{name}"


def sec_exhibit_99(cik10, accn, fetch_json, primary=None):
    """8-K 폴더 index.json에서 EX-99(실적 보도자료) 파일명을 찾는다. 없으면 None."""
    try:
        idx = fetch_json(f"https://www.sec.gov/Archives/edgar/data/{int(cik10)}/{accn.replace('-', '')}/index.json")
    except Exception:
        return None
    items = (idx.get('directory') or {}).get('item', [])
    names = [it.get('name', '') for it in items]
    for n in names:
        if re.search(r'ex(hibit)?[-_]?99', n, re.I) and n.lower().endswith(('.htm', '.html')):   # ex99-1 · ex991 · exhibit991 · xex991
            return n
    # 이름 규칙이 다른 회사(ABT·LLY·XOM…): 본문(8-K 자체)이 아닌 htm 중 가장 큰 것이 보도자료다 — 12건 실측(2026-09-26)
    htm = [(int(it.get('size') or 0), it['name']) for it in items
           if it.get('name', '').lower().endswith(('.htm', '.html')) and not re.search(r'index', it['name'], re.I)]
    htm = [(sz, n) for sz, n in htm if primary is None or n != primary]
    return max(htm)[1] if htm else None


def collect_us(members, out_dir, fetch_json, fetch_text, today, limit=None, log=print, preds=None, sleep_fn=time.sleep):
    rows = []
    done = 0
    for m in members:
        if limit and done >= limit:
            break
        t, cik = m['ticker'], (m.get('cik') or '').zfill(10)
        if not cik.strip('0'):
            rows.append(dict(ticker=t, market='US', doc_type='', period='', filed='', source_url='', file='', chars='', fetched_on=today, status='cik 없음'))
            continue
        try:
            doc = fetch_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
        except Exception as e:
            rows.append(dict(ticker=t, market='US', doc_type='', period='', filed='', source_url='', file='', chars='', fetched_on=today, status=f'submissions 실패: {str(e)[:60]}'))
            continue
        picks = [(cik, sec_pick(doc))]
        for pc in (preds or {}).get(t, []):
            try:
                pdoc = fetch_with_retry(lambda c: fetch_json(f"https://data.sec.gov/submissions/CIK{c}.json"), pc, sleep=sleep_fn)
            except Exception as e:
                rows.append(dict(ticker=t, market='US', doc_type='', period='', filed='', source_url='', file='', chars='', fetched_on=today, status=f'pred_submissions 실패: {pc} {str(e)[:50]}'))
                continue
            picks.append((pc, sec_pick(pdoc)))
        pick = merge_picks(picks)
        if not pick:
            rows.append(dict(ticker=t, market='US', doc_type='', period='', filed='', source_url='', file='', chars='', fetched_on=today, status='정기보고 없음'))
        for key, (accn, filed, report, prim, dcik) in pick.items():
            name = prim
            if key == '8-K-ER':
                name = sec_exhibit_99(dcik, accn, fetch_json, prim) or prim
            url = sec_doc_url(dcik, accn, name)
            try:
                text = html_to_text(fetch_text(url))
            except Exception as e:
                rows.append(dict(ticker=t, market='US', doc_type=key, period=report, filed=filed, source_url=url, file='', chars='', fetched_on=today, status=f'받기 실패: {str(e)[:60]}'))
                continue
            stem = f"{filed}_{key}"
            path = save_text(out_dir, t, stem, text)
            drop_older(out_dir, t, key, path)
            rows.append(dict(ticker=t, market='US', doc_type=key, period=report, filed=filed, source_url=url,
                             file=os.path.relpath(path, out_dir).replace(os.sep, '/'), chars=len(text), fetched_on=today,
                             status='ok' if len(text) > 2000 else 'short'))
            time.sleep(SLEEP)
        done += 1
        log(f"  {t}: {' · '.join(pick)}")
    return rows


# ───────────────────────── 도쿄·서울 (IR 페이지)
# 회사마다 이름이 다르다 — 味の素 決算短信 · トヨタ 決算要旨/決算報告 · 信越 "Consolitated(원문 오타) Financial Results". 넓게 잡고 PDF만 받는다.
JP_KEYS = re.compile(r'決算短信|決算説明|決算補足|決算要旨|決算報告|決算概要|決算資料|決算発表|Financial Results|Earnings|Results Presentation|Consoli[dt]ated', re.I)
TANSHIN = re.compile(r'短信|要旨|概要|Financial Results|Consoli[dt]ated|Earnings Release', re.I)


def pdf_to_text(raw):
    try:
        import pdfplumber
    except ImportError:
        return None, 'pdfplumber 없음'
    try:
        with pdfplumber.open(io.BytesIO(raw)) as pdf:
            pages = [(p.extract_text() or '') for p in pdf.pages[:80]]
        return '\n\n'.join(pages), ''
    except Exception as e:
        return None, f'pdf 실패: {str(e)[:60]}'


def collect_ir_pages(sources, out_dir, fetch_text, fetch_bin, today, limit=None, log=print):
    rows = []
    done = 0
    for s in sources:
        if limit and done >= limit:
            break
        t, mk, url = s['ticker'], s.get('market', 'JP'), (s.get('ir_url') or '').strip()
        if not url:
            rows.append(dict(ticker=t, market=mk, doc_type='', period='', filed='', source_url='', file='', chars='', fetched_on=today, status='ir_url 없음 — ir_sources.csv에 IR 페이지 주소를 적어 주십시오'))
            continue
        try:
            page = fetch_text(url)
        except Exception as e:
            rows.append(dict(ticker=t, market=mk, doc_type='', period='', filed='', source_url=url, file='', chars='', fetched_on=today, status=f'IR 페이지 실패: {str(e)[:60]}'))
            continue
        # .pdf로 끝나는 링크를 먼저, 그다음 글자가 맞는 링크(다운로드 핸들러형)도 후보 — 받은 뒤 %PDF 매직으로 가른다
        links = find_links(page, url)
        cands = [(h, tx) for h, tx in links if h.lower().split('?')[0].endswith('.pdf') and (JP_KEYS.search(tx) or JP_KEYS.search(h))]
        cands += [(h, tx) for h, tx in links if not h.lower().split('?')[0].endswith('.pdf') and JP_KEYS.search(tx) and not h.startswith(('mailto:', 'javascript:'))]
        if not cands:
            rows.append(dict(ticker=t, market=mk, doc_type='', period='', filed='', source_url=url, file='', chars='', fetched_on=today, status='PDF 링크 못 찾음 — 페이지 구조를 사람이 확인'))
            done += 1
            continue
        # 종류별 첫 링크(페이지는 최신순이 관례) — 같은 종류를 두 번 받아 옛 것이 남는 일을 막는다
        seen = {}
        for h, tx in cands:
            kind = '決算短信' if TANSHIN.search(tx + ' ' + h) else '決算説明'
            if kind in seen or len(seen) >= 2:
                continue
            seen[kind] = h
            try:
                raw = fetch_bin(h)
            except Exception as e:
                rows.append(dict(ticker=t, market=mk, doc_type=kind, period='', filed='', source_url=h, file='', chars='', fetched_on=today, status=f'PDF 받기 실패: {str(e)[:60]}'))
                continue
            if not raw[:5].startswith(b'%PDF'):
                rows.append(dict(ticker=t, market=mk, doc_type=kind, period='', filed='', source_url=h, file='', chars='', fetched_on=today, status='PDF 아님(HTML 페이지) — 한 단계 더 들어가야 함'))
                continue
            text, why = pdf_to_text(raw)
            if text is None:
                rows.append(dict(ticker=t, market=mk, doc_type=kind, period='', filed='', source_url=h, file='', chars='', fetched_on=today, status=why))
                continue
            status = 'ok' if len(text.strip()) > 500 else 'scan_needs_ocr'
            path = save_text(out_dir, t, f"{today}_{kind}", text)
            drop_older(out_dir, t, kind, path)
            rows.append(dict(ticker=t, market=mk, doc_type=kind, period='', filed='', source_url=h,
                             file=os.path.relpath(path, out_dir).replace(os.sep, '/'), chars=len(text), fetched_on=today, status=status))
            time.sleep(SLEEP)
        done += 1
        log(f"  {t}: PDF {len(seen)}건")
    return rows


# ───────────────────────── 색인
def write_index(out_dir, rows):
    """종목·종류별 최신 한 줄만 남긴다(이전 색인과 병합)."""
    path = os.path.join(out_dir, 'ir_index.csv')
    old = list(csv.DictReader(open(path, encoding='utf-8-sig'))) if os.path.exists(path) else []
    merged = {}
    have = {r['ticker'] for r in rows if r['doc_type']}
    old = [r for r in old if r['doc_type'] or r['ticker'] not in have]   # 옛 실패·사유 줄은 같은 종목이 문서를 받으면 지운다
    for r in old + rows:
        merged[(r['ticker'], r['doc_type'])] = r
    out = sorted(merged.values(), key=lambda r: (r['ticker'], r['doc_type']))
    os.makedirs(out_dir, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=INDEX_COLS, lineterminator='\n'); w.writeheader(); w.writerows(out)
    return out


# ───────────────────────── 자체검사
def self_test():
    import tempfile
    print('■ 자체검사')
    chk('HTML → 텍스트 (태그·스크립트 제거, 블록 줄바꿈)', html_to_text('<html><head><title>x</title><script>1</script></head><body><p>Revenue&nbsp;grew</p><div>10%</div></body></html>'), 'Revenue grew\n\n10%')
    chk('인라인 XBRL 숨은 머리(ix:header)는 버린다', html_to_text('<body><div><ix:header>false2026Q3hidden</ix:header></div><p>Body</p></body>'), 'Body')
    doc = {'filings': {'recent': {'form': ['8-K', '10-Q', '8-K', '10-K', '10-Q'], 'accessionNumber': ['a1', 'a2', 'a3', 'a4', 'a5'],
                                  'filingDate': ['2026-08-01', '2026-07-30', '2026-05-01', '2026-02-01', '2025-11-01'],
                                  'reportDate': ['2026-07-31', '2026-06-30', '2026-04-30', '2025-12-31', '2025-09-30'],
                                  'primaryDocument': ['k1.htm', 'q1.htm', 'k2.htm', 'y1.htm', 'q0.htm'], 'items': ['2.02,9.01', '', '5.02', '', '']}}}
    p = sec_pick(doc)
    chk('종류별 최신 1건 (10-K·10-Q·실적 8-K)', {k: v[0] for k, v in p.items()}, {'8-K-ER': 'a1', '10-Q': 'a2', '10-K': 'a4'})
    chk('항목 2.02가 아닌 8-K는 안 고른다', 'a3' in [v[0] for v in p.values()], False)
    chk('SEC 문서 URL', sec_doc_url('0000320193', '0000320193-26-000001', 'x.htm'), 'https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/x.htm')
    links = find_links('<a href="/ir/2026/tanshin_2q.pdf">2027年3月期 第2四半期 決算短信</a><a href="news.html">ニュース</a>', 'https://ex.co.jp/ir/')
    chk('IR 페이지 링크는 절대 URL로', links[0][0], 'https://ex.co.jp/ir/2026/tanshin_2q.pdf')
    with tempfile.TemporaryDirectory() as td:
        def fj(url):
            if 'submissions' in url: return doc
            return {'directory': {'item': [{'name': 'ex99-1.htm'}, {'name': 'k1.htm'}]}}
        def ft(url):
            return '<html><body>' + ('<p>Exhibit 99.1 Results</p>' if 'ex99' in url else '<p>Body</p>') + ' x' * 1500 + '</body></html>'
        rows = collect_us([{'ticker': 'AAA', 'cik': '320193'}, {'ticker': 'NOCIK', 'cik': ''}], td, fj, ft, '2026-09-26', log=lambda *_: None)
        chk('미국: 3종류 저장 + cik 없는 종목은 사유', [r['status'] for r in rows], ['ok', 'ok', 'ok', 'cik 없음'])
        er = next(r for r in rows if r['doc_type'] == '8-K-ER')
        chk('실적 8-K는 EX-99 첨부를 받는다', er['source_url'].endswith('ex99-1.htm'), True)
        chk('EX-99 이름이 없으면 본문이 아닌 가장 큰 htm을 첨부로 본다',
            sec_exhibit_99('320193', 'a1', lambda u: {'directory': {'item': [{'name': 'k1.htm', 'size': '9000'}, {'name': 'a-pressrelease.htm', 'size': '40000'}, {'name': 'x-index.htm', 'size': '99999'}]}}, primary='k1.htm'), 'a-pressrelease.htm')
        chk('파일이 gz로 저장된다', os.path.exists(os.path.join(td, 'AAA', '2026-08-01_8-K-ER.txt.gz')), True)
        save_text(td, 'AAA', '2025-11-01_10-Q', 'old'); drop_older(td, 'AAA', '10-Q', os.path.join(td, 'AAA', '2026-07-30_10-Q.txt.gz'))
        chk('같은 종류의 옛 파일은 지운다', os.path.exists(os.path.join(td, 'AAA', '2025-11-01_10-Q.txt.gz')), False)
        def ft2(url):
            return '<a href="/ir/t.pdf">決算短信</a><a href="/ir/s.pdf">決算説明資料</a>'
        rows2 = collect_ir_pages([{'ticker': '6501', 'market': 'JP', 'ir_url': 'https://ex.co.jp/ir/'}, {'ticker': '7203', 'market': 'JP', 'ir_url': ''}],
                                 td, ft2, lambda u: b'%PDF-fake', '2026-09-26', log=lambda *_: None)
        chk('도쿄: ir_url 없으면 사유', rows2[-1]['status'].startswith('ir_url 없음'), True)
        chk('도쿄: PDF 2개를 찾는다 (pdfplumber 없으면 그 사유)', [r['doc_type'] for r in rows2[:2]], ['決算短信', '決算説明'])
        idx = write_index(td, rows + rows2)
        idx2 = write_index(td, rows[:1])
        chk('색인은 종목·종류별 한 줄로 병합된다', len(idx), len(idx2))
    # 한 종목 CIK 둘 (XOM 모양) — 합성 JSON
    def sdoc(forms, accns, fileds, reports, prims, items):
        return {'filings': {'recent': {'form': forms, 'accessionNumber': accns, 'filingDate': fileds, 'reportDate': reports, 'primaryDocument': prims, 'items': items}}}
    cur = sdoc(['10-Q', '8-K'], ['c-q', 'c-8k'], ['2026-08-03', '2026-07-31'], ['2026-06-30', '2026-07-31'], ['cq.htm', 'c8.htm'], ['', '2.02'])
    old = sdoc(['10-K', '10-Q'], ['o-k', 'o-q'], ['2026-02-18', '2026-05-01'], ['2025-12-31', '2026-03-31'], ['ok.htm', 'oq.htm'], ['', ''])
    mp = merge_picks([('0002115436', sec_pick(cur)), ('0000034088', sec_pick(old))])
    chk('두 CIK: 10-K는 이전 CIK, 10-Q·8-K는 더 늦은 현재 CIK', {k: (v[0], v[4]) for k, v in mp.items()},
        {'10-Q': ('c-q', '0002115436'), '8-K-ER': ('c-8k', '0002115436'), '10-K': ('o-k', '0000034088')})
    tie = merge_picks([('A', sec_pick(sdoc(['10-K'], ['a'], ['2026-01-01'], ['x'], ['a.htm'], ['']))), ('B', sec_pick(sdoc(['10-K'], ['b'], ['2026-01-01'], ['x'], ['b.htm'], [''])))])
    chk('접수일 동률이면 현재 CIK(앞)', tie['10-K'][4], 'A')
    with tempfile.TemporaryDirectory() as td:
        seen = []
        def fj2(url):
            seen.append(url)
            if 'CIK0000034088.json' in url:
                return old
            if 'CIK0002115436.json' in url:
                return cur
            return {'directory': {'item': [{'name': 'ex99-1.htm'}]}}
        def ft3(url):
            return '<html><body>' + ' x' * 1500 + '</body></html>'
        r3 = collect_us([{'ticker': 'XOM', 'cik': '2115436'}], td, fj2, ft3, '2026-10-01', preds={'XOM': ['0000034088']}, log=lambda *_: None)
        chk('XOM: 10-K·10-Q·8-K-ER 3종류가 ok', sorted((r['doc_type'], r['status']) for r in r3), [('10-K', 'ok'), ('10-Q', 'ok'), ('8-K-ER', 'ok')])
        chk('10-K URL은 이전 CIK, 10-Q URL은 현재 CIK 아래', {r['doc_type']: r['source_url'].split('/data/')[1].split('/')[0] for r in r3}, {'10-K': '34088', '10-Q': '2115436', '8-K-ER': '2115436'})
        chk('10-K 원문 파일이 저장된다', os.path.exists(os.path.join(td, 'XOM', '2026-02-18_10-K.txt.gz')), True)
        def fj3(url):
            if 'CIK0000034088.json' in url:
                raise OSError('403')
            return cur
        r4 = collect_us([{'ticker': 'XOM', 'cik': '2115436'}], td, fj3, ft3, '2026-10-01', preds={'XOM': ['0000034088']}, log=lambda *_: None, sleep_fn=lambda *_: None)
        chk('이전 CIK 실패: 현재 CIK 문서는 받고 사유 줄이 남는다', ([r['doc_type'] for r in r4 if r['status'] == 'ok'], [r['status'].split(' ')[0] for r in r4 if not r['doc_type']]), (['10-Q', '8-K-ER'], ['pred_submissions']))
        write_index(td, r4)
        idx3 = write_index(td, r3)
        chk('다음 실행이 성공하면 옛 실패 줄이 색인에서 사라진다', [r['doc_type'] for r in idx3 if r['ticker'] == 'XOM'], ['10-K', '10-Q', '8-K-ER'])
        r5 = collect_us([{'ticker': 'AAA', 'cik': '320193'}], td, lambda u: cur, ft3, '2026-10-01', preds=None, log=lambda *_: None)
        chk('매핑 없는 종목은 지금과 같다(현재 CIK만)', sorted(r['doc_type'] for r in r5), ['10-Q', '8-K-ER'])
    print(f'  OK {OK} · NG {NG}')
    return NG == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--members', default='ops/ledgers/universe_members.csv')
    ap.add_argument('--sources', default='ops/ledgers/ir_sources.csv')
    ap.add_argument('--out', default='ops/ir')
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--only', choices=['US', 'JP'], default=None)
    ap.add_argument('--ticker', default='', help='이 종목만 (쉼표로 여러 개, 미국 SEC)')
    ap.add_argument('--predecessors', default='ops/facts/cik_predecessors.csv')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    today = dt.date.today().isoformat()
    fj = lambda u: json.loads(get(u))
    rows = []
    if a.only in (None, 'US'):
        members = [r for r in csv.DictReader(open(a.members, encoding='utf-8-sig')) if r.get('status', 'active') == 'active']
        preds, warns = load_predecessors(a.predecessors, [(r['ticker'].strip(), (r.get('cik') or '').strip().zfill(10)) for r in members if (r.get('cik') or '').strip()])
        for w in warns:
            print(f'  ⚠ {w}')
        want = {t.strip() for t in a.ticker.split(',') if t.strip()}
        if want:
            members = [r for r in members if r['ticker'] in want]
            if want - {r['ticker'] for r in members}:
                sys.exit(f"--ticker: 명단에 없는 종목 {sorted(want - {r['ticker'] for r in members})}")
        print(f"■ 미국 {len(members)}종목 (SEC) · 이전 CIK 매핑 {sum(1 for r in members if r['ticker'] in preds)}종목")
        rows += collect_us(members, a.out, fj, get, today, a.limit, preds=preds)
    if a.only in (None, 'JP') and not a.ticker and os.path.exists(a.sources):
        sources = list(csv.DictReader(open(a.sources, encoding='utf-8-sig')))
        print(f"■ IR 페이지 {len(sources)}종목")
        rows += collect_ir_pages(sources, a.out, lambda u: get(u, browser=True), lambda u: get(u, binary=True, browser=True), today, a.limit)
    idx = write_index(a.out, rows)
    from collections import Counter
    c = Counter(r['status'].split(' ')[0].split(':')[0] for r in rows)
    print(f"■ 이번 실행 {len(rows)}건 · " + ' · '.join(f'{k} {v}' for k, v in c.most_common()) + f" · 색인 {len(idx)}줄 → {a.out}/ir_index.csv")


if __name__ == '__main__':
    main()
