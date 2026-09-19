# -*- coding: utf-8 -*-
"""신규10 정식 채점 드라이버 — 배치 10 (ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL)
사고로 유실된 것을 2026-09-19에 다시 지었다.

이 파일은 **껍데기다.** 산식은 `tools/rubric_score.py` 한 곳에만 있고, 배치 목록은
`ops/quant/score_batches.json`에 데이터로 있다. 옛 구조는 같은 산식을 여덟 파일에
복사해 두고 종목만 달랐다 — 한 벌을 고치면 나머지 일곱이 조용히 어긋나는 모양이라,
오늘 잡은 다른 조용한 실패들과 같은 자리였다. 그래서 복사본을 만들지 않는다.

결과는 **제안 파일**로만 나간다. `judgment_scores.csv`는 사람 소유이고 다른 층들의
정답지다 — 특히 사업질은 사람만 만들 수 있고 사본이 그 파일 하나뿐이다.
반영은 사람이 한다.

    python3 score10_full.py
    python3 score10_full.py --out 다른경로.csv
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools'))
import rubric_score as RS                                          # noqa: E402

BATCH = '10'
OUT = 'ops/quant/judgment_scores_proposed_10.csv'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--factors', default='pipeline/out/factors.csv')
    ap.add_argument('--judgment', default='judgment_scores.csv')
    ap.add_argument('--out', default=OUT)
    a = ap.parse_args()

    want = RS.batches()[BATCH]
    F, J = RS.load(a.factors, a.judgment)
    rows, meta = RS.score(F, J, want)
    print(f"■ 신규10 채점 — 배치 {BATCH} · {len(want)}종목")
    RS.write_proposal(rows, a.out, meta)
    err = RS.compare(rows, J)
    shown = [f"{k} {v[1]:.2f}" for k, v in err.items() if v[0]]
    print("  정답지 재현 평균오차: " + (' · '.join(shown) if shown else '비교할 값 없음'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
