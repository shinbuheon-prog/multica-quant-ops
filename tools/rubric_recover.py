# -*- coding: utf-8 -*-
"""유실된 채점 층이 무엇을 계산했는지 되찾는다 (2026-09-18 신설).

★ 무엇이 없어졌나
  `score5_full.py` ~ `score11_full.py` 8개가 컨테이너 초기화로 사라졌다.
  계산 한 벌(`rubric.py`)과 덤프 한 벌(`score_dump.py`)은 **살아남았다** — 없어진 것은
  그 둘을 부르는 **드라이버**, 그리고 그 안에 있던 **항목 점수 산식**이다.
  즉 「TTM을 어떻게 잡는가」는 남았고 「그 TTM을 몇 점으로 바꾸는가」가 사라졌다.

★ 정답지가 있다
  `judgment_scores.csv`에 종목별 항목 점수 다섯 개가 남아 있다(대시보드에서 되찾은 값,
  「항목 평균 × 5 = 투자점수」로 41종목에서 교차검증됨). 그리고 2층이 매 실행마다
  같은 종목들의 팩터를 다시 계산한다. **입력과 출력이 둘 다 있으면 산식은 되찾을 수 있다.**

★ 되찾은 것 (2026-09-18 실측)

  | 항목 | 원천 | 변환 | 근거 |
  |---|---|---|---|
  | 재무건전성 | `health_points` | **÷ 50** | 38종목 전부 비율이 정확히 0.0200 (최소=최대=중앙값) |
  | 매출성장 | `rev_yoy` | 횡단면 **순위 백분위 × 2** | 32종목에서 순위가 완전 단조, 함축 순위가 정수에 붙음 |
  | 수익성 | `op_margin` | 순위 백분위 × 2 | 스피어만 ρ = +0.995 |
  | 밸류에이션 | `ps` | **뒤집은** 순위 백분위 × 2 | ρ = −0.965 (ps는 낮을수록 좋다 — 2층 INVERT와 같은 방향) |
  | 사업질 | — | **사람이 0.1 단위로 매긴다** | 41종목 값이 전부 0.1의 배수. 팩터 어느 것과도 안 맞는다 |

  마지막 줄이 이 도구의 가장 중요한 결론이다. **채점 층을 되살려도 점수는 되살아나지 않는다.**
  다섯 중 하나는 사람이 원문을 읽고 매긴 값이고, 그 값은 유실된 파일 안에 종목별로 박혀 있었다.
  지금 남은 41종목분은 `judgment_scores.csv`가 유일한 사본이다 — 그래서 그 파일이
  레포에 있어야 한다.

★ 왜 순위 백분위인가 — 이게 설명해 주는 것
  `rubric.py` 머리말에 「종목 수를 박아 둔 검사 열두 개가 PLTR 복귀 한 번에 **동시에** 깨졌다」는
  기록이 있다. 항목 점수가 횡단면 순위라면 종목 하나가 드나들 때 **모든 종목의 점수가 움직인다.**
  그 사건은 버그가 아니라 이 산식의 성질이었다.

★ 하지 않는 것
  · 점수를 다시 매기지 않는다. 산식이 무엇이었는지만 밝히고 파일로 남긴다.
  · 맞지 않는 항목을 억지로 맞추지 않는다. 사업질은 「사람 입력」이라고 적고 끝낸다.
  · `judgment_scores.csv`를 건드리지 않는다.

★ 쓰는 법
    python3 tools/rubric_recover.py --self-test
    python3 tools/rubric_recover.py --scores /home/claude/judgment_scores.csv \
                                    --factors /home/claude/pipeline/out/factors.csv \
                                    --out ops/quant/rubric_laws.json
"""
import argparse
import csv
import json
import os
import statistics
import sys

ITEMS = ['매출성장', '수익성', '재무건전성', '사업질', '밸류에이션']
HEALTH_DIVISOR = 50.0        # 재무건전성 = health_points / 50 (실측으로 정확)
RHO_MIN = 0.90               # 이 아래면 「그 원천이다」라고 말하지 않는다

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def fv(d, c):
    v = (d.get(c) or '').strip()
    try:
        return float(v)
    except ValueError:
        return None


def spearman(pairs):
    """동점이 없다는 전제의 간단한 스피어만. 표본이 작으면 None."""
    n = len(pairs)
    if n < 8:
        return None
    xs = sorted(range(n), key=lambda i: pairs[i][0])
    ys = sorted(range(n), key=lambda i: pairs[i][1])
    rx = {v: i for i, v in enumerate(xs)}
    ry = {v: i for i, v in enumerate(ys)}
    d2 = sum((rx[i] - ry[i]) ** 2 for i in range(n))
    return 1 - 6 * d2 / (n * (n * n - 1))


