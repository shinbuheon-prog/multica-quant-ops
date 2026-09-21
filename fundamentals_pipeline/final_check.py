# -*- coding: utf-8 -*-
"""최종 산출물 점검 — 이번 회차가 실제로 무엇을 남겼는지 마지막에 한 번 센다.
사고로 유실된 것을 2026-09-19에 다시 지었다.

★ 이 층이 잡아야 하는 것은 「없음」이 아니라 「낡음」이다
  층이 죽어서 산출물이 **없으면** 그건 눈에 띈다. 정말 위험한 건 층이 조용히 죽고
  **지난 회차 파일이 그대로 남아 있는** 경우다. 파일은 다 있고, 크기도 그럴듯하고,
  대시보드도 잘 뜬다 — 다만 값이 지난주 것이다. 오늘 하루에만 이 모양을 넷 잡았다:
    · 태그 함정      — AVGO가 오류 없이 패널에서 통째로 빠져 있었다
    · 부트스트랩 경로 — 검사 263개가 죽은 채로 「정상」이었다
    · 빈 백업        — 44바이트 파일이 성공으로 기록됐다
    · 매니페스트 유실 — 9t층이 11일째 죽어 있는 걸 아무도 몰랐다
  전부 **오류를 내지 않고** 넘어갔다. 그래서 마지막 자리에 「이번에 실제로 쓰였나」를
  묻는 층이 필요하다.

★ 무엇을 봐야 하는지는 코드가 사실이다
  점검 대상 목록을 손으로 적어 두면 층이 늘 때마다 목록이 뒤처진다. 그래서
  `layer_graph.json`의 '쓰기'에서 뽑는다 — run_pipeline.sh에서 다시 만든 지도다.

★ 기준 시각을 어떻게 잡는가
  「이번 회차가 언제 시작했나」를 파이프라인이 기록해 두지 않는다. 그래서 산출물 중
  **가장 새것**의 시각을 이번 회차로 보고, 그보다 --stale 시간 넘게 뒤처진 것을
  「낡음」으로 센다. 사람이 아는 값이 있으면 --since 로 직접 준다.

★ 이 층은 회차를 죽이지 않는다
  여기까지 왔다는 건 앞의 층들이 이미 다 돌았다는 뜻이다. 마지막에 1을 내면
  run_pipeline.sh(set -euo pipefail)가 통째로 실패로 뒤집힌다 — 이미 나온 산출물까지
  못 믿게 만드는 셈이다. 그래서 **세어서 보여 주고**, 판정은 사람과 CI(기준선)가 한다.
  --strict 를 주면 그때만 종료코드로 답한다.

사용법
    python3 final_check.py
    python3 final_check.py --stale 6 --strict
    python3 final_check.py --self-test
"""
import argparse
import datetime as dt
import json
import os
import sys

BASE = '/home/claude'
GRAPH = 'pipeline/out/layer_graph.json'
SHEET = 'sheet_export.csv'

OK = NG = 0


def chk(name, a, b=True):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def expected(graph):
    """층 지도에서 「이번 회차가 만들어야 하는 파일」을 뽑는다 → {파일: [만드는 층]}"""
    out = {}
    for layer, v in (graph.get('그래프') or graph).items():
        for f in (v.get('writes') or v.get('쓰기') or []):
            out.setdefault(f, []).append(layer)
    return out


def locate(base, name):
    """파이프라인은 같은 이름을 HOME 아래와 pipeline/out 아래 양쪽에 둔다."""
    for p in [os.path.join(base, name),
              os.path.join(base, 'pipeline', 'out', os.path.basename(name))]:
        if os.path.exists(p):
            return p
    return None


def inspect(base, exp, stale_hours, since=None):
    """→ (rows, ref) — 파일별 상태와 기준 시각."""
    rows = []
    for name, makers in sorted(exp.items()):
        p = locate(base, name)
        if p is None:
            rows.append({'file': name, 'state': '없음', 'bytes': None, 'mtime': None,
                         'makers': makers})
            continue
        st = os.stat(p)
        rows.append({'file': name, 'state': '빔' if st.st_size == 0 else '있음',
                     'bytes': st.st_size, 'mtime': st.st_mtime, 'makers': makers})
    times = [r['mtime'] for r in rows if r['mtime']]
    ref = since if since is not None else (max(times) if times else None)
    if ref is not None:
        limit = stale_hours * 3600
        for r in rows:
            if r['state'] == '있음' and (ref - r['mtime']) > limit:
                r['state'] = '낡음'
                r['behind_h'] = round((ref - r['mtime']) / 3600, 1)
    return rows, ref


def sheet_shape(base):
    p = locate(base, SHEET)
    if not p:
        return None
    with open(p, encoding='utf-8-sig') as f:
        lines = [ln for ln in f.read().splitlines() if ln.strip()]
    if not lines:
        return (0, 0)
    return (len(lines) - 1, lines[0].count(',') + 1)


