# -*- coding: utf-8 -*-
"""채점 드라이버의 공통 엔진 — 유실된 score5_full.py ~ score11_full.py를 다시 짓는 자리
(2026-09-19 신설).

★ 무엇이 유실됐고 무엇이 남아 있었나
  사고에서 없어진 것은 계산(`rubric.py`)이 아니라 **드라이버 8벌**이었다.
  드라이버는 「어느 종목을, 어떤 팩터로, 어떻게 점수로 바꾸는가」를 들고 있었고,
  그 산식은 2026-09-18에 정답지(`judgment_scores.csv`의 항목 점수)와 매 실행
  계산되는 팩터를 맞대 역산해 `ops/quant/rubric_laws.json`으로 되찾았다.
  이 파일은 그 명세를 코드로 옮긴 것이다.

★ 왜 8벌이 아니라 엔진 하나인가
  옛 구조는 같은 산식을 여덟 파일에 복사해 두고 종목 목록만 달랐다. 한 벌을 고치면
  나머지 일곱이 조용히 어긋난다 — 오늘까지 잡은 조용한 실패들과 같은 모양이다.
  그래서 **산식은 여기 한 곳에만 두고**, score*_full.py는 자기 배치를 선언하는
  열몇 줄짜리 껍데기로 남긴다. 배치 자체도 코드가 아니라 데이터
  (`ops/quant/score_batches.json`)다.

★ 다섯 항목 (rubric_laws.json)
    재무건전성   health_points ÷ 50            정답지 29종목 전부 정확히 일치
    매출성장     rev_yoy   순위 백분위 × 2      ρ +1.000
    수익성       op_margin 순위 백분위 × 2      ρ +0.995
    밸류에이션   ps **뒤집은** 순위 백분위 × 2  ρ −0.965
    사업질       **사람이 0.1 단위로 매긴 값**  어느 팩터와도 안 맞는다
  총점 = 다섯 항목의 단순 합. 정답지 29종목 전부에서 합 = judgment_score였다(오차 0).

★ 사업질이 없으면 총점을 내지 않는다
  사업질은 사람만 만들 수 있고 유일한 사본이 `judgment_scores.csv`다. 없는 종목에
  0을 넣으면 「사업이 나쁜 회사」와 「아직 안 본 회사」가 같아진다. 그래서 그 자리는
  비우고 사유를 적는다 — 빈 값이 지어낸 값보다 낫다.

★ 순위 점수는 **횡단면**이라 종목 하나가 드나들면 전원이 움직인다
  `rubric.py`에 적힌 「PLTR 복귀 한 번에 검사 열두 개가 동시에 깨졌다」가 이것이다.
  버그가 아니라 산식의 성질이다. 그래서 이 엔진은 결과에 **그날의 모집단 크기**를
  같이 적는다(`universe_n`). 모집단이 다르면 같은 회사도 다른 점수가 나온다.

★ 정답지는 절대 덮지 않는다
  `judgment_scores.csv`는 사람 소유이고 다른 층들의 정답지다. 이 도구는 **제안 파일**
  에만 쓰고, 파일 이름이 judgment_scores.csv이면 아예 거부한다(--out 검사).
  반영은 사람이 한다.

★ 오늘 재 본 재현 정확도 (2026-09-19, factors.csv 69종목 기준)
    매출성장    평균오차 0.07 · 최대 0.15 · 0.2 이내 30/30
    수익성      평균오차 0.05 · 최대 0.21 · 0.2 이내 28/29
    밸류에이션  평균오차 0.12 · 최대 0.52 · 0.2 이내 23/29
  남는 오차는 산식이 틀려서가 아니라 **모집단이 달라서**다 — 정답지는 그때의
  60·65·85종목 횡단면에서 나왔고 오늘은 52·45·52종목이다. 밸류에이션이 가장
  어긋나는 것도 그때 모집단(85)이 오늘(52)과 가장 멀기 때문이다.
  그래서 이 도구는 「맞다/틀리다」가 아니라 **재현 오차를 숫자로 내놓는다.**

사용법
    python3 tools/rubric_score.py --batch 10 --out ops/quant/judgment_scores_proposed.csv
    python3 tools/rubric_score.py --all --compare      # 정답지와 재현 오차만 본다
    python3 tools/rubric_score.py --self-test
"""
import argparse
import csv
import json
import os
import statistics
import sys

ITEMS = ['매출성장', '수익성', '재무건전성', '사업질', '밸류에이션']
RANK_ITEMS = {'매출성장': ('rev_yoy', False),
              '수익성': ('op_margin', False),
              '밸류에이션': ('ps', True)}     # True = 작을수록 좋다
