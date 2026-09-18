# -*- coding: utf-8 -*-
"""0b층 — 레포에 한 파일로 둔 원천을 파이프라인이 읽는 모양으로 펼친다 (가격·공시일).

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


# ═════════════════════════════ 공시일 레지스트리도 같은 이유로 펼친다 (2026-09-18 추가)
#
# 2층은 「8분기 미만인 종목은 부족분이 공시일 레지스트리 줄 수로 설명된다」를 검사하는데,
# 그 검사가 `filings/{티커}.txt`를 **종목별 파일**로 센다. 복원한 수집기는 레포에 한 파일로
# 담으므로(그래야 git에 남고 컨테이너가 비어도 살아남는다) 여기서 종목별로 펼친다.
# 가격과 똑같은 사연이고 똑같은 해법이다 — 레포에는 한 파일, 파이프라인에는 종목별 파일.
#
# ★ 합본을 그대로 두면 1층이 같은 줄을 두 번 읽는다. 1층은 밑줄로 시작하는 파일을
#   건너뛰므로(보조 파일 규약), 합본이 filings/ 안에 있으면 `_`를 붙여 비켜 둔다.
FIL_SRC = os.path.join(BASE, 'ops', 'filings', 'filings.txt')
FIL_DST = os.path.join(BASE, 'filings')

if os.path.exists(FIL_SRC):
    os.makedirs(FIL_DST, exist_ok=True)
    for _f in os.listdir(FIL_DST):
        _p = os.path.join(FIL_DST, _f)
        if _f.endswith('.txt') and not _f.startswith('_') and _f[:-4] not in UNI:
            os.replace(_p, os.path.join(FIL_DST, '_' + _f))   # 합본을 비켜 둔다
    # ★ 기간당 **최초 공시 한 줄**만 남긴다.
    #   레지스트리 본체(레포)는 수정신고까지 전부 담는다 — 기록이니까. 그런데 파이프라인이
    #   묻는 것은 「이 분기를 언제 처음 알았나」 하나뿐이고, 같은 분기에 10-K와 10-K/A가
    #   둘 다 들어오면 줄 수가 분기 수보다 많아진다. 2층이 「8분기 미만인 종목은 부족분이
    #   레지스트리 줄 수로 설명된다」를 그 줄 수로 검사하므로, 실제로 CRCL이 6줄 대 5분기로
    #   어긋났다(2026-09-18). 나중에 고쳐진 값은 1b층이 접수번호별로 따로 본다 —
    #   여기서 두 번 셀 이유가 없다.
    _first, _hdr = {}, ''
    for _ln in open(FIL_SRC, encoding='utf-8'):
        _ln = _ln.rstrip('\n')
        if _ln.startswith('#'):
            _hdr = _hdr or _ln
            continue
        if not _ln.strip():
            continue
        _p = _ln.split('|')
        if len(_p) < 4:
            continue
        _k = (_p[0], _p[2])                      # (티커, 기간말)
        if _k not in _first or _p[3] < _first[_k].split('|')[3]:
            _first[_k] = _ln                     # 접수일이 가장 이른 줄
    _dropped = sum(1 for _ln in open(FIL_SRC, encoding='utf-8')
                   if _ln.strip() and not _ln.startswith('#')) - len(_first)
    _by = defaultdict(list)
    for (_t, _), _ln in _first.items():
        _by[_t].append(_ln)
    for _t in _by:
        _by[_t].sort()
    for _t, _lines in _by.items():
        with open(os.path.join(FIL_DST, f'{_t}.txt'), 'w', encoding='utf-8') as _fo:
            if _hdr:
                _fo.write(_hdr + '\n')
            _fo.write('\n'.join(_lines) + '\n')
    _written = {f[:-4] for f in os.listdir(FIL_DST)
                if f.endswith('.txt') and not f.startswith('_')}
    print(f'공시일 레지스트리 {sum(len(v) for v in _by.values())}행을 {len(_by)}종목으로 펼쳤습니다'
          + (f' (같은 기간 재공시 {_dropped}줄은 최초 공시만 남겼습니다)' if _dropped else ''))
    chk('펼친 종목 수가 원본의 종목 수와 같다', len(_written & set(_by)), len(_by))
    chk('합본이 종목 파일 사이에 남아 있지 않다 (1층이 두 번 읽지 않는다)',
        sorted(f for f in _written if f not in _by), [])
    _m = sum(sum(1 for _l in open(os.path.join(FIL_DST, f'{t}.txt'), encoding='utf-8')
                 if _l.strip() and not _l.startswith('#')) for t in _by)
    chk('펼친 줄 수 = 서로 다른 (종목·기간) 수', _m, len(_first))
    chk('한 종목의 한 기간이 두 줄이 아니다',
        sorted(t for t in _by if len(_by[t]) != len({l.split('|')[2] for l in _by[t]})), [])
else:
    print(f'  · 공시일 레지스트리가 없습니다({FIL_SRC}) — 펼치지 않습니다.')

print(f'OK {OK} · NG {NG}')