def report(rows, ref, stale_hours):
    by = {}
    for r in rows:
        by.setdefault(r['state'], []).append(r)
    total = len(rows)
    print(f"① 층 지도가 아는 산출물 {total}개")
    print(f"     있음 {len(by.get('있음', []))} · 낡음 {len(by.get('낡음', []))} · "
          f"빔 {len(by.get('빔', []))} · 없음 {len(by.get('없음', []))}")
    if ref:
        print(f"     기준 시각(가장 새 산출물): "
              f"{dt.datetime.fromtimestamp(ref).strftime('%Y-%m-%d %H:%M')} · "
              f"뒤처짐 허용 {stale_hours}시간")

    for state, head in [('낡음', '② 낡은 산출물 — 층이 조용히 죽고 지난 회차 파일이 남았을 수 있다'),
                        ('빔', '③ 비어 있는 산출물'),
                        ('없음', '④ 없는 산출물')]:
        items = by.get(state, [])
        print(f"\n{head} — {len(items)}건")
        for r in sorted(items, key=lambda x: -(x.get('behind_h') or 0))[:12]:
            extra = f" ({r['behind_h']}시간 뒤처짐)" if r.get('behind_h') else ''
            print(f"     · {r['file']:<34}{extra}  ← {' '.join(r['makers'])}")
    return len(by.get('낡음', [])) + len(by.get('빔', [])) + len(by.get('없음', []))


def self_test():
    import shutil
    import tempfile
    print("자체검사 — 없음·빔·낡음을 갈라 세는가\n")
    g = {'그래프': {'aa.py': {'writes': ['a.json']},
                  'bb.py': {'writes': ['b.json', 'c.json']},
                  'cc.py': {'writes': ['gone.json']}}}
    exp = expected(g)
    chk('층 지도에서 산출물 목록을 뽑는다', sorted(exp), ['a.json', 'b.json', 'c.json', 'gone.json'])
    chk('같은 파일을 만드는 층을 다 적는다', exp['a.json'], ['aa.py'])

    t = tempfile.mkdtemp(prefix='fc_test_')
    try:
        now = dt.datetime.now().timestamp()
        open(os.path.join(t, 'a.json'), 'w').write('{}')
        open(os.path.join(t, 'b.json'), 'w').write('')            # 빔
        open(os.path.join(t, 'c.json'), 'w').write('{"x":1}')
        os.utime(os.path.join(t, 'c.json'), (now - 9 * 3600, now - 9 * 3600))  # 9시간 전
        rows, ref = inspect(t, exp, stale_hours=6)
        st = {r['file']: r['state'] for r in rows}
        chk('있는 파일은 있음', st['a.json'], '있음')
        chk('0바이트는 빔 (있음으로 세지 않는다)', st['b.json'], '빔')
        chk('오래된 파일은 낡음', st['c.json'], '낡음')
        chk('없는 파일은 없음', st['gone.json'], '없음')
        chk('얼마나 뒤처졌는지 적는다',
            next(r for r in rows if r['file'] == 'c.json')['behind_h'] >= 8.9, True)
        chk('없는 파일에는 만드는 층을 적는다',
            next(r for r in rows if r['file'] == 'gone.json')['makers'], ['cc.py'])

        # 허용 시간을 늘리면 낡음이 아니다 — 판정이 임계값에 정직하게 달려 있다
        rows2, _ = inspect(t, exp, stale_hours=24)
        chk('허용 시간을 늘리면 낡음이 아니다',
            next(r for r in rows2 if r['file'] == 'c.json')['state'], '있음')

        # 기준 시각을 사람이 주면 그걸 쓴다
        rows3, ref3 = inspect(t, exp, stale_hours=6, since=now - 8 * 3600)
        chk('--since 를 주면 그 시각을 기준으로 쓴다', ref3, now - 8 * 3600)

        chk('나쁜 것의 합을 센다 (낡음1 + 빔1 + 없음1)', report(rows, ref, 6), 3)

        # 시트 모양
        open(os.path.join(t, SHEET), 'w', encoding='utf-8').write('a,b,c\n1,2,3\n4,5,6\n')
        chk('시트의 행·열을 센다', sheet_shape(t), (2, 3))
        chk('시트가 없으면 없다고 한다', sheet_shape(tempfile.mkdtemp()), None)
    finally:
        shutil.rmtree(t, ignore_errors=True)

    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=BASE)
    ap.add_argument('--graph', default=None)
    ap.add_argument('--stale', type=float, default=6, help='이 시간보다 뒤처지면 낡음 (기본 6)')
    ap.add_argument('--since', default='', help='기준 시각 ISO (없으면 가장 새 산출물)')
    ap.add_argument('--strict', action='store_true', help='나쁜 것이 있으면 종료코드 1')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    gpath = a.graph or os.path.join(a.base, GRAPH)
    if not os.path.exists(gpath):
        raise SystemExit(f"  ✗ 층 지도가 없다: {gpath}\n"
                         "      9y층 s9y_layer_graph.py 가 만든다 — 먼저 돌리십시오.")
    exp = expected(json.load(open(gpath, encoding='utf-8')))
    since = dt.datetime.fromisoformat(a.since).timestamp() if a.since else None
    rows, ref = inspect(a.base, exp, a.stale, since)
    bad = report(rows, ref, a.stale)

    shape = sheet_shape(a.base)
    print(f"\n⑤ 시트로 나가는 것 — "
          + (f"{SHEET} {shape[0]}행 × {shape[1]}열" if shape else f"{SHEET} 없음"))
    if shape and shape[0] == 0:
        print("     ⚠ 행이 0이다 — 모양만 있고 값이 없는 시트는 올리면 안 된다.")

    print(f"\n⑥ 판정 — 살펴볼 산출물 {bad}건 / 전체 {len(rows)}건")
    if bad:
        print("     「없음」보다 **「낡음」**을 먼저 보십시오 — 층이 조용히 죽어도")
        print("     지난 회차 파일이 남아 있으면 모든 게 정상으로 보입니다.")
    return 1 if (a.strict and bad) else 0


if __name__ == '__main__':
    sys.exit(main())