HEALTH_DIVISOR = 50.0
PROTECTED = 'judgment_scores.csv'            # 사람 소유 — 이 이름으로는 절대 안 쓴다

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def find(*names):
    """워크스페이스마다 파일이 다른 자리에 놓인다 — 찾아서 쓴다.

    ★ 왜 필요한가 — 부트스트랩이 폴더를 펴 버린다
      `tools/bootstrap_workspace.py`는 `ops/quant`를 **평평하게** 펴서
      /home/claude/ 바로 아래에 둔다. 그래서 레포에서는
      `ops/quant/score_batches.json`인 파일이 러너 작업 공간에서는
      `/home/claude/score_batches.json`이 된다. 한쪽 경로만 박아 두면
      다른 쪽에서 조용히 FileNotFoundError로 죽는다 — 2026-09-18에
      `judgment_scores.csv` 하나 때문에 검사 348개가 갈렸던 자리와 같다.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    roots = ['', os.getcwd(), here, os.path.dirname(here)]
    for n in names:
        for r in roots:
            cand = os.path.join(r, n) if r else n
            if os.path.exists(cand):
                return cand
    return names[0]          # 없으면 첫 후보를 그대로 돌려준다(오류 메시지가 그걸 가리킨다)



def num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def rank_score(values, invert=False):
    """{티커: 팩터값} → {티커: 0~2점}.

    좋을수록 2점. invert면 작을수록 좋다(ps 같은 배수). 값이 없는 종목은 아예
    모집단에서 빠진다 — 0으로 세면 「모르는 회사」가 「최악인 회사」가 된다.
    동점은 같은 백분위를 받는다(평균 순위).
    """
    have = {t: v for t, v in values.items() if v is not None}
    n = len(have)
    if n == 0:
        return {}, 0
    if n == 1:
        return {t: 1.0 for t in have}, 1          # 비교 대상이 없으면 한가운데
    keyed = sorted(have, key=lambda t: (-have[t] if invert else have[t]))
    # 동점 평균 순위
    pos, i = {}, 0
    while i < n:
        j = i
        while j + 1 < n and have[keyed[j + 1]] == have[keyed[i]]:
            j += 1
        avg = (i + j) / 2
        for k in range(i, j + 1):
            pos[keyed[k]] = avg
        i = j + 1
    return {t: round(pos[t] / (n - 1) * 2, 2) for t in have}, n


def load(factors_path, judgment_path):
    """없으면 트레이스백 대신 **누가 만드는 파일인지**를 말하고 죽는다.

    팩터는 2층(`pipeline/s2_factors.py`)이 만들고 채점 층들은 그 뒤에 돈다.
    작업 공간을 막 세운 직후에는 아직 없는 게 정상이다 — 「파일이 없다」만
    던지면 고장인지 순서인지 구분이 안 된다.
    """
    for path, who in [(factors_path, '2층 pipeline/s2_factors.py 가 만든다 — '
                                     '파이프라인을 먼저 돌리십시오'),
                      (judgment_path, '사람 소유 대장이다 — 작업 공간에 넣어 줘야 한다')]:
        if not os.path.exists(path):
            raise SystemExit(f"  \u2717 {path} 가 없다.\n      {who}")
    F = list(csv.DictReader(open(factors_path, encoding='utf-8-sig')))
    J = list(csv.DictReader(open(judgment_path, encoding='utf-8-sig')))
    return F, J


def score(F, J, tickers=None):
    """→ (rows, meta). rows는 종목별 다섯 항목 + 총점 + 사유."""
    human = {r['ticker']: r for r in J}
    ranks, universe = {}, {}
    for item, (col, inv) in RANK_ITEMS.items():
        ranks[item], universe[item] = rank_score(
            {r['ticker']: num(r.get(col)) for r in F}, invert=inv)

    want = list(tickers) if tickers else [r['ticker'] for r in F]
    rows = []
    for t in want:
        h = human.get(t, {})
        vals, why = {}, []

        hp = num(h.get('health_points'))
        vals['재무건전성'] = round(hp / HEALTH_DIVISOR, 2) if hp is not None else None
        if hp is None:
            why.append('재무건전성: health_points 없음')

        quality = num(h.get('rubric_사업질'))
        vals['사업질'] = quality
        if quality is None:
            why.append('사업질: 사람이 매긴 값이 없음 — 이 자리는 도구가 못 만든다')

        for item in RANK_ITEMS:
            v = ranks[item].get(t)
            vals[item] = v
            if v is None:
                why.append(f'{item}: {RANK_ITEMS[item][0]} 값이 없어 모집단에서 빠짐')

        total = (round(sum(vals[i] for i in ITEMS), 2)
                 if all(vals[i] is not None for i in ITEMS) else None)
        if total is None and not why:
            why.append('총점: 항목이 비어 있다')

        row = {'ticker': t}
        row.update({'rubric_' + i: ('' if vals[i] is None else f'{vals[i]:.2f}')
                    for i in ITEMS})
        row['judgment_score'] = '' if total is None else f'{total:.2f}'
        row['rubric_n'] = sum(1 for i in ITEMS if vals[i] is not None)
        row['note'] = ' · '.join(why)
        rows.append(row)

    meta = {'universe_n': universe,
            'factors_rows': len(F),
            'scored': sum(1 for r in rows if r['judgment_score'])}
    return rows, meta


def compare(rows, J):
    """제안값과 정답지를 항목별로 맞대 재현 오차를 낸다 → {항목: (n, 평균, 최대)}."""
    key = {r['ticker']: r for r in J}
    out = {}
    for item in ITEMS:
        errs = []
        for r in rows:
            a = num(key.get(r['ticker'], {}).get('rubric_' + item))
            b = num(r['rubric_' + item])
            if a is not None and b is not None:
                errs.append(abs(a - b))
        out[item] = (len(errs),
                     round(statistics.mean(errs), 3) if errs else None,
                     round(max(errs), 3) if errs else None)
    return out


def write_proposal(rows, out_path, meta):
    if os.path.basename(out_path) == PROTECTED:
        raise SystemExit(
            f"  ✗ {PROTECTED} 로는 쓰지 않는다 — 사람 소유 파일이자 다른 층들의 정답지다.\n"
            "      제안은 다른 이름으로 내보내고, 반영은 사람이 한다.")
    cols = ['ticker'] + ['rubric_' + i for i in ITEMS] + ['judgment_score', 'rubric_n', 'note']
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print(f"■ 제안 {len(rows)}종목 → {out_path}")
    print(f"  모집단: " + ' · '.join(f"{k} {v}종목" for k, v in meta['universe_n'].items()))
    blank = [r['ticker'] for r in rows if not r['judgment_score']]
    if blank:
        print(f"  총점을 못 낸 종목 {len(blank)}개: {', '.join(blank)}")
        for r in rows:
            if not r['judgment_score']:
                print(f"     · {r['ticker']}: {r['note']}")


def self_test():
    print("자체검사 — 산식이 정답지를 재현하는가, 그리고 비면 비운 채로 두는가\n")

    # ── 순위 점수의 성질 ────────────────────────────────────────────────
    s, n = rank_score({'A': 1, 'B': 2, 'C': 3})
    chk('가장 좋은 값이 2점, 가장 나쁜 값이 0점', (s['C'], s['A']), (2.0, 0.0))
    chk('한가운데는 1점', s['B'], 1.0)
    chk('모집단 수를 같이 돌려준다', n, 3)
    si, _ = rank_score({'A': 1, 'B': 2, 'C': 3}, invert=True)
    chk('뒤집으면 작은 값이 2점(ps처럼 낮을수록 좋은 팩터)', (si['A'], si['C']), (2.0, 0.0))
    st, nt = rank_score({'A': 5, 'B': 5, 'C': 1})
    chk('동점은 같은 점수를 받는다', st['A'], st['B'])
    sm, nm = rank_score({'A': 1, 'B': None, 'C': 3})
    chk('값이 없는 종목은 0점이 아니라 모집단에서 빠진다', ('B' in sm, nm), (False, 2))
    chk('한 종목뿐이면 한가운데(1점) — 비교 대상이 없다', rank_score({'A': 7})[0]['A'], 1.0)

    # ── 다섯 항목과 총점 ────────────────────────────────────────────────
    F = [{'ticker': 'AA', 'rev_yoy': '10', 'op_margin': '20', 'ps': '1'},
         {'ticker': 'BB', 'rev_yoy': '5', 'op_margin': '10', 'ps': '5'},
         {'ticker': 'CC', 'rev_yoy': '1', 'op_margin': '1', 'ps': '9'}]
    J = [{'ticker': 'AA', 'health_points': '75', 'rubric_사업질': '1.60'},
         {'ticker': 'BB', 'health_points': '50', 'rubric_사업질': '1.00'},
         {'ticker': 'CC', 'health_points': '', 'rubric_사업질': ''}]
    rows, meta = score(F, J)
    R = {r['ticker']: r for r in rows}
    chk('재무건전성은 health_points ÷ 50', R['AA']['rubric_재무건전성'], '1.50')
    chk('사업질은 사람이 매긴 값을 그대로 쓴다', R['AA']['rubric_사업질'], '1.60')
    # AA: 매출성장 2 + 수익성 2 + 재무건전성 1.5 + 사업질 1.6 + 밸류에이션 2 = 9.1
    chk('총점은 다섯 항목의 합', R['AA']['judgment_score'], '9.10')
    chk('밸류에이션은 ps가 낮은 쪽이 높은 점수', R['AA']['rubric_밸류에이션'], '2.00')
    chk('사업질이 없으면 총점을 내지 않는다(0으로 안 채운다)',
        R['CC']['judgment_score'], '')
    chk('못 낸 이유를 적는다', '사업질' in R['CC']['note'], True)
    chk('건전성도 없으면 그 자리도 비운다', R['CC']['rubric_재무건전성'], '')
    chk('몇 항목을 실제로 쟀는지 같이 낸다', R['CC']['rubric_n'], 3)
    chk('총점을 낸 종목 수를 센다', meta['scored'], 2)

    # ── 정답지 보호 ─────────────────────────────────────────────────────
    try:
        load('없는_팩터.csv', '없는_대장.csv')
        chk('입력이 없으면 누가 만드는 파일인지 말하고 죽는다', False, True)
    except SystemExit as e:
        chk('입력이 없으면 누가 만드는 파일인지 말하고 죽는다', '2층' in str(e), True)

    try:
        write_proposal(rows, '/tmp/judgment_scores.csv', meta)
        chk('정답지 이름으로는 쓰지 못한다', False, True)
    except SystemExit:
        chk('정답지 이름으로는 쓰지 못한다', True, True)

    # ── 재현 오차 계산 ──────────────────────────────────────────────────
    keyJ = [{'ticker': 'AA', 'rubric_수익성': '2.00'},
            {'ticker': 'BB', 'rubric_수익성': '0.50'}]
    c = compare(rows, keyJ)
    chk('재현 오차를 항목별로 낸다(수익성 AA 0.00 · BB 0.50 → 평균 0.25)',
        (c['수익성'][0], c['수익성'][1]), (2, 0.25))
    chk('정답지에 없는 항목은 오차를 안 만든다', c['사업질'][0], 0)

    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def batches(path=None):
    path = path or find('ops/quant/score_batches.json', 'score_batches.json',
                        '../ops/quant/score_batches.json')
    return json.load(open(path, encoding='utf-8'))['batches']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--factors', default=None)
    ap.add_argument('--judgment', default=None)
    ap.add_argument('--batches', default=None)
    ap.add_argument('--batch', help='score_batches.json 의 배치 이름 (예: 10)')
    ap.add_argument('--tickers', help='쉼표로 구분한 종목 목록')
    ap.add_argument('--all', action='store_true', help='factors.csv 전체')
    ap.add_argument('--out', help='제안 파일 경로 (judgment_scores.csv 는 거부됨)')
    ap.add_argument('--compare', action='store_true', help='정답지와의 재현 오차를 낸다')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    F, J = load(a.factors or find('pipeline/out/factors.csv', 'out/factors.csv'),
                a.judgment or find('judgment_scores.csv', 'ops/quant/judgment_scores.csv'))
    if a.batch:
        want = batches(a.batches)[a.batch]
    elif a.tickers:
        want = [t.strip().upper() for t in a.tickers.split(',') if t.strip()]
    elif a.all:
        want = None
    else:
        ap.error('--batch / --tickers / --all 중 하나가 필요합니다')

    rows, meta = score(F, J, want)
    if a.out:
        write_proposal(rows, a.out, meta)
    else:
        print(f"■ {len(rows)}종목 채점 · 총점 낸 것 {meta['scored']}개")
        print("  모집단: " + ' · '.join(f"{k} {v}종목" for k, v in meta['universe_n'].items()))
    if a.compare:
        print("\n■ 정답지 재현 오차 (모집단이 다르면 같은 회사도 다른 점수가 나온다)")
        for item, (n, mean, mx) in compare(rows, J).items():
            if n:
                print(f"  {item:<6} n={n:3d}  평균 {mean:.2f} · 최대 {mx:.2f}")
            else:
                print(f"  {item:<6} 정답지에 비교할 값이 없다")
    return 0


if __name__ == '__main__':
    sys.exit(main())
