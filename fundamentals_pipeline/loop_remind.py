# -*- coding: utf-8 -*-
"""밀린 루틴을 짧게 알린다 — 특히 파이프라인 재실행이 조용히 넘어가지 않게.

★ 왜 이 모양인가 (2026-09-23)
  loop_health.py는 「무엇이 밀렸나」를 다 보여 준다. 그런데 표 15줄은 알림으로 쓸 수 없다 —
  읽는 데 품이 들면 안 읽고, 안 읽으면 밀린 채로 또 한 주가 간다.
  이 스크립트는 **지금 손대야 할 것 하나**를 골라 서너 줄로 만든다.

★ 어떻게 고르나
  급한 순서는 「밀리면 무엇이 멈추나」로 정한다(RANK). 파이프라인 재실행이 1순위인 이유는
  그것이 멈추면 시트·화면·기준일이 전부 그 자리에 머물기 때문이다 — 다른 루틴이 다 돌아도 소용이 없다.

★ 조르지 않는다
  같은 루틴이 계속 밀리면 횟수를 세어 말투를 한 단계씩 올리되, 하루에 같은 내용을 두 번 알리지 않는다.
  상태는 06_데이터·대장/loop_remind_state.json에 남는다(연속 횟수 · 마지막 알림일).

사용:
  python3 loop_remind.py                 # 알릴 것이 있으면 본문을 낸다
  python3 loop_remind.py --quiet-clean   # 이상 없으면 아무것도 내지 않는다(알림용)
  python3 loop_remind.py --dry-run       # 상태 파일을 고치지 않는다
"""
import argparse
import datetime as dt
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
L = f'{ROOT}/06_데이터·대장'
HEALTH = f'{L}/loop_health.json'
FRESH = f'{L}/freshness_ledger.json'
STATE = f'{L}/loop_remind_state.json'

# 급한 순서 — 낮을수록 먼저. 「밀리면 무엇이 멈추나」로 정한다.
RANK = {
    'pipeline-run': (1, '이게 멈추면 시트·화면·기준일이 전부 그 자리에 머문다'),
    'price-collect': (2, '7일을 넘기면 일부 종목이 횡단면에서 통째로 빠진다'),
    'sheet-upload': (3, '시트를 보는 사람과 화면을 보는 사람이 다른 값을 본다'),
    'external-jobs': (4, '예약작업 결과를 확인하지 못하면 루프 상태를 말할 수 없다'),
    'deep-analysis': (5, '심층분석 커버리지가 멈춘다'),
    'macro-refresh': (6, '매크로 카드가 옛 조회 시점에 머문다'),
    'ark-refresh': (7, '시트 ARK편입수에 ⚠만료가 붙는다'),
    'allocation-review': (8, '전략 비중이 드리프트한 채 남는다'),
    'workbook-rebuild': (9, '목표주가의 분모가 낡는다'),
    'score-review': (10, '판정·건전성이 낡은 채 카드에 뜬다'),
}
TONE = {1: '', 2: '두 번째 알림이다. ', 3: '세 번째 이상이다 — 이번 주에 하지 않으면 다음 주 숫자도 이 자리에 머문다. '}


def load(p, default=None):
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else (default if default is not None else {})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quiet-clean', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--asof', default=dt.date.today().isoformat())
    a = ap.parse_args()
    today = a.asof

    h = load(HEALTH)
    if not h:
        print('loop_health.json이 없다 — loop_health.py를 먼저 돌린다')
        return 0
    f = load(FRESH)
    late = [x for x in h['루틴'] if x['상태'] == '밀림']
    late.sort(key=lambda x: (RANK.get(x['id'], (99, ''))[0], -(x['경과일'] or 0)))
    st = load(STATE, {'_설명': '같은 루틴이 몇 주째 밀렸는지와 마지막으로 알린 날. 조르지 않기 위한 파일이다.',
                      'streak': {}, 'last_notified': {}})

    # 연속 횟수 갱신: 이번에 밀린 것은 +1, 풀린 것은 0으로 지운다
    for x in late:
        st['streak'][x['id']] = st['streak'].get(x['id'], 0) + 1
    for k in list(st['streak']):
        if k not in {x['id'] for x in late}:
            st['streak'].pop(k)

    if not late:
        if not a.quiet_clean:
            print(f"[{today}] 밀린 루틴 없음 · 루프 {h['요약']['정상']}/{len(h['루틴'])}"
                  f" · 데이터 기준 {f.get('data_asof', '—')}")
        if not a.dry_run:
            st['last_notified'] = {}
            json.dump(st, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        return 0

    top = late[0]
    n = st['streak'].get(top['id'], 1)
    already = st.get('last_notified', {}).get(top['id']) == today
    if already and a.quiet_clean:
        return 0

    why = RANK.get(top['id'], (99, ''))[1]
    lines = [
        f"[{today}] 밀린 루틴 {len(late)}건 · 데이터 기준 {f.get('data_asof', '—')}"
        f" · 신선도 {f.get('signal', '—')}",
        f"먼저 할 것 — {top['이름']} ({top['경과일']}일째, 허용 {top['허용_경과일']}일)",
        f"  {TONE.get(min(n, 3), '')}{why}",
        f"  밀리면 화면에서: {top['밀리면']}",
    ]
    if len(late) > 1:
        lines.append('  나머지: ' + ' · '.join(f"{x['이름'].split('(')[0].strip()} {x['경과일']}일" for x in late[1:]))
    if h['요약']['기록없음']:
        lines.append(f"  기록없음 {h['요약']['기록없음']}건 — 정상이 아니라 확인하지 못한 것이다")
    if h['요약'].get('수동확인'):
        # 2026-10-12 — 기록없음에서 갈라낸 것. 밀림이 아니므로 알림의 「먼저 할 것」에는 오르지 않는다
        lines.append(f"  수동확인 {h['요약']['수동확인']}건 — 사람이 하는 일이라 레포가 못 본다(밀림 아님)")
    print('\n'.join(lines))

    if not a.dry_run:
        st.setdefault('last_notified', {})[top['id']] = today
        json.dump(st, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return 0


if __name__ == '__main__':
    sys.exit(main())
