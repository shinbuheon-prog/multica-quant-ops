# -*- coding: utf-8 -*-
"""화면에 「언제 · 무엇을 · 무엇으로 고쳤는가」를 찍는다 — 카드 한 장을 갈아 끼워도 날짜가 따라간다.

★ 왜 이 모양인가 (2026-09-23)
  대시보드의 날짜는 dash_badges가 전체 갱신 때 한 번 쓴다(measured_on·baked_on·built).
  그런데 카드 단위 주입(deepcard_refresh · pane_refresh · research_refresh)은 화면을 바꾸면서도
  이 날짜를 건드리지 않는다. 2026-09-23에 외부 리서치 카드를 넣었는데 화면은 09-21이라고 말하고 있었다.
  그래서 **쓰는 쪽이 반드시 찍는다**는 규칙을 스크립트로 만든다.

  · built_on     화면의 어느 구간이든 마지막으로 다시 쓴 날 (전체 재빌드든 카드 한 장이든)
  · injections[] 무엇을 · 언제 · 어느 스크립트로 넣었는지 (최근 20건만 남긴다)

  measured_on(탭 변화를 잰 날)·baked_on(비교한 옛 화면)·built(전체 빌드일)는 건드리지 않는다 —
  그 셋은 dash_badges의 것이고, 의미가 다르다.

사용:
  python3 dash_stamp.py <화면.html> --by research_refresh --what "외부 리서치 카드" [--on YYYY-MM-DD] [--out 다른파일]
  (다른 스크립트에서) from dash_stamp import stamp_file
"""
import argparse
import datetime as dt
import json
import re
import sys

PAT = re.compile(r'(var DASH_STATUS = )(\{.*?\})(;)', re.S)



OLD_LINE = ("    var d = el('span'); d.appendChild(el('b', null, S.built)); "
            "d.appendChild(document.createTextNode(' 갱신'));\n    r.appendChild(d);")
NEW_LINE = ("    var d = el('span'); d.appendChild(el('b', null, S.built_on || S.built)); "
            "d.appendChild(document.createTextNode(' 갱신'));\n    r.appendChild(d);\n"
            "    if (S.built_on && S.built && S.built_on !== S.built && S.injections && S.injections.length){\n"
            "      var lastInj = S.injections[S.injections.length-1];\n"
            "      var pi = el('span'); pi.appendChild(document.createTextNode('부분 갱신 '));\n"
            "      pi.appendChild(el('b', null, lastInj.at.slice(5).replace('-','/') + ' ' + lastInj.what));\n"
            "      pi.title = S.injections.map(function(x){ return x.at + ' ' + x.what + ' (' + x.by + ')'; }).join('\\n');\n"
            "      r.appendChild(pi);\n    }")


def patch_strip(html):
    """상단 줄이 built_on을 읽고, 부분 갱신을 한 칸 더 보여 주게 한다 (한 번만 · 이미 돼 있으면 그대로)."""
    if 'S.built_on || S.built' in html:
        return html, False
    if OLD_LINE not in html:
        print('  NG 상단 줄 렌더러를 못 찾았다 — 날짜 값은 찍혔지만 화면 문구는 옛 방식 그대로다')
        return html, False
    return html.replace(OLD_LINE, NEW_LINE, 1), True


def stamp(html, by, what, on=None):
    on = on or dt.date.today().isoformat()
    m = PAT.search(html)
    if not m:
        raise SystemExit('✖ DASH_STATUS를 못 찾았다 — 이 화면에는 상태 줄이 아직 설치되지 않았다(dash_badges --install)')
    st = json.loads(m.group(2))
    st['built_on'] = on
    inj = [x for x in st.get('injections', []) if not (x.get('by') == by and x.get('at') == on)]
    inj.append({'at': on, 'by': by, 'what': what})
    st['injections'] = inj[-20:]
    new = m.group(1) + json.dumps(st, ensure_ascii=False) + m.group(3)
    return html[:m.start()] + new + html[m.end():], st


def stamp_file(path, by, what, on=None, out=None):
    html = open(path, encoding='utf-8').read()
    html2, st = stamp(html, by, what, on)
    html2, patched = patch_strip(html2)
    open(out or path, 'w', encoding='utf-8').write(html2)
    # 검사: 다시 읽어 파싱되는가 · 스크립트 태그 수가 그대로인가
    back = json.loads(PAT.search(open(out or path, encoding='utf-8').read()).group(2))
    ok1 = back['built_on'] == st['built_on']
    ok2 = html.count('<script') == html2.count('<script')
    print(('  OK ' if ok1 else '  NG ') + f"built_on {st['built_on']} · 주입 {len(st['injections'])}건 (마지막: {by} · {what})")
    print(('  OK ' if ok2 else '  NG ') + '스크립트 태그 수가 그대로다')
    print('  OK 상단 줄이 built_on을 읽는다' + (' (이번에 고침)' if patched else ' (이미 돼 있었다)'))
    return 0 if (ok1 and ok2) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('html')
    ap.add_argument('--by', required=True, help='무엇이 고쳤나 (스크립트 이름)')
    ap.add_argument('--what', required=True, help='무엇을 고쳤나 (한 줄)')
    ap.add_argument('--on', default=None)
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    return stamp_file(a.html, a.by, a.what, a.on, a.out)


if __name__ == '__main__':
    sys.exit(main())
