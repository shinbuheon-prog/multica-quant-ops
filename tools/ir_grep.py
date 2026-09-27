# -*- coding: utf-8 -*-
"""IR 원문(ops/ir/<T>/*.txt.gz)에서 사업질 6축 근거가 될 만한 줄만 뽑아 보여 준다 (2026-09-27 A9 배치 보조).
판단·요약은 하지 않는다 — 세션(사람)이 이 출력을 읽고 ops/analysis/quality/<T>.json 을 쓴다.
  python3 tools/ir_grep.py AAPL [--max 4] [--width 260]
"""
import argparse, csv, glob, gzip, os, re, sys

PATTERNS = {
 '매출·성장': [r'\bTotal (net )?(revenue|net sales)s?\b.*\|', r'(net sales|revenue)s? (increased|decreased|grew|declined) .*% ', r'\bcompared (to|with) \$[\d,.]+ (billion|million)'],
 '세그먼트·집중': [r'(segment|product|service).*(accounted for|represented|comprised) .*\d+%', r'(customer|customers) .*(accounted for|represented) .*\d+%', r'no (single )?customer', r'(largest|top) (ten|10|five|5) customers', r'backlog.*\$'],
 '마진': [r'gross (profit )?margin.*\d+(\.\d+)?%', r'operating (income|margin).*\d+(\.\d+)?%', r'Gross profit as a percentage'],
 'R&D·투자': [r'Research and development.*\$?[\d,]+', r'(capital expenditures|purchases of property).*\$?[\d,()]+'],
 '자본배분': [r'repurchase[sd]? .*(million|billion) shares|repurchase[sd]? .*\$[\d,.]+ (billion|million)', r'dividend[s]? .*(declared|paid|per share)', r'cash, cash equivalents.*\$[\d,.]+', r'(total|long-term) debt.*\$[\d,.]+'],
 '해자·경쟁': [r'\d[\d,]* (issued )?patents', r'\bcompetitors? (include|such as)', r'market share', r'installed base', r'switching cost|network effect|recurring'],
 '거버넌스': [r'Chief Executive Officer', r'Lead Independent Director|Independent Chair', r'Class [AB] common stock.*vote', r'dual.class|ten votes|10 votes'],
 '가이던스·위험': [r'(expect|guidance|outlook).*(fiscal|20\d\d).*%', r'tariff', r'(going concern|material weakness)'],
 '단위경제': [r'per (user|customer|subscriber|procedure|unit|MAU|account)', r'(ARPU|MAU|DAU|subscribers|paid users|customers)\b.*[\d,]+ (million|thousand)'],
}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('ticker'); ap.add_argument('--max', type=int, default=4); ap.add_argument('--width', type=int, default=260)
    a = ap.parse_args()
    files = sorted(glob.glob(f'ops/ir/{a.ticker}/*.txt.gz'))
    if not files:
        sys.exit(f'ops/ir/{a.ticker}/ 에 원문이 없다 — collect-ir.yml 이 먼저 돌아야 한다')
    for f in files:
        text = gzip.open(f, 'rt', encoding='utf-8', errors='replace').read()
        lines = [l.strip() for l in text.split('\n') if l.strip()]
        print(f'\n### {os.path.basename(f)}  ({len(text):,} chars)')
        for cat, pats in PATTERNS.items():
            hits = []
            for p in pats:
                rx = re.compile(p, re.I)
                for i, l in enumerate(lines):
                    if rx.search(l) and len(l) > 25:
                        hits.append((i, l))
                        if len([h for h in hits if rx.search(h[1])]) >= a.max: break
            seen = set(); out = []
            for i, l in sorted(hits):
                if i in seen: continue
                seen.add(i); out.append(f'  L{i}: ' + re.sub(r'\s*\|\s*', ' | ', l)[:a.width])
            if out:
                print(f' [{cat}]'); print('\n'.join(out[:a.max * 3]))

if __name__ == '__main__':
    main()
