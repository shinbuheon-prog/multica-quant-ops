# -*- coding: utf-8 -*-
"""이번 회차 파이프라인 로그에서 검사 건수를 세어 화면에 박는다.

손으로 「검증 99건」이라고 적어 두면 층을 하나 늘린 다음 날 그 문장은 거짓이 된다.
실제로 그랬다 — 화면에 99건이라 적혀 있는데 실제로는 286건이 돌고 있었다.
그래서 **로그를 파싱해서** 채운다. 계산하지 않고 세기만 한다(4층 규칙).
"""
import re, sys

LOG, DASH = '/home/claude/pipeline/out/run.log', '/home/claude/portfolio-dashboard.html'
txt = open(LOG, encoding='utf-8').read()

# 각 스크립트가 마지막에 찍는 "OK n · NG m" 줄을 전부 모은다
tal = [(int(a), int(b)) for a, b in re.findall(r'OK (\d+) · NG (\d+)', txt)]
# final_check.py 는 "16/16 통과" 형식이라 따로 센다
fin = re.findall(r'(\d+)/(\d+) 통과', txt)
ok = sum(a for a, _ in tal) + sum(int(a) for a, _ in fin)
ng = sum(b for _, b in tal) + sum(int(b) - int(a) for a, b in fin)
stages = len(tal) + len(fin)

assert stages >= 10, f'로그에서 단계를 {stages}개밖에 못 찾았다 — 로그가 잘렸는지 확인'
tone = 'var(--good)' if ng == 0 else 'var(--critical)'
html = (f'<b style="color:{tone}">검사 {ok}건이 {stages}단계에 걸쳐 전부 통과</b>'
        f'(NG {ng} · 적대적 감사 2회로 23건 + 6건 정정)') if ng == 0 else \
       (f'<b style="color:{tone}">검사 {ok}건 중 {ng}건 실패</b>')

H = open(DASH, encoding='utf-8').read()
marker = '<span id="chkTally">검사 집계 대기</span>'
if marker not in H:
    print('  ⚠ 표식을 못 찾았다 — build_ops_dash.py의 chkTally 자리를 확인'); sys.exit(1)
open(DASH, 'w', encoding='utf-8').write(H.replace(marker, html))
# ★ 2026-09-07 — 이 줄의 문구를 바꿨다. 전에는 「OK 검사 집계 주입 — n단계 · OK 1895 ·
#   NG 0」이었는데, 그 줄 자체가 위 정규식 `OK (\d+) · NG (\d+)`에 **다시 걸린다.**
#   이 스크립트는 자기 줄을 쓰기 **전에** 세므로 스스로는 안 틀렸지만, 로그를 나중에
#   다시 읽는 쪽(9u층)은 합계가 정확히 두 배가 됐다(1895 → 3790). 집계 결과를 집계
#   대상과 같은 모양으로 찍어 둔 것이 함정이었다. 모양을 다르게 해서 함정을 없앤다.
print(f'  집계 완료 — {stages}단계 · 합계 {ok}건 통과 / 실패 {ng}건')

# ★ 2026-09-07 — 이 회차의 집계를 파일로도 남긴다. 9u층이 run.log를 **다시** 세면
#   자기가 언제 읽느냐에 따라 값이 달라진다: 파이프라인 안에서는 9u 자신의 집계선이
#   아직 안 찍혀서 68단계, 나중에 단독으로 돌리면 그 줄까지 세어 69단계다. 그 1단계
#   차이가 기준선에 들어가면 **다음 정식 회차가 「줄었다」로 깨진다.** 실제로 두 번
#   그랬고, 두 번 다 사람이 run_baseline.json을 손으로 되돌렸다.
#   이제 「이번 회차의 값」은 여기서 한 번만 정해지고, 9u는 그것을 읽는다.
import json as _json
_json.dump(dict(stages=stages, ok=ok, ng=ng),
           open('/home/claude/pipeline/out/check_tally.json', 'w', encoding='utf-8'),
           ensure_ascii=False, indent=1)
