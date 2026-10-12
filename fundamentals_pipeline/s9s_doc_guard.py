# -*- coding: utf-8 -*-
"""문서가 편집 중에 줄어들지 않았는지 지킨다.

★ 왜 이 층이 생겼나 (2026-09-07)
  실수 대장의 `design-doc-truncated` — 설계 문서에 결론을 끼워 넣다가 문자열 슬라이스로
  2~8절을 통째로 날린 적이 있다. 사용자 컴퓨터의 사본에서 복구했다. 대장에 올린 실수
  19건 중 **이것만 재발방지 검사가 없었다**(9l층이 매 실행 그렇게 보고해 왔다).

★ 무엇을 검사하나 — 「짧은 계열로 긴 계열을 지우지 않는다」의 문서판
  추적 문서마다 마지막으로 본 **절 개수와 바이트 수**를 기준선으로 갖고 있다가,
  이번에 그보다 **줄었으면 실패**한다. 늘어난 것은 정상이고 기준선을 그대로 올린다.
  장기 가격 적재기에 넣은 가드와 같은 생각이다 — 그때는 500행이 1,000행을 덮었고,
  여기서는 잘린 문서가 온전한 문서를 덮는다.

★ 왜 「절 개수」와 「바이트」를 둘 다 보나
  · 바이트만 보면 절을 통째로 날리고 다른 데를 길게 쓴 편집이 통과한다
  · 절 개수만 보면 절 제목은 남기고 본문을 비운 편집이 통과한다
  둘 다 봐야 「길이는 비슷한데 내용이 사라진」 경우가 걸린다.

★ 줄여야 할 때는 어떻게 하나
  기준선 파일(doc_baseline.json)을 **손으로** 낮춘다. 그게 「의도해서 줄였다」는 표시다.
  검사를 끄는 게 아니라 의도를 남기는 것이다.

2026-09-07 신설.
"""
import json
import os
import re
import sys

BASE = '/home/claude'
BASELINE = f'{BASE}/doc_baseline.json'
DOCS = [
    'README.md',
    '온톨로지.md',
    '자동감지_구조설계.md',
    'valuation_models/밸류에이션워크북_자동갱신_설계.md',
    'valuation_models/GAP_2026-09-05_75종목현황.md',
    'valuation_models/AUDIT_2026-09-05_방법론일관성.md',
]
# 줄어드는 것을 어디까지 봐줄지. 오탈자 수정·문장 다듬기로 몇 십 바이트는 줄 수 있다.
# 절은 한 개도 줄면 안 된다 — 절이 사라지는 편집은 다듬기가 아니다.
BYTE_SLACK = 200

ok = ng = 0


def chk(label, got, want):
    global ok, ng
    good = got == want
    print(f"  {'✓' if good else '✗'} {label}: {got}" + ('' if good else f' (기대 {want})'))
    if good:
        ok += 1
    else:
        ng += 1


def measure(path):
    s = open(path, encoding='utf-8').read()
    return {'bytes': len(s.encode('utf-8')),
            'sections': len(re.findall(r'^#{2,3} ', s, re.M)),
            'lines': s.count('\n') + 1}


