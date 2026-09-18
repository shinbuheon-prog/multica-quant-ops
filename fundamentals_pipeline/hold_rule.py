# -*- coding: utf-8 -*-
"""「채점 항목이 3개 미만이면 점수를 내지 않는다」 규칙 한 벌.

★ 왜 이 규칙이 있나
  5항목 루브릭은 **산출된 항목만으로 10점 환산**한다(sum ÷ 개수×2 × 10). 그래서
  2항목짜리 총점과 5항목짜리 총점이 겉보기에 같은 축에 놓인다. 하지만 2개짜리는
  「이 회사의 성장·수익성·밸류에이션을 모른 채 매긴 점수」다. 같은 표에 나란히 놓고
  순위를 매기면 **모르는 것이 강점처럼 보인다.**

  2026-09-07 PLTR이 이 규칙으로 9.0을 잃었다(그날 오후 공시일을 확보해 7.6으로 복귀).
  CCJ·SOFI도 같은 이유로 보류 중이다.

★ 왜 모듈인가
  score10·score11이 각자 30줄씩 같은 코드를 갖고 있었다. 같은 날 rubric.py로
  계산 사본 여덟 벌을 한 벌로 줄여 놓고 이 규칙만 다시 복사하면 앞뒤가 안 맞는다.

★ 이 함수가 하지 않는 일
  점수를 고치지 않는다. 「낼 수 있는가/없는가」만 가르고, 못 내는 이유를
  unscored_reasons.json에 적는다. 회사 평가가 아니라 **자료 상태**를 적는 파일이다.
"""
import json, os

MIN_ITEMS = 3

# ── 경로는 **이 파일이 놓인 자리** 기준이다 (2026-09-07 저녁, 뮤테이션 점검 중 발견) ──
#   ★ 왜 절대경로가 아닌가: 뮤테이션 테스트는 코드를 /tmp/mut_sandbox로 복사해 돌린다.
#     경로가 '/home/claude/…'로 박혀 있으면 **모래상자에서 돌린 시험이 실제 대장을 고친다.**
#     MIN_ITEMS를 1로 바꾼 변이가 score8을 돌리면 RVMD가 채점 대상이 되고, 이 모듈은
#     그 자리에서 진짜 unscored_reasons.json의 RVMD 줄을 지운다 — 시험이 사실을 바꾼다.
#     rubric_edge_test는 PATH를 임시 폴더로 갈아끼워 이걸 피하고 있었지만,
#     **피하는 쪽이 아니라 새는 쪽을 막는 게 맞다.**
#   ★ 평소 실행에서는 값이 그대로다 — hold_rule.py가 /home/claude에 있으므로.
_DIR = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(_DIR, 'unscored_reasons.json')
JUDG = os.path.join(_DIR, 'judgment_scores.csv')


# ── 판정을 **내리는** 변경은 실행 전에 사람에게 묻는다 (2026-09-07 저녁) ──────────
#   ★ 왜: 같은 날 RVMD 6.3점을 내리고 **나서** 보고했다. 규칙상 맞는 판단이었고 근거도
#     적었지만 순서가 반대였다. 그런데 같은 날 파일을 지울 때는 승인을 받았다.
#     어느 쪽이 되돌리기 어려운지 생각하면 이상하다 — 파일은 다시 만들면 되고,
#     철회한 점수는 사람의 판단 이력에 남는다. 승인 문턱이 위험도가 아니라
#     **도구가 강제하느냐**로 정해져 있었다.
#   ★ 규칙: 이미 점수가 있는 종목을 보류로 내리는 것은 사전 승인 대상이다.
#     새로 채점하거나 점수를 올리는 것은 그대로 진행한다.
#   ★ 강제 방법: 환경변수 HOLD_APPROVED에 그 티커가 없으면 **하향을 실행하지 않고**
#     무엇을 하려 했는지만 찍는다. 파이프라인은 안 죽는다(기존 점수가 그대로 남는다).
import os as _os

def _approved(t):
    return t in {x.strip() for x in _os.environ.get('HOLD_APPROVED', '').split(',') if x.strip()}


def apply(tickers, res, scored_on, reasons=None):
    """(HOLD, SCORED)를 돌려주고 unscored_reasons.json을 갱신한다.

    tickers  : 이 스크립트가 다룬 종목
    res      : {t: (items, have, total, ...)} — have가 산출된 항목 목록
    reasons  : {t: {...}} 손으로 적은 상세 사유(없으면 기본 문구)
    """
    hold = sorted(t for t in tickers if len(res[t][1]) < MIN_ITEMS)

    # ── 사전 승인 관문 ───────────────────────────────────────────────────────
    #   이미 점수가 있는 종목을 내리는 것만 걸린다. 처음부터 점수가 없던 종목은
    #   내릴 것이 없으므로 그대로 보류로 간다.
    _scored_now = set()
    _j = JUDG
    if os.path.exists(_j):
        import csv as _csv
        _scored_now = {r['ticker'] for r in _csv.DictReader(open(_j, encoding='utf-8-sig'))
                       if (r.get('judgment_score') or '').strip()}
    _needs = [t for t in hold if t in _scored_now and not _approved(t)]
    if _needs:
        print("  ⏸ 사전 승인 필요 — 아래 종목의 **기존 점수를 내리려** 합니다. 이번 회차엔 안 내립니다.")
        for t in _needs:
            _got = ' · '.join(sorted(res[t][1])) or '없음'
            print(f"       {t}: 채점 항목 {len(res[t][1])}개({_got}) < {MIN_ITEMS} — "
                  f"규칙상 보류 대상이지만 승인 전까지 기존 점수를 유지합니다.")
        print(f"       승인하려면: HOLD_APPROVED={','.join(_needs)} bash run_pipeline.sh")
        hold = [t for t in hold if t not in _needs]

    scored = [t for t in tickers if t not in hold]

    prev = json.load(open(PATH, encoding='utf-8')) if os.path.exists(PATH) else {'종목': {}}
    prev.setdefault('종목', {})
    # 채점된 종목의 사유는 지운다 — 설명이 실물보다 오래 사는 것을 막는다.
    for t in scored:
        prev['종목'].pop(t, None)
    for t in hold:
        prev['종목'][t] = (reasons or {}).get(t, {
            '보류사유': f'채점 항목이 {len(res[t][1])}개뿐이라 다른 종목과 같은 축에 놓을 수 없다.',
            '무엇이_없나': [f'{k} 결측' for k, v in res[t][0].items() if v is None],
            '기록일': scored_on,
        })
    json.dump(prev, open(PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return hold, scored
