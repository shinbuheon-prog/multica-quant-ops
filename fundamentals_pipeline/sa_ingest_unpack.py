# -*- coding: utf-8 -*-
"""stockanalysis 히스토리 → prices_long/ 적재.

★ 왜 이런 포맷으로 옮기나
  이 데이터는 브라우저(사용자 컴퓨터)에서만 받을 수 있고, 워크스페이스로 오는 길은
  대화 문맥 하나뿐이다. 59종목 × 500행을 날짜까지 붙여 옮기면 낭비가 커서
  **거래일 달력을 한 번만 보내고**, 종목마다 그 달력의 시작 위치와 값만 보낸다.
  값은 센트 정수다(수정종가 × 100, 반올림).

  포맷 한 줄:
      TICKER|<시작인덱스>|<센트,센트,...>          ← 달력에 그대로 정렬되는 경우
      TICKER|D|<YYYYMMDD,...>|<센트,...>          ← 정렬이 안 되면 날짜를 함께 보낸다

★ 지어내지 않는 것
  종가(close)는 받지 않았다. 수정종가만 있으므로 close 칸은 **비워 둔다** —
  수정종가를 종가라고 적으면 배당이 있는 날 거짓말이 된다.

★ 검증
  기존 prices_av(종가)·prices_adj(수정종가)와 겹치는 날짜에서 값이 맞는지 대조한다.
  AAPL 10개 날짜를 두 소스와 대조해 소수점까지 일치함을 확인하고 시작했다.
"""
import csv
import os
import sys

BASE = '/home/claude'
LONG = f'{BASE}/prices_long'
CAL = f'{BASE}/sa_ingest/calendar500.txt'
SRC = 'https://stockanalysis.com/stocks/{}/history/ (브라우저 · API history?range=5Y)'


def load_check():
    ck = {}
    for ln in open(f'{BASE}/sa_ingest/checksums.txt', encoding='utf-8-sig'):
        ln = ln.strip()
        if not ln or ln.startswith('#'):
            continue
        tk, n, s, lo, hi = ln.split(':')
        ck[tk] = (int(n), int(s), int(lo), int(hi))
    return ck


CHECK = load_check()


def load_cal():
    d = open(CAL).read().strip().split(',')
    assert len(d) == len(set(d)) and sorted(d) == d, '달력이 중복이거나 정렬 안 됨'
    return [f'{x[:4]}-{x[4:6]}-{x[6:]}' for x in d]


def unpack(path):
    cal = load_cal()
    wrote = []
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line:
            continue
        p = line.split('|')
        tk = p[0]
        if p[1] == 'D':
            dates = [f'{x[:4]}-{x[4:6]}-{x[6:]}' for x in p[2].split(',')]
            cents = [int(x) for x in p[3].split(',')]
        else:
            cents = [int(x) for x in p[2].split(',')]
            i = int(p[1])
            dates = cal[i:]
        assert len(dates) == len(cents), f'{tk}: 날짜 {len(dates)} ≠ 값 {len(cents)}'
        assert dates == sorted(dates), f'{tk}: 날짜가 정렬돼 있지 않다'
        # ★ 옮겨 적기는 조용히 틀릴 수 있다 — 원본이 계산한 합·개수·최소·최대와 대조한다.
        #   하나라도 어긋나면 그 종목은 적재하지 않는다.
        ck = CHECK.get(tk)
        assert ck, f'{tk}: 체크섬이 없다 — 원본 쪽 값을 먼저 받아 둬야 한다'
        got = (len(cents), sum(cents), min(cents), max(cents))
        assert got == ck, f'{tk}: 체크섬 불일치 — 받은 값 {got} ≠ 원본 {ck}'
        out = f'{LONG}/{tk}.csv'
        # ★ 2026-09-06 — 이 가드가 없어서 실제로 사고가 났다.
        #   1,000행을 갖고 있던 AAPL·ATI·AVAV·COIN에 500행을 덮어써서 관측치를 반으로 줄였다.
        #   av_collect.py의 병합에는 같은 취지의 가드(n_mrg < n_old면 중단)가 이미 있었는데
        #   여기에 옮겨 적지 않았다. 새 데이터가 항상 더 나은 데이터는 아니다.
        if os.path.exists(out):
            old_n = sum(1 for _ in open(out, encoding='utf-8')) - 2
            head = open(out, encoding='utf-8').read(4000)
            had_vol = ',,' not in head.split('\n')[3] if head.count('\n') > 3 else False
            if had_vol:
                raise SystemExit(
                    f'  ✗ {tk}: 기존 파일에는 거래량이 있는데 새 데이터에는 없다. '
                    f'열이 줄어드는 덮어쓰기는 거부한다 — 길이만 보면 놓친다.')
            if len(dates) < old_n:
                raise SystemExit(
                    f'  ✗ {tk}: 이미 {old_n}행이 있는데 {len(dates)}행으로 덮으려 한다. '
                    f'짧은 계열로 긴 계열을 지우지 않는다 — 더 긴 범위로 다시 받아 와야 한다.')
        with open(out, 'w', encoding='utf-8', newline='') as f:
            f.write(f'# FREQ=daily RANGE={dates[0]}~{dates[-1]} N={len(dates)} '
                    f'SOURCE={SRC.format(tk.lower())} '
                    f'NOTE=수정종가만 받았다 — close 칸은 비운다(지어내지 않는다)\n')
            w = csv.writer(f)
            w.writerow(['date', 'close', 'adjclose', 'volume'])
            for d, c in zip(dates, cents):
                w.writerow([d, '', f'{c / 100:.2f}', ''])
        wrote.append((tk, len(dates), dates[0]))
    return wrote


if __name__ == '__main__':
    for tk, n, d0 in unpack(sys.argv[1]):
        print(f'  {tk:6s} {n:4d}행  {d0}~')
