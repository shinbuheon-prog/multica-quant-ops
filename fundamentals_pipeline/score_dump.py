# -*- coding: utf-8 -*-
"""채점 근거 덤프 한 벌. score5~11이 같은 모양으로 남긴다.

★ 왜 만들었나 (2026-09-07)
  score5·score5b는 채점이 끝나면 「무엇을 왜 그렇게 매겼는가」를 JSON으로 남기고,
  build_score5_section.py가 그것을 읽어 대시보드 섹션을 만든다. 그런데 그 패턴이
  **score6에서 끊겼다** — score6은 덤프만 하고 읽는 곳이 없었고, score7~11은
  덤프조차 없었다. 그래서 최근에 채점한 30종목은 판정점수 한 칸만 남고
  **항목별 점수·건전성 구성·핵심 배수가 어디에도 안 보였다.**

  「만들다 만 것」이 조용히 남는 자리였다. 2026-09-07 미사용 산출물을 훑다가
  score6_full.json이 아무도 안 읽는 파일로 잡혀 드러났다.

★ 왜 모듈인가
  같은 날 rubric.py로 계산 사본 여덟 벌을 한 벌로 줄였다. 덤프 코드를 여덟 벌
  복사하면 그 실수를 그대로 되풀이하는 것이다. 각 스크립트에는 **호출 한 줄**만 둔다.

★ 무엇을 담는가 — 채점에 실제로 쓰인 값만
  항목별 점수(items)는 res[t][0] 그대로다. 여기서 새로 계산하지 않는다.
  건전성·핵심배수·재검토 조건은 각 스크립트가 이미 만든 값을 받아 옮기기만 한다.
"""
import json, os

OUT = '/home/claude/pipeline/out'


def dump(name, tickers, res, *, health=None, key_multiple=None, requires=None,
         win_end=None, oneoff=None, scored_on=None, **extra):
    """pipeline/out/score{name}_full.json 을 score5와 같은 모양으로 쓴다.

    name        : '7' → score7_full.json (score5b는 '5b')
    tickers     : 이 스크립트가 채점한 종목
    res         : {t: (items_dict, have_list, total[, dirty])}
    health      : {t: (points, grade, weight[, n_items])} — 없으면 생략
    key_multiple: 함수 또는 dict
    requires    : {t: 재검토 조건 문구}
    win_end     : {t: TTM 창 끝}
    oneoff      : {t: [일회성 오염 문구]}
    """
    def _km(t):
        if key_multiple is None:
            return ''
        return key_multiple(t) if callable(key_multiple) else key_multiple.get(t, '')

    scores = {}
    for t in tickers:
        r = res[t]
        row = dict(total=r[2], items=r[0], scored_items=sorted(r[1]),
                   n_items=len(r[1]), key_multiple=_km(t),
                   requires=(requires or {}).get(t, ''))
        h = (health or {}).get(t)
        if h:
            row.update(health_points=h[0], health_grade=h[1],
                       health_weight_computed=h[2])
            if len(h) > 3:
                row['health_items'] = h[3]
        if r[3:]:
            row['oneoff_dirty'] = bool(r[3])
        scores[t] = row

    payload = dict(generated=scored_on, script=f'score{name}_full.py',
                   scores=scores)
    if win_end:
        payload['win_end'] = win_end
    if oneoff:
        payload['oneoff'] = oneoff
    payload.update(extra)

    path = f'{OUT}/score{name}_full.json'
    json.dump(payload, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return path
