# -*- coding: utf-8 -*-
"""0b층 — 가격 이력 한 파일을 종목별 파일로 펼친다.

왜 있나 (2026-09-18 신설)
------------------------
1층은 `prices_long/<티커>.csv`(date,close,adjclose,volume)를 글롭으로 읽는다. 원래 그
디렉터리는 컨테이너 안에서 수집·유지됐고, 컨테이너가 초기화되면서 통째로 사라졌다.
지금은 같은 데이터가 **레포의 한 파일**(`ops/prices/prices_long_history.csv`)에 있다 —
그게 이번 사고의 교훈이다(컨테이너에만 사는 데이터는 언제든 사라진다). 이 층은 그 한 파일을
1층이 읽는 모양으로 펼쳐 놓기만 한다. 새로 계산하는 것은 없다.

★ 유니버스 종목만 펼친다
  이력 파일에는 도쿄 9종목(2802·4004·5801·5802·6268·6324·6503·6674·6762)이 함께 들어 있다.
  이 종목들은 **가격전용 관심종목**이라 SEC 채점 유니버스가 아니다. 전부 펼쳤더니 2층의
  「가격 보유 + 무가격 = 유니버스」 검사가 78 vs 69로 깨졌다(2026-09-18 실측). 채점 유니버스의
  횡단면에 섞이면 안 되는 종목이므로 여기서 거른다.
"""
import csv, os
from collections import defaultdict

BASE = '/home/claude'
OUT = os.path.join(BASE, 'pipeline', 'out')
SRC = os.path.join(BASE, 'prices_long_history.csv')
DST = os.path.join(BASE, 'prices_long')

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)

uni_path = os.path.join(OUT, 'universe.csv')
if not os.path.exists(uni_path):
    raise SystemExit('0층이 먼저 돌아야 합니다 — universe.csv가 없습니다.')
UNI = {r['ticker'] for r in csv.DictReader(open(uni_path, encoding='utf-8-sig'))}

if not os.path.exists(SRC):
    print(f'  · 가격 이력 파일이 없습니다({SRC}) — 아무것도 펼치지 않습니다.')
    raise SystemExit(0)

rows = defaultdict(list)
skipped = set()
for r in csv.DictReader(open(SRC, encoding='utf-8-sig')):
    t = r['ticker']
    if t in UNI:
        rows[t].append(r)
    else:
        skipped.add(t)

os.makedirs(DST, exist_ok=True)
written = 0
for t, rs in rows.items():
    rs.sort(key=lambda r: r['timestamp'])
    with open(os.path.join(DST, f'{t}.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['date', 'close', 'adjclose', 'volume'])
        for r in rs:
            w.writerow([r['timestamp'], r['close'], r['adj_close'], r['volume']])
    written += 1

print(f'유니버스 {len(UNI)}종목 중 {written}종목을 펼쳤습니다 '
      f'({sum(len(v) for v in rows.values())}행)')
if skipped:
    print(f'  · 유니버스 밖이라 건너뛴 종목 {len(skipped)}: ' + ' '.join(sorted(skipped)))

_files = {f[:-4] for f in os.listdir(DST) if f.endswith('.csv')}
chk('펼친 종목이 전부 유니버스 안에 있다 (가격전용 종목이 섞이지 않았다)', _files - UNI, set())
chk('빈 파일이 없다', [t for t, v in rows.items() if not v], [])
chk('행 수가 원본과 같다 (버리거나 더하지 않았다)',
    sum(len(v) for v in rows.values()),
    sum(1 for r in csv.DictReader(open(SRC, encoding='utf-8-sig')) if r['ticker'] in UNI))
print(f'OK {OK} · NG {NG}')
