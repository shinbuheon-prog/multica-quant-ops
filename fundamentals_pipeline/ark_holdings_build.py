#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ARK Holdings 통합 빌더 (multica-quant-ops / AI투자시스템)

ark-funds.com 공식 Holdings PDF 7개(ARKK/ARKW/ARKG/ARKF/ARKQ/ARKVX/ARKX)를 파싱해:
  1) holdings JSON (검증 포함)
  2) 미국주식 GAS용 Apps Script (ark_gas_template.gs 의 __DATA__ 치환)
  3) 유니버스 대조 리포트 (--universe 지정 시)
를 생성한다.

사용:
  python ark_holdings_build.py --pdf-dir <PDF폴더> --out-dir <출력폴더> \
      [--universe sheet_export.csv|tickers.txt] [--template ark_gas_template.gs]

검증 규칙 (실패 시 비정상 종료 — 조용한 누락 방지):
  - 펀드별 비중 합계 99.5~100.5% 범위
  - Bloomberg 거래소 코드(UQ/UW/UN 등)가 티커로 잡히면 보정
  - ARKVX는 CUSIP 있는 행만 티커 인정 (비상장 사명 오파싱 방지)
  - 6개 펀드 전부 존재해야 함 (--allow-missing 으로 완화 가능)

주의: 이 스크립트는 세션(리눅스) 실행용 보관본. 로컬 PC 실행을 전제하지 않는다.
"""
import argparse, json, re, sys, os, datetime

try:
    import pdfplumber
except ImportError:
    sys.exit("pdfplumber 필요: pip install pdfplumber --break-system-packages")

FUNDS = {
    'ARKK': 'ARK Innovation ETF',
    'ARKW': 'ARK Next Generation Internet ETF',
    'ARKG': 'ARK Genomic Revolution ETF',
    'ARKF': 'ARK Blockchain & Fintech Innovation ETF',
    'ARKQ': 'ARK Autonomous Tech. & Robotics ETF',
    'ARKVX': 'ARK Venture Fund',
    'ARKX': 'ARK Space & Defense Innovation ETF',   # 2026-09-08 추가 — 공식 Holdings PDF가 같은 형식
}
IDENT_RE = re.compile(r'^(?=.*\d)[A-Z0-9]{7,9}$')          # CUSIP(9)/SEDOL(7)
EXCH_CODES = {'UQ','UW','UN','UR','UF','UV','CN','LN','JP','GR','FP','CT'}
ROW_RE = re.compile(r'^(\d+) (.+) (\d{1,3}(?:\.\d+)?)%$')
ETF_TAIL_RE = re.compile(r'^(.+?) ([\d,]+) \$([\d,]+\.\d{2})$')


WRAPPED_ROW_RE = re.compile(r'^(\d+) (\d{1,3}(?:\.\d+)?)%$')


def normalize_row_line(lines, index):
    """사명이 두 줄로 꺾여 순번·비중만 가운데 줄에 남은 행을 한 줄로 합친다 (tools/ark 사본과 같은 함수).
    합치지 않으면 행이 조용히 빠져 비중 합계가 모자란다."""
    line = lines[index].strip()
    match = WRAPPED_ROW_RE.match(line)
    if not match:
        return line
    before = lines[index - 1].strip() if index else ''
    after = lines[index + 1].strip() if index + 1 < len(lines) else ''
    name = ' '.join(part for part in (before, after) if part)
    return f"{match.group(1)} {name} {match.group(2)}%"


def find_pdfs(pdf_dir):
    out = {}
    for fn in os.listdir(pdf_dir):
        if not fn.lower().endswith('.pdf'):
            continue
        up = fn.upper()
        for code in FUNDS:
            # ARKVX 를 ARKV 등으로 오매칭하지 않도록 긴 코드 우선
            if re.search(r'\b' + code + r'\b', up) or ('_' + code + '_') in up:
                out.setdefault(code, os.path.join(pdf_dir, fn))
    return out


def parse_fund(code, path):
    with pdfplumber.open(path) as pdf:
        text = '\n'.join(p.extract_text() or '' for p in pdf.pages)
    m = re.search(r'As of (\d{2}/\d{2}/\d{4})', text)
    if not m:
        raise ValueError(f"{code}: 'As of' 기준일을 찾지 못함")
    as_of = m.group(1)
    rows = []
    lines = text.split('\n')
    for index in range(len(lines)):
        line = normalize_row_line(lines, index)
        lm = ROW_RE.match(line.strip())
        if not lm:
            continue
        rank, body, weight = int(lm.group(1)), lm.group(2), float(lm.group(3))
        shares = mv = None
        em = ETF_TAIL_RE.match(body)
        if em:
            body = em.group(1)
            shares = int(em.group(2).replace(',', ''))
            mv = float(em.group(3).replace(',', ''))
        toks = body.split()
        ticker = cusip = ''
        if len(toks) >= 2 and IDENT_RE.match(toks[-1]):
            cusip = toks[-1]
            rest = toks[:-1]
            if len(rest) >= 2 and re.match(r'^[A-Z]{1,10}(?:[./][A-Z]{1,2})?$', rest[-1]) and not rest[-1].startswith('('):
                ticker, name = rest[-1], ' '.join(rest[:-1])
            else:
                name = ' '.join(rest)
        elif len(toks) >= 2 and re.match(r'^[A-Z]{2,10}(?:[./][A-Z]{1,2})?$', toks[-1]) and not toks[-1].startswith('('):
            ticker, name = toks[-1], ' '.join(toks[:-1])
        else:
            name = body
        # 보정 1: Bloomberg 거래소 코드가 티커 자리에 온 경우 (예: "ARCT UQ")
        if ticker in EXCH_CODES:
            nt = name.split()
            if nt and re.match(r'^[A-Z]{1,6}$', nt[-1]):
                ticker, name = nt[-1], ' '.join(nt[:-1])
        # 보정 2: ARKVX 는 CUSIP 없는 행의 티커를 인정하지 않음 (사명 꼬리 오파싱 방지)
        if code == 'ARKVX' and ticker and not cusip:
            name, ticker = (name + ' ' + ticker).strip(), ''
        rows.append({'rank': rank, 'name': name, 'ticker': ticker, 'cusip': cusip,
                     'shares': shares, 'market_value': mv, 'weight': weight})
    return {'fullName': FUNDS[code], 'asOf': as_of, 'holdings': rows}


def validate(data, allow_missing):
    errs = []
    missing = [c for c in FUNDS if c not in data]
    if missing and not allow_missing:
        errs.append(f"펀드 누락: {missing}")
    for code, fd in data.items():
        w = sum(r['weight'] for r in fd['holdings'])
        if not (99.5 <= w <= 100.5):
            errs.append(f"{code}: 비중 합계 {w:.2f}% (99.5~100.5 벗어남)")
        if len(fd['holdings']) < 20:
            errs.append(f"{code}: 보유행 {len(fd['holdings'])}개 — 파싱 실패 의심")
        for r in fd['holdings']:
            if r['ticker'] in EXCH_CODES:
                errs.append(f"{code}: 거래소 코드 미보정 잔존 {r}")
    return errs


def build_gs(data, template_path, out_path):
    compact = {}
    for code, fd in data.items():
        compact[code] = {'fullName': fd['fullName'], 'asOf': fd['asOf'],
            'holdings': [[r['rank'], r['name'], r['ticker'], r['cusip'],
                          r['shares'], r['market_value'], r['weight']] for r in fd['holdings']]}
    tpl = open(template_path, encoding='utf-8').read()
    if '__DATA__' not in tpl:
        raise ValueError('템플릿에 __DATA__ 플레이스홀더가 없음')
    src = tpl.replace('__DATA__', json.dumps(compact, ensure_ascii=False, separators=(',', ':')))
    open(out_path, 'w', encoding='utf-8').write(src)
    return len(src)


def cross_map(data):
    m = {}
    for code in [c for c in FUNDS if c in data]:
        for r in data[code]['holdings']:
            key = r['ticker'] or r['name']
            e = m.setdefault(key, {'name': r['name'], 'ticker': r['ticker'], 'w': {}, 'cnt': 0, 'sum': 0.0})
            e['w'][code] = r['weight']
            e['cnt'] += 1
            e['sum'] += r['weight']
    return m


def load_universe(path):
    tickers = []
    with open(path, encoding='utf-8-sig') as f:
        first = f.readline()
        if ',' in first:  # sheet_export.csv — 1열이 티커
            for line in f:
                t = line.split(',')[0].strip().strip('"')
                if t and re.match(r'^[A-Z.]{1,6}$', t):
                    tickers.append(t)
        else:             # tickers.txt
            if first.strip():
                tickers.append(first.strip())
            tickers += [l.strip() for l in f if l.strip()]
    return sorted(set(tickers))


def overlap_report(data, universe, out_path, today):
    m = cross_map(data)
    by_ticker = {v['ticker']: v for v in m.values() if v['ticker']}
    as_ofs = ' · '.join(f"{c} {data[c]['asOf']}" for c in FUNDS if c in data)
    in_uni = [(t, by_ticker[t]) for t in universe if t in by_ticker]
    in_uni.sort(key=lambda x: (-x[1]['cnt'], -x[1]['sum']))
    ark_only = sorted([v for v in m.values() if v['ticker'] and v['cnt'] >= 3 and v['ticker'] not in universe],
                      key=lambda v: (-v['cnt'], -v['sum']))
    L = []
    L.append(f"# ARK 보유 × 채점 유니버스 대조")
    L.append("")
    L.append(f"작성일: {today} | ARK 기준일: {as_ofs} | 유니버스: {len(universe)}종목")
    L.append("")
    L.append("ARK 편입은 후보 발굴 신호일 뿐 매수 근거가 아니다. 기준일이 오래됐으면 갱신 후 사용.")
    L.append("")
    L.append(f"## 유니버스 내 ARK 보유 종목 ({len(in_uni)}종목)")
    L.append("")
    L.append("| 티커 | 종목명 | 편입 펀드 수 | ARK 비중 합계(%) |")
    L.append("|---|---|---|---|")
    for t, v in in_uni:
        L.append(f"| {t} | {v['name']} | {v['cnt']} | {v['sum']:.2f} |")
    L.append("")
    L.append(f"## ARK 3개 펀드 이상 보유이나 유니버스 밖 ({len(ark_only)}종목) — 편입 검토 후보")
    L.append("")
    L.append("| 티커 | 종목명 | 편입 펀드 수 | ARK 비중 합계(%) |")
    L.append("|---|---|---|---|")
    for v in ark_only:
        L.append(f"| {v['ticker']} | {v['name']} | {v['cnt']} | {v['sum']:.2f} |")
    L.append("")
    L.append(f"유니버스 중 ARK 미보유: {len(universe) - len(in_uni)}종목 (신호 아님 — ARK 전략 범위 밖일 뿐)")
    open(out_path, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    return len(in_uni), len(ark_only)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pdf-dir', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--template', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ark_gas_template.gs'))
    ap.add_argument('--universe', help='sheet_export.csv 또는 tickers.txt')
    ap.add_argument('--allow-missing', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    today = datetime.date.today().isoformat()

    pdfs = find_pdfs(a.pdf_dir)
    data = {c: parse_fund(c, p) for c, p in sorted(pdfs.items())}
    errs = validate(data, a.allow_missing)
    if errs:
        for e in errs:
            print('NG:', e, file=sys.stderr)
        sys.exit(1)

    _ao = data.get('ARKK', next(iter(data.values())))['asOf']  # MM/DD/YYYY
    tag = _ao[6:10] + _ao[0:2] + _ao[3:5]  # YYYYMMDD
    jpath = os.path.join(a.out_dir, f'ark_holdings_{tag}.json')
    json.dump(data, open(jpath, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    gpath = os.path.join(a.out_dir, 'ark_portfolio_builder.gs')
    build_gs(data, a.template, gpath)

    for c, fd in data.items():
        print(f"OK {c} {fd['asOf']} {len(fd['holdings'])}행 비중합 {sum(r['weight'] for r in fd['holdings']):.2f}%")
    print('JSON :', jpath)
    print('GAS  :', gpath)

    if a.universe:
        opath = os.path.join(a.out_dir, f'ark_universe_overlap_{today}.md')
        n_in, n_out = overlap_report(data, load_universe(a.universe), opath, today)
        print(f'대조 : {opath} (유니버스 내 {n_in} / 편입 검토 후보 {n_out})')


if __name__ == '__main__':
    main()