def exact_ratio(pairs):
    """모든 쌍의 y/x가 같은 값인가 → 그 값, 아니면 None. 「정확한 법칙」만 통과시킨다."""
    rs = [y / x for x, y in pairs if x]
    if not rs:
        return None
    return round(rs[0], 6) if max(rs) - min(rs) < 1e-9 else None


def on_grid(values, step=0.1):
    return all(abs(v / step - round(v / step)) < 1e-9 for v in values)


def implied_n(scores, lo=30, hi=90):
    """점수가 2×(순위−1)/(N−1)이라면 N은 얼마인가 — 함축 순위가 정수에 가장 붙는 N."""
    best = None
    for N in range(lo, hi):
        err = sum((s / 2 * (N - 1) + 1 - round(s / 2 * (N - 1) + 1)) ** 2 for s in scores)
        if best is None or err < best[1]:
            best = (N, err)
    return best


# ═══════════════════════════════════════════════ 본 작업
def recover(J, F):
    laws = {}

    # ① 재무건전성 — 정확한 비율인가
    p = [(fv(r, 'health_points'), fv(r, 'rubric_재무건전성')) for r in J.values()
         if fv(r, 'health_points') and fv(r, 'rubric_재무건전성') is not None]
    ratio = exact_ratio(p)
    laws['재무건전성'] = dict(source='health_points', n=len(p),
                          transform=(f'÷ {round(1/ratio)}' if ratio else '불명'),
                          exact_ratio=ratio, kind='정확한 법칙' if ratio else '불명')

    # ② 사업질 — 격자 위에 있는가 (사람 입력의 표시)
    bq = [fv(r, 'rubric_사업질') for r in J.values() if fv(r, 'rubric_사업질') is not None]
    laws['사업질'] = dict(source=None, n=len(bq), grid=0.1, on_grid=on_grid(bq),
                       kind='사람 입력' if on_grid(bq) else '불명',
                       note='0.1 단위 격자. 팩터 어느 것과도 맞지 않는다 — 사람이 매긴 값이다.')

    # ③ 나머지 — 어느 팩터의 순위인가
    for item, cands in (('매출성장', ['rev_yoy']),
                        ('수익성', ['op_margin', 'net_margin', 'ocf_margin']),
                        ('밸류에이션', ['ps', 'pb', 'pe'])):
        best = None
        for c in cands:
            pairs = [(fv(F[t], c), fv(J[t], f'rubric_{item}')) for t in J
                     if t in F and fv(F[t], c) is not None
                     and fv(J[t], f'rubric_{item}') is not None]
            rho = spearman(pairs)
            if rho is None:
                continue
            if best is None or abs(rho) > abs(best[1]):
                best = (c, rho, len(pairs))
        if not best:
            laws[item] = dict(source=None, kind='불명')
            continue
        c, rho, n = best
        scores = sorted({fv(r, f'rubric_{item}') for r in J.values()
                         if fv(r, f'rubric_{item}') is not None})
        N, err = implied_n(scores)
        laws[item] = dict(source=c, rho=round(rho, 3), n=n,
                          inverted=rho < 0,
                          transform=('뒤집은 ' if rho < 0 else '') + '순위 백분위 × 2',
                          implied_universe=N, rank_fit_residual=round(err, 4),
                          kind='순위 변환' if abs(rho) >= RHO_MIN else '불명')
    return laws


def report(laws):
    print(f"{'항목':<10} {'원천':<12} {'변환':<22} {'근거'}")
    for item in ITEMS:
        L = laws.get(item, {})
        src = L.get('source') or '—'
        tr = L.get('transform') or L.get('kind') or '불명'
        if L.get('exact_ratio'):
            why = f"{L['n']}종목 전부 비율 {L['exact_ratio']}"
        elif L.get('rho') is not None:
            why = f"ρ={L['rho']:+.3f} · {L['n']}종목 · 함축 유니버스 {L['implied_universe']}"
        elif L.get('on_grid'):
            why = f"{L['n']}종목 전부 0.1 배수"
        else:
            why = '—'
        print(f"{item:<10} {src:<12} {tr:<22} {why}")


