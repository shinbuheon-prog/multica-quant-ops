# -*- coding: utf-8 -*-
"""신규10 정식 채점 드라이버 — 배치 10 (ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL)
사고로 유실된 것을 2026-09-19에 다시 지었다.

이 파일은 **껍데기다.** 산식은 `tools/rubric_score.py` 한 곳에만 있고, 배치 목록은
`ops/quant/score_batches.json`에 데이터로 있다. 옛 구조는 같은 산식을 여덟 파일에
복사해 두고 종목만 달랐다 — 한 벌을 고치면 나머지 일곱이 조용히 어긋나는 모양이라,
오늘 잡은 다른 조용한 실패들과 같은 자리였다. 그래서 복사본을 만들지 않는다.

★ 엔진을 여러 자리에서 찾는 이유
  레포에서는 `tools/rubric_score.py`지만, `bootstrap_workspace.py`가 세운 러너
  작업 공간에는 tools/ 가 통째로 없고 코드가 /home/claude/ 바로 아래에 펴진다.
  한 경로만 박아 두면 러너에서 ImportError로 죽는다 — 2026-09-18에 부트스트랩이
  ops/facts를 펴 버려 검사 263개가 조용히 죽어 있던 자리와 같은 함정이다.

결과는 **제안 파일**로만 나간다. `judgment_scores.csv`는 사람 소유이고 다른 층들의
정답지다 — 특히 사업질은 사람만 만들 수 있고 사본이 그 파일 하나뿐이다.
반영은 사람이 한다.

    python3 score10_full.py
    python3 score10_full.py --out 다른경로.csv
"""
import argparse
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in [os.path.join(_HERE, 'tools'),                    # 레포 루트에서 돌릴 때
           os.path.join(os.path.dirname(_HERE), 'tools'),   # fundamentals_pipeline/ 안에서
           os.path.join(os.getcwd(), 'tools'),
           _HERE, os.getcwd()]:
    if os.path.exists(os.path.join(_p, 'rubric_score.py')):
        sys.path.insert(0, _p)
        break
else:
    sys.exit("  \u2717 rubric_score.py 를 못 찾았다 — 이 드라이버는 그 엔진 없이는 아무 것도 "
             "하지 않는다.\n      찾아본 곳: {}".format(_HERE))

import rubric_score as RS                                          # noqa: E402

BATCH = '10'
LABEL = '신규10'
OUT = os.path.join('ops', 'quant', 'judgment_scores_proposed_10.csv')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--factors', default=None)
    ap.add_argument('--judgment', default=None)
    ap.add_argument('--out', default=OUT)
    a = ap.parse_args()

    want = RS.batches()[BATCH]
    F, J = RS.load(a.factors or RS.find('pipeline/out/factors.csv', 'out/factors.csv'),
                   a.judgment or RS.find('judgment_scores.csv',
                                         'ops/quant/judgment_scores.csv'))
    rows, meta = RS.score(F, J, want)
    print(f"\u25a0 {LABEL} 채점 — 배치 {BATCH} · {len(want)}종목")
    RS.write_proposal(rows, a.out, meta)
    err = RS.compare(rows, J)
    shown = [f"{k} {v[1]:.2f}" for k, v in err.items() if v[0]]
    print("  정답지 재현 평균오차: " + (' · '.join(shown) if shown else '비교할 값 없음'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
