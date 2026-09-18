# -*- coding: utf-8 -*-
"""9d층 — 공시 자동 감지 신호.

'관심종목 공시 자동 감지 (주 1회)' 스케줄 작업이 SEC 신규 공시를 발견하고
"정밀 분석 필요: 예"로 판단한 종목만, 그 작업 스스로 /home/claude/filing_alerts.csv에
한 줄씩 append한다(이 스크립트는 그 파일을 쓰지 않는다 — feedback_export.csv를 GAS가
쓰고 s9b가 읽기만 하는 것과 같은 분업). 이 층은 그 로그를 읽어 **아직 재채점 전인** 알림만
골라 sheet_export.csv의 읽기전용 「공시신호」 열로 내보낸다.

★ 새 원점수가 아니다 — 투자점수·판정·건전성등급을 이 층이 바꾸지 않는다. 피드백 루프
  (온톨로지.md "피드백은 왜 점수를 자동으로 바꾸지 않는가")와 반대 방향의 자동화를 한다:
  피드백은 "자동으로 반영 안 함", 이건 "재채점되면 자동으로 사라짐"이다. 사람이 신호를
  보고 재채점하면(judgment_scores.csv의 scored_on이 그 공시일 이후로 갱신되면) 그 순간
  이 층이 스스로 알림을 뺀다 — 사람이 시트에서 체크하거나 지울 대상이 없다.

★ filing_alerts.csv가 없으면 "아직 감지된 공시가 없다"는 **정상 상태**다 — 실패로 취급하지
  않고 조용히 건너뛴다(run_pipeline.sh가 set -euo pipefail이라 여기서 잘못 실패하면
  파이프라인 전체가 멈춘다). feedback_export.csv 부재 처리(s9b_feedback.py)와 동일 원칙.
"""
import csv, json, os
import datetime as dt

BASE = '/home/claude'
OUT = '/home/claude/pipeline/out'
SRC = f'{BASE}/filing_alerts.csv'
SCORES = f'{BASE}/judgment_scores.csv'
SRC_COLS = ['ticker', 'filed_date', 'form', 'accession', 'detected_on', 'reason']
OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a} vs {b})"))
    OK += g; NG += (not g)

# ★ 2026-09-07 — 여기에 TODAY = dt.date(2026, 9, 2)가 박혀 있었는데, 이 파일 어디서도
#   쓰이지 않는 죽은 값이었다. 안 쓰는 값이라 해가 없는 게 아니라, 같은 종류의 실수를
#   찾을 때 잡음이 된다(실제로 오늘 열세 곳을 훑으며 여기서 한 번 멈췄다). 지웠다.

print("① 공시 감지 로그 수신 확인")
if not os.path.exists(SRC):
    print("     filing_alerts.csv 없음 — 아직 '공시 자동 감지' 작업이 정밀분석 필요로 판단한")
    print("     공시가 없었다는 뜻이다. 정상 상태다 (실패 아님) — 건너뛴다.")
    json.dump({}, open(f'{OUT}/filing_alert_latest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print("\n" + "=" * 64)
    print(f"  OK {OK} · NG {NG}")
    print("  ✅ 9d층 통과 (수신된 공시 알림 없음)")
    raise SystemExit(0)

rows = list(csv.DictReader(open(SRC, encoding='utf-8-sig')))
head_ok = (not rows) or set(SRC_COLS) <= set(rows[0].keys())
chk("filing_alerts.csv에 필요한 열이 전부 있다", head_ok, True)

# (ticker, accession) 중복 제거 — 같은 공시가 감지 작업 실행마다 다시 append되는 사고를 대비.
seen = set()
uniq = []
for r in rows:
    key = (r.get('ticker', '').strip(), r.get('accession', '').strip())
    if key in seen:
        continue
    seen.add(key)
    uniq.append(r)
print(f"     원본 {len(rows)}행 · 중복 제거 후 {len(uniq)}행")

# 티커별 가장 최근 알림만 남긴다 (filed_date 기준, 동률이면 detected_on).
latest = {}
for r in uniq:
    t = (r.get('ticker') or '').strip()
    if not t:
        continue
    if t not in latest or (r['filed_date'], r.get('detected_on', '')) >= \
            (latest[t]['filed_date'], latest[t].get('detected_on', '')):
        latest[t] = r
print(f"     감지 이력이 있는 종목 {len(latest)}개")

print("\n② 재채점 여부로 자동 해제 — 공시일 이후 이미 재채점된 알림은 뺀다")
scored_on = {}
if os.path.exists(SCORES):
    for r in csv.DictReader(open(SCORES, encoding='utf-8-sig')):
        t = (r.get('ticker') or '').strip()
        so = (r.get('scored_on') or '').strip()
        if t and so:
            scored_on[t] = so

active = {}
cleared = []
for t, r in latest.items():
    so = scored_on.get(t)
    # judgment_scores.csv에 그 티커 자체가 없으면(채점 대상 밖 등) 해제 근거가 없으니
    # 신호를 숨기지 않는다 — "모르면 지운다"가 아니라 "모르면 보여준다".
    if so and so >= r['filed_date']:
        cleared.append(t)
        continue
    active[t] = dict(filed_date=r['filed_date'], form=r.get('form', ''),
                      reason=r.get('reason', ''), detected_on=r.get('detected_on', ''))

print(f"     재채점으로 자동 해제된 종목 {len(cleared)}개: {', '.join(sorted(cleared)) or '(없음)'}")
print(f"     아직 살아있는 신호 {len(active)}개: {', '.join(sorted(active)) or '(없음)'}")

chk("활성 신호 + 해제된 신호 = 감지 이력이 있는 전체 종목 (어느 쪽으로도 안 새지 않았다)",
    len(active) + len(cleared), len(latest))

json.dump(active, open(f'{OUT}/filing_alert_latest.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9d층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {OUT}/filing_alert_latest.json ({len(active)}종목 활성 신호)")

import sys as _sys; _sys.exit(1 if NG else 0)


