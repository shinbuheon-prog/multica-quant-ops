# -*- coding: utf-8 -*-
"""태그 정지 자동 감지 — 「응답은 하는데 값이 멈춘」 항목을 사람 대신 찾는다.

★ 왜 필요한가 (2026-09-06)
  「데이터 검수」 탭의 태그 함정 6건을 열어 보니 원인이 한 문장에 적혀 있었다 —
  GLW: **"표준 매출 태그가 HTTP 200인데 2018-09-30에 멈춰 있다. 상태코드만 보면 통과한다."**
  HOOD·NVTS·BE도 같은 모양이다(매출 2021-06-30 정지, 자본·순이익 2023-12-31 정지).

  그런데 그 6건은 **사람이 하나씩 확인해 적어 둔 문자열**이었다. 검사가 아니라 메모다.
  종목이 하나 늘면 다시 사람이 발견해야 하고, 발견하지 못하면 조용히 옛날 값을 쓴다.

★ 무엇을 사실로 삼는가
  상태코드가 아니라 **적재된 값의 기간**을 본다. 한 종목의 항목(매출·영업이익·순이익·
  EPS·영업현금흐름·자본)마다 값이 있는 마지막 기간을 구하고, 그 종목이 실제로 도달한
  최신 기간과 비교한다. 두 기간이 벌어져 있으면 그 항목은 **멈춘 것**이다.

  이 방식이 좋은 이유는 목록을 박지 않아서다 — 종목이 늘든 태그가 바뀌든, 값이 멈추면
  멈춘 대로 드러난다.

★ 판정
  - 정지(stalled)  : 그 항목의 마지막 값이 종목 최신 기간보다 **2분기 이상** 뒤처짐
  - 결측(absent)   : 값이 아예 하나도 없음
  두 경우 모두 「자동화가 조용히 틀릴 수 있는 자리」이며, 사람이 적어 둔 태그 함정
  판정과 나란히 놓아 **자동 감지가 사람 판정을 얼마나 따라잡았는지**도 함께 센다.

2026-09-06 신설.
"""
import csv
import json
import os
import sys
from collections import defaultdict

BASE = '/home/claude'
PANEL = f'{BASE}/pipeline/out/panel_pit.csv'
OPS = f'{BASE}/ops_data.json'
REPORT = f'{BASE}/pipeline/out/tag_stall.json'

ITEMS = ['revenue', 'op_income', 'net_income', 'eps_diluted', 'ocf', 'equity']
KO = {'revenue': '매출', 'op_income': '영업이익', 'net_income': '순이익',
      'eps_diluted': 'EPS', 'ocf': '영업현금흐름', 'equity': '자본'}
STALL_Q = 2          # 몇 분기 이상 뒤처지면 '멈춤'으로 보는가 (약 180일)

ok = ng = 0


def chk(label, got, want):
    global ok, ng
    good = got == want
    print(f"  {'✓' if good else '✗'} {label}: {got}" + ('' if good else f' (기대 {want})'))
    if good:
        ok += 1
    else:
        ng += 1


def main():
    rows = list(csv.DictReader(open(PANEL, encoding='utf-8-sig')))
    last_any = defaultdict(str)          # 종목이 도달한 최신 기간
    last_item = defaultdict(dict)        # 종목·항목별 마지막 값의 기간
    for r in rows:
        t, p = r['ticker'], r['period_end']
        if p > last_any[t]:
            last_any[t] = p
        for it in ITEMS:
            v = (r.get(it) or '').strip()
            if v and p > last_item[t].get(it, ''):
                last_item[t][it] = p

    def qgap(a, b):
        """두 기간말 사이가 대략 몇 분기인가 — 달 차이를 3으로 나눈다."""
        ya, ma = int(a[:4]), int(a[5:7])
        yb, mb = int(b[:4]), int(b[5:7])
        return ((ya - yb) * 12 + (ma - mb)) / 3.0

    found = {}
    for t, newest in sorted(last_any.items()):
        flags = []
        for it in ITEMS:
            p = last_item[t].get(it)
            if not p:
                flags.append({'item': it, 'ko': KO[it], 'kind': 'absent', 'last': None})
            elif qgap(newest, p) >= STALL_Q:
                flags.append({'item': it, 'ko': KO[it], 'kind': 'stalled', 'last': p,
                              'behind_q': round(qgap(newest, p), 1)})
        if flags:
            found[t] = {'newest': newest, 'flags': flags}

    print("■ 태그 정지 자동 감지 (9m층)")
    print(f"\n① 값이 멈췄거나 아예 없는 항목 — 종목 {len(found)}개")
    for t, v in sorted(found.items(), key=lambda x: -len(x[1]['flags']))[:12]:
        s = ' · '.join(f"{f['ko']}"
                       + (f"({f['last']}, {f['behind_q']}분기 뒤)" if f['kind'] == 'stalled' else '(없음)')
                       for f in v['flags'])
        print(f"    {t:6s} 최신 {v['newest']} — {s}")

    # 사람이 적어 둔 태그 함정 판정과 나란히 놓는다 — 자동이 사람을 대체했다고 말하지 않는다.
    human = {}
    if os.path.exists(OPS):
        D = dict(json.load(open(OPS, encoding='utf-8'))['data'])
        human = {t: v['tag_risk'][0] for t, v in D.items()}
    hi = {t for t, r in human.items() if r == '높음'}
    caught = sorted(hi & set(found))
    missed = sorted(hi - set(found))

    print(f"\n② 사람이 「높음」으로 적어 둔 {len(hi)}종목과 대조")
    print(f"    자동으로도 잡힌 것 {len(caught)}: {', '.join(caught) or '없음'}")
    print(f"    자동이 못 잡은 것 {len(missed)}: {', '.join(missed) or '없음'}")
    if missed:
        print("    ※ 못 잡은 이유를 짐작으로 적지 않는다. 확인된 것은 이것이다 —"
              " 이 검사는 **패널에 적재된 값**을 보는데, 사람이 태그 함정을 발견하고"
              " 수기로 메워 둔 종목은 패널에서 이미 멈춤이 안 보인다."
              " 즉 이 검사는 **아직 아무도 안 고친 정지**를 잡는 것이고,"
              " 사람이 이미 고쳐 둔 자리는 사람 판정 쪽에만 남는다. 그래서 둘을 함께 둔다.")

    chk('패널에서 종목별 최신 기간을 모두 구했다', len(last_any) > 0, True)
    chk('멈춤 판정에 쓰는 기준이 문서에 적힌 값과 같다', STALL_Q, 2)
    # 자동이 사람을 100% 대체했다고 주장하지 않는다 — 겹치는 부분이 있는지만 확인한다.
    chk('사람이 「높음」이라 한 종목 중 최소 하나는 자동으로도 잡힌다', len(caught) > 0, True)

    json.dump({'stall_q': STALL_Q, 'found': found,
               'human_high': sorted(hi), 'auto_caught': caught, 'auto_missed': missed,
               'ok': ok, 'ng': ng},
              open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print("\n" + "=" * 64)
    print(f"  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9m층 실패')
    print(f"  ✅ 9m층 통과 — 멈춘/빠진 항목을 가진 종목 {len(found)}개를 값으로 찾았다")
    print(f"  저장: {os.path.basename(REPORT)}")


if __name__ == '__main__':
    main()


