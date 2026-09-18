# -*- coding: utf-8 -*-
"""표제의 날짜·종목수를 사실로 맞춘다.

★ 왜 이 층이 생겼나 (2026-09-07)
  화면 맨 위가 「최종 갱신 2026-09-05 · 75종목」이라고 적혀 있는데 파이프라인은 09-07에
  돌았다. **이틀 뒤처진 날짜를 사용자에게 보여주고 있었다.**

  이 배너는 build_ops_dash.py 안에서 문자열 치환을 여러 번 겹쳐 만든다. 그 코드의 주석이
  이미 같은 사고를 여러 번 적어 두고 있다 —
    「최종 갱신 배너도 08-29에 멈춰 있었다」
    「35종목으로 다시 정정하지 않아 화면에 30종목이 그대로 남아 있었다」
  종목이 늘 때마다 사람이 치환문을 하나 더 얹는 구조라서, 얹는 것을 잊으면 조용히 틀린다.
  이 프로젝트가 군집 목록·검사 임계값에서 이미 겪은 **「목록을 박지 않는다」와 같은 자리**다.

★ 그래서 무엇을 하나
  조립이 다 끝난 화면에서 표제의 날짜와 종목수를 **산출물에서 계산한 값으로 덮어쓴다.**
  치환문을 지우지는 않는다 — 그건 그때의 변경 이력을 담은 문장이라 사람이 읽을 값어치가
  있다. 다만 **날짜와 숫자만은 사실로 맞춘다.**

★ 날짜를 둘로 나눈다
  「최종 갱신」 하나로는 무엇이 갱신됐다는 건지 알 수 없다. 화면을 만든 날과 데이터가
  담고 있는 마지막 날은 다르고, 사용자가 알아야 하는 건 대개 **뒤쪽**이다.
    · 생성 — 이 화면을 만든 날 (파이프라인 실행일)
    · 시세 기준 — 가격 계열의 마지막 거래일
  둘이 며칠 벌어지는 것은 정상이다(주말·장 마감 전 실행). 벌어졌다는 사실을 숨기지 않는다.

2026-09-07 신설.
"""
import csv
import datetime as dt
import os
import re
import sys

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
DASH = f'{BASE}/portfolio-dashboard.html'
MARK = '<!-- 표제 사실 맞추기(s9r) -->'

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
    global ok, ng
    print("■ 표제 사실 맞추기 (9r층)")
    html = open(DASH, encoding='utf-8').read()
    if MARK in html:
        print("  이미 적용됨 — 건너뛴다")
        return

    n_sec = sum(1 for _ in csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig')))
    n_px = sum(1 for _ in csv.DictReader(open(f'{BASE}/watchlist_priceonly.csv',
                                              encoding='utf-8-sig')))
    total = n_sec + n_px
    px_date = max(r['date'] for r in csv.DictReader(open(f'{OUT}/prices.csv', encoding='utf-8')))
    built = dt.date.fromtimestamp(os.path.getmtime(f'{OUT}/prices.csv')).isoformat()
    print(f"\n① 사실: SEC 채점 {n_sec} + 가격전용 {n_px} = {total}종목 · "
          f"시세 기준 {px_date} · 생성 {built}")

    # ── 표제 종목수
    before_t = re.findall(r'<title>통합 포트폴리오 대시보드 — (\d+)종목</title>', html)
    before_h = re.findall(r'<h1>통합 포트폴리오 대시보드 — (\d+)종목</h1>', html)
    html = re.sub(r'(<title>통합 포트폴리오 대시보드 — )\d+(종목</title>)',
                  rf'\g<1>{total}\g<2>', html)
    html = re.sub(r'(<h1>통합 포트폴리오 대시보드 — )\d+(종목</h1>)',
                  rf'\g<1>{total}\g<2>', html)
    print(f"② 표제 종목수 {before_t + before_h} → {total}")
    chk('표제에 종목수가 실제로 있다 (문구가 바뀌면 이 층이 조용히 아무 일도 안 하게 된다)',
        len(before_t) + len(before_h) >= 2, True)

    # ── 최종 갱신 날짜
    olds = re.findall(r'최종 갱신 (\d{4}-\d{2}-\d{2})', html)
    new_txt = (f'생성 {built} · 시세 기준 {px_date}'
               + (' · 시세가 생성일보다 이릅니다 (장 마감 전 실행이거나 휴장일)'
                  if px_date < built else ''))
    html = re.sub(r'최종 갱신 \d{4}-\d{2}-\d{2}', new_txt, html)
    print(f"③ 「최종 갱신 {' · '.join(sorted(set(olds)))}」 → 「{new_txt}」")
    chk('바꿔야 할 날짜가 실제로 있었다', len(olds) > 0, True)
    chk('바꾼 뒤에는 손으로 박은 「최종 갱신 날짜」가 한 개도 안 남는다',
        re.findall(r'최종 갱신 \d{4}-\d{2}-\d{2}', html), [])
    # ★ 「생성일과 시세일이 같다」를 검사하면 주말·장중 실행마다 깨진다. 그건 사실이 아니라
    #   그때의 상황이다. 검사해야 하는 것은 **둘이 벌어졌으면 그 사실이 화면에 적혀 있는가**다.
    chk('시세일이 생성일보다 이르면 그 사실이 화면에 적혀 있다',
        (px_date >= built) or ('시세가 생성일보다 이릅니다' in html), True)

    # ★ (2026-09-08) 인덱스 탭도 표제와 같은 병을 앓았다 — 예약 작업 표(09-04·09-05)와 Apps Script 버전(v5.2)이
    #   HTML에 박혀 있었다. 지금은 external_runs.json과 gas/Code.gs 헤더에서 굽는다. 여기서 실물과 대조한다.
    import json as _json
    _exr = _json.load(open(os.path.join(BASE, 'external_runs.json'), encoding='utf-8'))
    _n_sched = html.count('<table class="sched">') and len(re.findall(r'<table class="sched">.*?</table>', html, re.S)[0].split('<tr>')) - 2
    chk('인덱스 탭 예약 작업 행 수 = external_runs.json 항목 수 (표를 박아 두지 않는다)', _n_sched, len(_exr.get('항목', [])))
    _gv = re.search(r'Google Apps Script\s+(v[\d.]+)', open(os.path.join(BASE, 'gas', 'Code.gs'), encoding='utf-8').read(400))
    chk('인덱스 탭의 Apps Script 버전 = Code.gs 헤더의 버전 (v5.2가 v5.6 위에 앉지 않는다)',
        sorted(set(re.findall(r'Apps Script(?: 코드)?\s*\((v[\d.]+)\)', html))), [_gv.group(1)] if _gv else [])

    html = html.replace('</body>', f'{MARK}\n</body>')
    open(DASH, 'w', encoding='utf-8').write(html)
    print("\n" + "=" * 64)
    print(f"  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9r층 실패')
    print(f"  ✅ 9r층 통과 — 표제를 {total}종목 · 생성 {built} · 시세 {px_date}로 맞췄다")


if __name__ == '__main__':
    main()