def main():
    global ok, ng
    print("■ 문서 축소 가드 (9s층)")
    base = json.load(open(BASELINE, encoding='utf-8')) if os.path.exists(BASELINE) else {}
    now, shrunk, missing = {}, [], []
    for d in DOCS:
        p = f'{BASE}/{d}'
        if not os.path.exists(p):
            missing.append(d)
            continue
        now[d] = measure(p)
        b = base.get(d)
        if not b:
            print(f"  · {d}: 기준선 신규 등록 "
                  f"({now[d]['sections']}절 · {now[d]['bytes']:,}바이트)")
            continue
        ds = now[d]['sections'] - b['sections']
        db = now[d]['bytes'] - b['bytes']
        flag = ''
        if ds < 0:
            shrunk.append(f"{d}: 절 {b['sections']}→{now[d]['sections']}")
            flag = '  ✗ 절이 사라졌다'
        elif db < -BYTE_SLACK:
            shrunk.append(f"{d}: {b['bytes']:,}→{now[d]['bytes']:,}바이트 ({db:+,})")
            flag = '  ✗ 크게 줄었다'
        print(f"  · {d}: {now[d]['sections']}절({ds:+d}) · "
              f"{now[d]['bytes']:,}바이트({db:+,}){flag}")

    print()
    # ★ 2026-09-26 — 없는 문서가 하나라도 있으면 이 층이 죽고 파이프라인 전체가 멈췄다.
    #   그런데 「줄었다」와 「유실됐다」는 다른 상태다. 앞엣것은 편집이고 뒤엣것은 사고다.
    #   유실은 doc_lost.json에 이름과 사유를 적어 두고, **목록 밖의 실종만** 실패로 본다.
    #   목록에 적는 것은 면제가 아니라 기록이다 — 되찾으면 지워야 가드가 다시 지킨다.
    _LOST = {}
    try:
        _LOST = {k: v for k, v in json.load(
            open(f'{BASE}/doc_lost.json', encoding='utf-8')).items() if not k.startswith('_')}
    except FileNotFoundError:
        pass
    chk('없어진 문서는 전부 유실 대장에 이름이 있다 (모르게 사라진 문서가 없다)',
        sorted(d for d in missing if d not in _LOST), [])
    for _d in sorted(d for d in missing if d in _LOST):
        print(f"     · 유실 {_d} — {_LOST[_d].get('유실', '')}")
        print(f"       되찾는 법: {_LOST[_d].get('되찾는_법', '')}")
    chk('절이 사라지거나 크게 줄어든 문서가 없다 (줄일 작정이면 기준선을 손으로 낮춘다)',
        shrunk, [])
    # ★ 처음에 여기서 「기준선이 비면 장식이다」를 검사했는데, 첫 실행에는 기준선이 없어
    #   실패하고 → 실패했으니 기준선을 안 쓰고 → 다음에도 없어서 또 실패했다.
    #   **검사가 스스로를 영원히 막는 구조**였다. 순서를 바꿔, 비교를 마친 뒤 기준선을
    #   먼저 쓰고, 그 다음에 「기준선이 실제로 생겼는가」를 검사한다.
    # ★ 2026-09-26 — 조건이 `not missing`이라, 영영 되찾지 못할 문서가 하나라도 있으면
    #   기준선을 **영원히 못 쓴다**. 그러면 다음 검사가 「기준선이 비었다」로 또 깨진다 —
    #   위 주석이 경계한 「검사가 스스로를 영원히 막는 구조」가 다른 모양으로 되살아난 것이다.
    #   유실 대장에 적힌 문서는 없는 것이 확정된 상태이므로, 남아 있는 문서로 기준선을 세운다.
    # ★ 2026-10-12 — 같은 구조가 세 번째 모양으로 남아 있었다: 조건에 `not _unknown_missing`이 있어
    #   **대장에 없는 실종이 하나라도 있으면 남아 있는 문서(README·온톨로지)의 기준선까지 못 썼다.**
    #   새로 세운 작업 공간(CI)에는 doc_baseline.json이 없으니 기준선이 끝내 비고, 이 층은 아무 문서도
    #   지키지 않으면서 같은 원인(미지 실종)을 NG 2건으로 셌다. 미지 실종은 바로 위 검사가 이미 NG로 센다.
    #   기준선 쓰기는 늘어난 값만 올리고(max) 없는 문서의 옛 항목은 그대로 두므로, 실종이 남아 있어도
    #   가드가 헐거워지지 않는다. 그래서 「줄어든 문서가 없을 때」만 조건으로 남긴다.
    if not shrunk:
        merged = dict(base)
        for d, m in now.items():
            b = base.get(d)
            # 늘어난 것만 기준선을 올린다. 줄어든 값을 기준선에 쓰면 다음번에 그만큼
            # 더 줄어도 안 걸린다 — 가드가 스스로 헐거워지는 자리다.
            merged[d] = m if not b else {k: max(m[k], b.get(k, 0)) for k in m}
        json.dump(merged, open(BASELINE, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1, sort_keys=True)
    after = json.load(open(BASELINE, encoding='utf-8')) if os.path.exists(BASELINE) else {}
    chk('이 실행이 끝난 뒤 기준선에 문서가 남아 있다 (기준선이 비면 이 층은 장식이다)',
        len(after), len(now))
    chk('기준선이 이번 값보다 낮아지지 않았다 (가드가 스스로 헐거워지지 않는다)',
        sorted(d for d, m in now.items()
               if after.get(d) and (after[d]['sections'] < m['sections'] - 0
                                    or after[d]['bytes'] < m['bytes'] - BYTE_SLACK)), [])

    print("\n" + "=" * 64)
    print(f"  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9s층 실패 — 문서가 줄었다. 의도한 것이면 doc_baseline.json을 손으로 낮춘다')
    print(f"  ✅ 9s층 통과 — 문서 {len(now)}개가 줄지 않았다 (기준선 갱신)")


if __name__ == '__main__':
    main()


