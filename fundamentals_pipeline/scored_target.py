# -*- coding: utf-8 -*-
"""채점 대상 종목수를 **박지 않고 유도한다**.

전에는 각 score*_full.py가 "66종목"처럼 숫자를 박아 뒀다. 유니버스가 늘거나
보류 종목이 풀릴 때마다 8개 파일을 손으로 고쳐야 했고, 한 번은 PLTR이 채점에
복귀하자 검사 6개가 동시에 깨졌다 — 사실이 바뀐 게 아니라 목록이 낡은 것이었다.

이제는 두 원천에서 계산한다:
  · pipeline/out/universe.csv  — 지금 유니버스에 있는 종목 (s0층이 먼저 돈다)
  · unscored_reasons.json      — 데이터가 없어 채점을 보류한 종목과 그 사유

  채점되어야 할 종목수 = 유니버스 − 보류

유니버스가 69→70이 되거나 보류가 풀리면 이 함수가 알아서 따라간다.
원천이 없으면 (None, ...)을 돌려주고, 호출부는 검사를 건너뛴다 —
빈 out/에서 처음 돌릴 때 파이프라인이 죽지 않게 하기 위해서다.
"""
import csv, json, os

UNIV = '/home/claude/pipeline/out/universe.csv'
HOLD = '/home/claude/unscored_reasons.json'


def scored_target():
    """(채점대상수, 유니버스수, 보류종목 set) — 못 구하면 (None, None, set())."""
    if not os.path.exists(UNIV):
        return None, None, set()
    n = len(list(csv.DictReader(open(UNIV, encoding='utf-8-sig'))))
    held = set()
    if os.path.exists(HOLD):
        held = set(json.load(open(HOLD, encoding='utf-8')).get('종목', {}))
    return n - len(held), n, held


def label(new_n=0):
    """검사 문구용 설명. 숫자를 문구에도 박지 않기 위해 여기서 만든다."""
    tgt, n, held = scored_target()
    if tgt is None:
        return "유니버스 미생성 — 검사 건너뜀"
    h = '·'.join(sorted(held)) or '없음'
    return f"유니버스 {n} − 보류 {len(held)}({h}) = {tgt}종목" + (f", 이 스크립트 몫 {new_n}" if new_n else "")