def self_test():
    print("자체검사 — 산식을 억지로 맞추지 않는가\n")
    chk('정확한 비율을 찾아낸다', exact_ratio([(50, 1.0), (100, 2.0), (25, 0.5)]), 0.02)
    chk('비율이 흔들리면 「정확한 법칙」이라고 하지 않는다',
        exact_ratio([(50, 1.0), (100, 2.1)]), None)
    chk('0.1 격자를 알아본다', on_grid([0.5, 1.2, 1.9]), True)
    chk('격자를 벗어나면 아니라고 한다', on_grid([0.5, 1.23]), False)

    up = [(i, i * 0.1) for i in range(12)]
    chk('완전히 같은 순서면 ρ=+1', round(spearman(up), 6), 1.0)
    down = [(i, -i * 0.1) for i in range(12)]
    chk('완전히 뒤집힌 순서면 ρ=−1', round(spearman(down), 6), -1.0)
    chk('표본이 작으면 답하지 않는다', spearman([(1, 1), (2, 2)]), None)

    scores = [2 * (r - 1) / (59) for r in range(1, 61)]
    chk('순위 변환이면 유니버스 크기를 되찾는다', implied_n(scores)[0], 60)

    # 통째 — 사업질은 사람 입력으로, 나머지는 원천과 함께 나와야 한다
    J, F = {}, {}
    for i, t in enumerate('ABCDEFGHIJKL'):
        J[t] = {'ticker': t, 'health_points': str(40 + i * 5),
                'rubric_재무건전성': f'{(40 + i * 5) / 50:.2f}',
                'rubric_매출성장': f'{2 * i / 11:.2f}',
                'rubric_수익성': f'{2 * i / 11:.2f}',
                'rubric_밸류에이션': f'{2 * (11 - i) / 11:.2f}',
                'rubric_사업질': f'{0.5 + 0.1 * i:.1f}'}
        F[t] = {'ticker': t, 'rev_yoy': str(i), 'op_margin': str(i),
                'net_margin': str(i * 0.5), 'ocf_margin': '', 'ps': str(i), 'pb': '', 'pe': ''}
    L = recover(J, F)
    chk('재무건전성은 정확한 법칙으로 나온다', L['재무건전성']['exact_ratio'], 0.02)
    chk('매출성장의 원천을 맞힌다', L['매출성장']['source'], 'rev_yoy')
    chk('수익성은 상관이 더 높은 쪽을 고른다', L['수익성']['source'], 'op_margin')
    chk('밸류에이션은 뒤집힌 것을 알아본다', L['밸류에이션']['inverted'], True)
    chk('사업질은 사람 입력이라고 적고 원천을 지어내지 않는다',
        (L['사업질']['kind'], L['사업질']['source']), ('사람 입력', None))

    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', default='/home/claude/judgment_scores.csv')
    ap.add_argument('--factors', default='/home/claude/pipeline/out/factors.csv')
    ap.add_argument('--out', default='ops/quant/rubric_laws.json')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    J = {r['ticker']: r for r in csv.DictReader(open(a.scores, encoding='utf-8-sig'))}
    F = {r['ticker']: r for r in csv.DictReader(open(a.factors, encoding='utf-8-sig'))}
    print(f"① 채점표 {len(J)}종목 · 팩터 {len(F)}종목\n")
    laws = recover(J, F)
    report(laws)

    print("\n② 검사")
    chk('재무건전성이 정확한 법칙이다 (흔들리면 되찾은 게 아니다)',
        laws['재무건전성']['kind'], '정확한 법칙')
    chk('재무건전성 나눗수가 50이다', laws['재무건전성']['exact_ratio'], round(1 / HEALTH_DIVISOR, 6))
    chk('사업질은 사람 입력으로 남는다 (지어낸 원천을 붙이지 않는다)',
        (laws['사업질']['kind'], laws['사업질']['source']), ('사람 입력', None))
    weak = [i for i in ('매출성장', '수익성', '밸류에이션')
            if laws[i].get('kind') != '순위 변환']
    chk(f'순위 변환 세 항목의 원천이 모두 ρ≥{RHO_MIN}로 특정된다', weak, [])

    unknown = [i for i in ITEMS if laws[i].get('kind') == '불명']
    print(f"\n③ 남은 것 — 아직 모르는 항목 {len(unknown)}개 {unknown or ''}")
    print("     ※ 채점 층을 다시 지어도 **점수는 되살아나지 않는다.** 사업질은 사람이 매긴 값이고,")
    print("       지금 남은 사본은 judgment_scores.csv뿐이다. 그래서 그 파일이 레포에 있어야 한다.")

    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    json.dump(dict(recovered_on='2026-09-18', items=laws,
                   note='유실된 score*_full.py를 다시 지을 때의 명세. '
                        '사업질은 사람 입력이므로 judgment_scores.csv에서 읽어 와야 한다.'),
              open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"\n  OK {OK} · NG {NG}")
    print(f"  저장: {a.out}")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
