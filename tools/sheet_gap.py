# -*- coding: utf-8 -*-
"""러너가 만든 시트가 살아남은 원본을 대신할 수 있는지 잰다 (2026-09-18 신설).

★ 왜 이 도구가 필요한가 — 하마터면 정답지를 덮을 뻔했다
  파이프라인 실행 워크플로를 만들면서 산출물 `sheet_export.csv`를
  `ops/fundamentals/sheet_export.csv`에 커밋하려 했다. 그런데 그 파일은 **사고에서 살아남은
  원본**이고, 4층이 매력도 교차검증에 쓰는 **정답지**다. 실제로 재 보니
  생성본은 69행 45열로 모양은 같지만 **열 10개가 통째로 비어 있고**(목표주가·킬기준·논지·
  신뢰도 등) 행당 글자 수가 817 → 203이었다. 유실된 밸류에이션 층과 채점 상세가 채우던 자리다.
  모양이 같다고 같은 값이 아니다. 덮었으면 정답지가 사라졌을 것이다.

★ 그래서 이 도구가 하는 일
  두 시트를 열별로 맞대 **얼마나 비어 있는지**를 숫자로 낸다. 그 숫자가 0이 되는 날이
  「사람이 Drive에 올리던 일을 자동화해도 되는 날」이다. 그 전까지 워크플로는 생성본을
  **다른 경로**에 두고 원본을 건드리지 않는다.

  즉 이건 검사가 아니라 **자**다. 지금 못 바꾼다는 사실을 세어서 보여 주는 것이 목적이고,
  「언제 바꿔도 되는가」를 사람의 감이 아니라 값으로 답하게 만든다.

★ 쓰는 법
    python3 tools/sheet_gap.py --original ops/fundamentals/sheet_export.csv \
                               --generated out/sheet_export.csv
    python3 tools/sheet_gap.py --self-test
"""
import argparse
import csv
import statistics
import sys

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def filled(rows, col):
    """그 열에 실제 값이 있는 행 수."""
    return sum(1 for r in rows if (r.get(col) or '').strip())


def compare(orig, gen):
    """→ dict(cols_only_in_*, empty_in_gen, thinner, chars_orig, chars_gen)"""
    co, cg = list(orig[0]) if orig else [], list(gen[0]) if gen else []
    out = dict(
        n_orig=len(orig), n_gen=len(gen),
        cols_only_in_orig=[c for c in co if c not in cg],
        cols_only_in_gen=[c for c in cg if c not in co],
        empty_in_gen=[], thinner=[],
    )
    for c in co:
        if c not in cg:
            continue
        fo, fg = filled(orig, c), filled(gen, c)
        if fo > 0 and fg == 0:
            out['empty_in_gen'].append(c)
        elif fg < fo:
            out['thinner'].append((c, fo, fg))
    out['chars_orig'] = statistics.mean(
        sum(len(v or '') for v in r.values()) for r in orig) if orig else 0
    out['chars_gen'] = statistics.mean(
        sum(len(v or '') for v in r.values()) for r in gen) if gen else 0
    return out


def report(g):
    print(f"① 행 {g['n_orig']} → {g['n_gen']} · 행당 글자 수 "
          f"{g['chars_orig']:.0f} → {g['chars_gen']:.0f}")
    if g['cols_only_in_orig']:
        print(f"     생성본에 아예 없는 열 {len(g['cols_only_in_orig'])}개: "
              f"{' · '.join(g['cols_only_in_orig'])}")
    if g['cols_only_in_gen']:
        print(f"     생성본에만 있는 열 {len(g['cols_only_in_gen'])}개: "
              f"{' · '.join(g['cols_only_in_gen'])}")
    print(f"\n② 통째로 빈 열 {len(g['empty_in_gen'])}개")
    for c in g['empty_in_gen']:
        print(f"     · {c}")
    if g['thinner']:
        print(f"\n③ 값이 줄어든 열 {len(g['thinner'])}개")
        for c, fo, fg in sorted(g['thinner'], key=lambda x: x[2] - x[1])[:10]:
            print(f"     · {c:<14} {fo} → {fg}행")
    blockers = len(g['empty_in_gen']) + len(g['cols_only_in_orig'])
    print(f"\n④ 판정 — 원본을 대신할 수 없는 사유 {blockers}건")
    if blockers:
        print("     생성본은 **다른 경로**에 둡니다. 원본은 4층 매력도 교차검증의 정답지입니다.")
        print("     이 수가 0이 되는 날이 시트 반영을 자동화해도 되는 날입니다.")
    else:
        print("     빈 열이 없습니다 — 원본 교체를 사람이 검토할 시점입니다(자동 교체는 하지 않습니다).")
    return blockers


def self_test():
    print("자체검사 — 모양이 같아도 값이 비면 알아채는가\n")
    orig = [{'t': 'A', '목표주가': '100', '논지': '싸다', '점수': '7'},
            {'t': 'B', '목표주가': '200', '논지': '비싸다', '점수': '5'}]
    gen = [{'t': 'A', '목표주가': '', '논지': '', '점수': '7'},
           {'t': 'B', '목표주가': '', '논지': '', '점수': '5'}]
    g = compare(orig, gen)
    chk('모양(행·열)이 같아도 통째로 빈 열을 찾아낸다',
        sorted(g['empty_in_gen']), ['논지', '목표주가'])
    chk('멀쩡한 열은 세지 않는다', [c for c, _, _ in g['thinner']], [])
    chk('행당 글자 수가 줄어든 것이 보인다', g['chars_gen'] < g['chars_orig'], True)

    # 일부만 빈 경우 — 「통째로 빔」이 아니라 「줄어듦」으로 센다
    gen2 = [dict(gen[0], 목표주가='100'), gen[1]]
    g2 = compare(orig, gen2)
    chk('일부만 차 있으면 빈 열이 아니라 줄어든 열이다',
        (sorted(g2['empty_in_gen']), [c for c, _, _ in g2['thinner']]),
        (['논지'], ['목표주가']))

    # 열이 사라진 경우
    gen3 = [{'t': 'A', '점수': '7'}, {'t': 'B', '점수': '5'}]
    g3 = compare(orig, gen3)
    chk('열이 아예 없으면 그것도 사유로 센다',
        sorted(g3['cols_only_in_orig']), ['논지', '목표주가'])

    # 같은 것끼리는 사유 0
    g4 = compare(orig, [dict(r) for r in orig])
    chk('같은 시트끼리는 대신할 수 없는 사유가 0건',
        len(g4['empty_in_gen']) + len(g4['cols_only_in_orig']), 0)

    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--original', default='ops/fundamentals/sheet_export.csv')
    ap.add_argument('--generated')
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--strict', action='store_true',
                    help='대신할 수 없으면 종료코드 1 (기본은 세어 보여 주기만)')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.generated:
        ap.error('--generated 가 필요합니다 (또는 --self-test)')
    orig = list(csv.DictReader(open(a.original, encoding='utf-8-sig')))
    gen = list(csv.DictReader(open(a.generated, encoding='utf-8-sig')))
    blockers = report(compare(orig, gen))
    return 1 if (a.strict and blockers) else 0


if __name__ == '__main__':
    sys.exit(main())
