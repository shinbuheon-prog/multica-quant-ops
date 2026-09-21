# -*- coding: utf-8 -*-
"""Drive 무결성 매니페스트 — 로컬 기준값(크기·해시·행수)만 남긴다. 업로드는 하지 않는다.
사고로 유실된 것을 2026-09-19에 다시 지었다.

★ 이 층이 없는 동안 무슨 일이 있었나 — 오늘 실측으로 드러났다
  Drive에 `prices_av_backup_2026-09-11.csv`가 **44바이트**로 올라가 있었다.
  44바이트는 `ticker,timestamp,open,high,low,close,volume` 헤더 한 줄이다 —
  데이터 행이 **0개**인 백업이다. 그날 수집은 오류를 내지 않았고, 미러링은 그
  빈 파일을 그대로 올렸고, 다음 날 같은 이름의 24,287바이트 파일이 또 올라왔다.
  **이름이 같은 파일이 둘**이라 이름으로 복원하면 빈 쪽을 집을 수 있다.
  이 층이 살아 있었다면 그날 바로 「행이 0개다」로 잡혔을 자리다.

★ 무엇을 하고 무엇을 안 하는가
  파이썬은 Drive MCP를 못 부른다(9t층 머리말 참고). 그래서 이 층은 **로컬 쪽
  기준값만** 만든다. 실제 대조는 9t층이 하고, 업로드는 사람(세션)이 한다.
  분업은 이렇다:
      이 층   → 로컬 파일의 크기·해시·행수를 적고, **지난번보다 나빠졌으면 말한다**
      9t층    → 그 기준값을 마지막으로 확인한 Drive 내용과 맞대 본다
      세션    → 실제 업로드를 하고 확인한 사실만 drive_sync_state.json에 적는다

★ 정규화를 9t층과 똑같이 쓴다
  BOM 제거 · 개행 통일 · 끝 개행 제거. 안 그러면 Drive 왕복에서 생기는 BOM/EOL
  잡음 때문에 매번 「어긋남」이 뜬다. 두 층이 같은 함수를 써야 의미가 있다.

★ 「없다」를 「괜찮다」로 세지 않는다
  대상 파일이 없으면 조용히 건너뛰지 않고 없다고 적는다. 9p층에서 대조군을 가짜로
  만들었던 실수(fake-control-group)와 같은 함정이다.

★ 이 층은 감지 결과로 죽지 않는다
  「행이 줄었다」는 **정보**지 이 층의 고장이 아니다. run_pipeline.sh가 set -euo
  pipefail로 도니 여기서 1을 내면 뒤의 층이 통째로 안 돈다 — 나빠진 것을 알리려다
  더 많은 것을 못 보게 만드는 셈이다. 그래서 감지는 보고하고, **자기 검사가
  틀렸을 때만** 1을 낸다.

사용법
    python3 build_drive_manifest.py
    python3 build_drive_manifest.py --self-test
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import sys

BASE = '/home/claude'
MANIFEST = 'drive_manifest.json'          # BASE 아래
TARGETS = 'drive_targets.json'            # ops/quant 에 있다 — 부트스트랩이 평평하게 편다

# 대상 목록을 못 찾았을 때 쓰는 최소 목록. 사람이 Drive에서 실제로 확인한 것들이다
# (ops/ledgers/drive_sync_state.json 에 확인 기록이 있는 파일 + 누적치 저장소로 쓰는 백업).
FALLBACK = {
    'sheet_export.csv': '지표 시트의 원천 — 사람이 「새 버전 업로드」로 올린다',
    'watchlist_priceonly.csv': '가격전용 관심종목 — Drive 동기화 확인 기록이 있다',
    'prices_av_backup.csv': '시세 누적치의 진짜 저장소 — 컨테이너가 초기화돼도 여기서 이어받는다',
}

OK = NG = 0


def chk(name, a, b=True):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def normalized(raw):
    """9t층과 **같은** 정규화 — 여기가 어긋나면 두 층의 해시가 영원히 안 맞는다."""
    t = raw.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').rstrip('\n')
    return t.encode('utf-8')


def nsha(raw):
    return hashlib.sha256(normalized(raw)).hexdigest()


def data_rows(path, raw):
    """CSV면 헤더를 뺀 데이터 행수, 아니면 None.

    ★ 44바이트 사건을 잡는 자리다. 크기만 보면 「작네」에서 끝나지만, 행수가 0이면
      그건 작은 게 아니라 **비어 있는** 것이다.
    """
    if not path.lower().endswith('.csv'):
        return None
    text = normalized(raw).decode('utf-8')
    if not text.strip():
        return 0
    rows = list(csv.reader(text.splitlines()))
    return max(0, sum(1 for r in rows[1:] if any((c or '').strip() for c in r)))


def find_targets(base):
    """→ ({이름: 사유}, 어디서 읽었는지)"""
    for cand in [os.path.join(base, TARGETS),
                 os.path.join(base, 'ops', 'quant', TARGETS),
                 os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              'ops', 'quant', TARGETS)]:
        if os.path.exists(cand):
            d = json.load(open(cand, encoding='utf-8'))
            return d.get('targets', {}), cand
    return dict(FALLBACK), '(기본 목록 — drive_targets.json을 못 찾았다)'


def capture(base, targets):
    """→ {이름: {bytes, sha256, rows, exists, note}}"""
    out = {}
    for name, why in sorted(targets.items()):
        path = os.path.join(base, name)
        if not os.path.exists(path):
            out[name] = {'exists': False, 'bytes': None, 'sha256': None, 'rows': None,
                         'why': why, 'note': '이 작업 공간에 없다 — 「괜찮다」가 아니라 「없다」'}
            continue
        raw = open(path, 'rb').read()
        out[name] = {'exists': True, 'bytes': len(raw), 'sha256': nsha(raw),
                     'rows': data_rows(name, raw), 'why': why, 'note': ''}
    return out


def diff(prev, now):
    """지난 기준값 대비 나빠진 것만 고른다 → dict(empty, shrank, vanished)"""
    empty = [n for n, v in now.items() if v['exists'] and v['rows'] == 0]
    shrank, vanished = [], []
    for n, v in now.items():
        p = (prev or {}).get(n)
        if not p or not p.get('exists'):
            continue
        if not v['exists']:
            vanished.append(n)
        elif (p.get('rows') is not None and v['rows'] is not None
              and v['rows'] < p['rows']):
            shrank.append((n, p['rows'], v['rows']))
    return {'empty': empty, 'shrank': shrank, 'vanished': vanished}


def report(now, d, src):
    print(f"① 대상 {len(now)}개 (목록: {src})")
    for n, v in now.items():
        if v['exists']:
            rows = '—' if v['rows'] is None else f"{v['rows']}행"
            print(f"     · {n:<28} {v['bytes']:>9,}B · {rows}")
        else:
            print(f"     · {n:<28} 없음 — {v['why']}")
    print(f"\n② 지난 기준값 대비 나빠진 것")
    print(f"     헤더만 남은 파일 {len(d['empty'])}건"
          + ("" if not d['empty'] else f" — {', '.join(d['empty'])}"))
    for n, a, b in d['shrank']:
        print(f"     행이 줄어든 파일: {n} {a} → {b}행")
    if not d['shrank']:
        print("     행이 줄어든 파일 0건")
    print(f"     사라진 파일 {len(d['vanished'])}건"
          + ("" if not d['vanished'] else f" — {', '.join(d['vanished'])}"))
    bad = len(d['empty']) + len(d['shrank']) + len(d['vanished'])
    if bad:
        print(f"\n     ⚠ {bad}건 — Drive에 올리기 전에 사람이 확인할 것.")
        print("       2026-09-11에 헤더만 있는 44바이트 백업이 이 확인 없이 올라갔다.")
    return bad


def self_test():
    import shutil
    import tempfile
    print("자체검사 — 비었거나 줄어든 것을 알아채는가\n")
    chk('9t층과 같은 정규화를 쓴다 (BOM·CRLF·끝 개행)',
        normalized('﻿a,b\r\nc,d\n'.encode('utf-8')), b'a,b\nc,d')

    hdr = b'ticker,timestamp,open,high,low,close,volume\n'
    chk('헤더만 있는 파일은 44바이트다 (Drive의 그 파일과 같다)', len(hdr), 44)
    chk('헤더만 있으면 데이터 행은 0이다', data_rows('x.csv', hdr), 0)
    chk('데이터가 있으면 그만큼 센다', data_rows('x.csv', hdr + b'A,2026-09-01,1,2,3,4,5\n'), 1)
    chk('빈 줄은 데이터로 세지 않는다', data_rows('x.csv', hdr + b'\n\n'), 0)
    chk('CSV가 아니면 행수를 재지 않는다', data_rows('x.json', b'{}'), None)

    t = tempfile.mkdtemp(prefix='dm_test_')
    try:
        tg = {'a.csv': '검사용', 'b.csv': '검사용', 'none.csv': '없는 파일'}
        open(os.path.join(t, 'a.csv'), 'wb').write(hdr + b'A,1,1,1,1,1,1\nB,2,2,2,2,2,2\n')
        open(os.path.join(t, 'b.csv'), 'wb').write(hdr)          # 헤더만 — 44바이트
        now = capture(t, tg)
        chk('없는 파일을 조용히 건너뛰지 않는다', now['none.csv']['exists'], False)
        chk('없는 파일에는 사유가 붙는다', '없다' in now['none.csv']['note'], True)
        chk('행수를 기록한다', (now['a.csv']['rows'], now['b.csv']['rows']), (2, 0))
        chk('헤더만인 파일이 실제로 44바이트로 잡힌다', now['b.csv']['bytes'], 44)

        d0 = diff(None, now)
        chk('지난 기준값이 없어도 헤더만인 파일은 잡는다', d0['empty'], ['b.csv'])
        chk('지난 기준값이 없으면 줄어듦은 판단하지 않는다', d0['shrank'], [])

        # 다음 회차 — a.csv가 반쪽만 수집됐다
        open(os.path.join(t, 'a.csv'), 'wb').write(hdr + b'A,1,1,1,1,1,1\n')
        later = capture(t, tg)
        d1 = diff(now, later)
        chk('행이 줄면 잡는다', d1['shrank'], [('a.csv', 2, 1)])
        chk('줄지 않은 파일은 안 잡는다', [n for n, _, _ in d1['shrank']], ['a.csv'])

        # 파일이 사라진 회차
        os.unlink(os.path.join(t, 'a.csv'))
        gone = capture(t, tg)
        chk('있던 파일이 사라지면 잡는다', diff(now, gone)['vanished'], ['a.csv'])

        chk('나빠진 건수를 센다 (헤더만 1 + 사라짐 1)', report(gone, diff(now, gone), '검사'), 2)

        # 같은 내용이면 해시가 같고, 한 글자만 달라도 다르다
        h1 = nsha(hdr + b'A,1,1,1,1,1,1\n')
        h2 = nsha(hdr + b'A,1,1,1,1,1,1')            # 끝 개행만 다르다
        h3 = nsha(hdr + b'A,1,1,1,1,1,2\n')
        chk('끝 개행 차이는 같은 내용으로 본다', h1, h2)
        chk('값이 한 글자 달라지면 해시가 달라진다', h1 != h3, True)
    finally:
        shutil.rmtree(t, ignore_errors=True)

    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=BASE)
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    targets, src = find_targets(a.base)
    now = capture(a.base, targets)
    mpath = os.path.join(a.base, MANIFEST)
    prev = None
    if os.path.exists(mpath):
        prev = json.load(open(mpath, encoding='utf-8')).get('files')
    d = diff(prev, now)
    bad = report(now, d, src)

    json.dump({'captured_at': dt.date.today().isoformat(),
               'normalization': 'BOM 제거 · 개행 통일 · 끝 개행 제거 (9t층과 동일)',
               'targets_from': src,
               'files': now,
               'worse_than_last': d},
              open(mpath, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"\n  저장: {mpath}")
    print(f"  ※ 업로드는 하지 않습니다. 9t층이 이 기준값으로 Drive와 대조합니다.")
    # 감지 결과로는 죽지 않는다 — 머리말 참고
    return 0


if __name__ == '__main__':
    sys.exit(main())
