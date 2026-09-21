# -*- coding: utf-8 -*-
"""보강본을 재무 패널에 합쳐도 되는지 재고, 합친 결과를 **새 파일**로 낸다 (2026-09-19 신설).

★ 왜 이 도구가 생겼나 — 「고쳤다」와 「반영됐다」가 달랐다
  2026-09-18 문서는 재무 패널이 59 → **68종목**이 됐다고 적었다. 오늘 채점 드라이버를
  다시 지어 돌려 보니 **배치 11의 8종목 전부가 점수를 못 냈다** — XOM·ENPH·MP·NTSK·
  AVGO·ABT·PATH·TENB. 이유를 따라가 보니 이랬다:

      panel_merged.csv                    59종목 (파이프라인이 실제로 읽는 파일)
      panel_merged_보강본_20260918.csv     9종목 (사람이 반영하길 기다리는 제안 파일)

  보강본은 만들어졌지만 **아직 합쳐지지 않았다.** 패널은 사람 소유라 도구가 덮지
  않는 게 맞고, 그래서 제안 파일로 남긴 것도 맞다. 틀린 건 그걸 「끝났다」고 적은
  쪽이다. 팩터가 비니 점수가 비었고, 아무도 오류를 보지 못했다 —
  오늘까지 잡은 조용한 실패들과 같은 모양이다.

★ 그래서 이 도구가 하는 일
  ① 열이 같은가.
  ② (종목, 기간, 기간종류) 키가 겹치는가 — 겹치면 덮어쓰기가 되므로 **거부한다.**
  ③ 겹치는 키에서 값이 다른가 — 다르면 어느 쪽이 맞는지 사람이 정해야 한다.
  ④ 셋 다 통과하면 **순수 추가**다. 합친 결과를 새 파일로 쓰고, 원본은 안 건드린다.

  즉 이건 자동 반영기가 아니라 **합쳐도 안전한지 재는 자**다. 마지막 한 걸음(원본
  교체)은 사람이 한다.

사용법
    python3 tools/panel_apply.py --base panel_merged.csv \
        --add panel_merged_보강본_20260918.csv --out panel_merged_합본_제안.csv
    python3 tools/panel_apply.py --self-test
"""
import argparse
import csv
import os
import sys

KEY = ('ticker', 'period_end', 'period_type')
PROTECTED = {'panel_merged.csv', 'judgment_scores.csv', 'core_watch.csv', 'feedback_log.csv'}

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def key(r):
    return tuple((r.get(k) or '').strip() for k in KEY)


def inspect(base, add):
    """→ dict(cols_match, collisions, conflicts, new_rows, new_tickers)"""
    cb = list(base[0].keys()) if base else []
    ca = list(add[0].keys()) if add else []
    bk = {key(r): r for r in base}
    collisions = [key(r) for r in add if key(r) in bk]
    conflicts = []
    for r in add:
        k = key(r)
        if k in bk:
            diff = [c for c in cb
                    if (r.get(c) or '').strip() != (bk[k].get(c) or '').strip()]
            if diff:
                conflicts.append((k, diff))
    tb = set(r['ticker'] for r in base)
    ta = set(r['ticker'] for r in add)
    return dict(cols_match=(cb == ca), cols_base=cb, cols_add=ca,
                collisions=collisions, conflicts=conflicts,
                new_rows=[r for r in add if key(r) not in bk],
                new_tickers=sorted(ta - tb), tickers_base=len(tb), tickers_after=len(tb | ta))


def report(g):
    print(f"① 열이 같은가 — {'같다' if g['cols_match'] else '다르다'}")
    if not g['cols_match']:
        print(f"     기준: {g['cols_base']}")
        print(f"     보강: {g['cols_add']}")
    print(f"② 키가 겹치는 행 {len(g['collisions'])}건"
          + ("" if not g['collisions'] else f" — 예: {g['collisions'][:3]}"))
    print(f"③ 겹치는 키에서 값이 다른 행 {len(g['conflicts'])}건"
          + ("" if not g['conflicts'] else f" — 예: {g['conflicts'][:2]}"))
    print(f"④ 순수 추가되는 행 {len(g['new_rows'])}개 · "
          f"종목 {g['tickers_base']} → {g['tickers_after']}개"
          + (f" (새 종목: {', '.join(g['new_tickers'])})" if g['new_tickers'] else ""))
    blockers = (0 if g['cols_match'] else 1) + len(g['collisions'])
    print(f"\n판정 — 그냥 합칠 수 없는 사유 {blockers}건")
    if blockers:
        print("     사람이 어느 쪽이 맞는지 정해야 합니다. 합본을 쓰지 않습니다.")
    else:
        print("     순수 추가입니다. 합본을 새 파일로 냅니다 — 원본은 건드리지 않습니다.")
    return blockers


def merge(base, add, out_path, cols):
    if os.path.basename(out_path) in PROTECTED:
        raise SystemExit(
            f"  ✗ {os.path.basename(out_path)} 로는 쓰지 않는다 — 사람 소유 파일이다.\n"
            "      합본은 다른 이름으로 내보내고, 교체는 사람이 한다.")
    with open(out_path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in base + add:
            w.writerow({c: r.get(c, '') for c in cols})
    print(f"\n■ 합본 {len(base) + len(add)}행 → {out_path}")
    print("  원본을 교체하려면 사람이 확인하고 바꿉니다.")


def self_test():
    print("자체검사 — 겹치면 막고, 순수 추가면 통과시키는가\n")
    C = ['ticker', 'period_end', 'period_type', 'revenue']
    base = [{'ticker': 'AA', 'period_end': '2026-06-30', 'period_type': 'Q', 'revenue': '10'}]

    add_ok = [{'ticker': 'BB', 'period_end': '2026-06-30', 'period_type': 'Q', 'revenue': '20'}]
    g = inspect(base, add_ok)
    chk('순수 추가면 겹침 0건', len(g['collisions']), 0)
    chk('새 종목을 집어낸다', g['new_tickers'], ['BB'])
    chk('종목 수 변화를 센다', (g['tickers_base'], g['tickers_after']), (1, 2))

    add_dup = [{'ticker': 'AA', 'period_end': '2026-06-30', 'period_type': 'Q', 'revenue': '10'}]
    g2 = inspect(base, add_dup)
    chk('같은 키는 겹침으로 잡는다', len(g2['collisions']), 1)
    chk('값이 같으면 모순은 아니다', len(g2['conflicts']), 0)
    chk('겹치면 추가되는 행이 없다', len(g2['new_rows']), 0)

    add_conf = [{'ticker': 'AA', 'period_end': '2026-06-30', 'period_type': 'Q', 'revenue': '99'}]
    g3 = inspect(base, add_conf)
    chk('같은 키인데 값이 다르면 모순으로 잡는다', len(g3['conflicts']), 1)
    chk('어느 열이 다른지 말한다', g3['conflicts'][0][1], ['revenue'])

    add_cols = [{'ticker': 'CC', 'period_end': '2026-06-30', 'revenue': '1'}]
    g4 = inspect(base, add_cols)
    chk('열이 다르면 알아챈다', g4['cols_match'], False)

    chk('그냥 합칠 수 없는 사유를 센다 (겹침 1건)', report(g2), 1)
    print()
    chk('순수 추가는 사유 0건', report(g), 0)

    try:
        merge(base, add_ok, '/tmp/panel_merged.csv', C)
        chk('사람 소유 파일 이름으로는 못 쓴다', False, True)
    except SystemExit:
        chk('사람 소유 파일 이름으로는 못 쓴다', True, True)

    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='panel_merged.csv')
    ap.add_argument('--add')
    ap.add_argument('--out', default='panel_merged_합본_제안.csv')
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--strict', action='store_true', help='합칠 수 없으면 종료코드 1')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.add:
        ap.error('--add 가 필요합니다 (또는 --self-test)')
    base = list(csv.DictReader(open(a.base, encoding='utf-8-sig')))
    add = list(csv.DictReader(open(a.add, encoding='utf-8-sig')))
    g = inspect(base, add)
    blockers = report(g)
    if not blockers:
        merge(base, g['new_rows'], a.out, g['cols_base'])
    return 1 if (a.strict and blockers) else 0


if __name__ == '__main__':
    sys.exit(main())
