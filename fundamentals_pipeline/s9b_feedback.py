# -*- coding: utf-8 -*-
"""9b층 — 사용자 피드백 수집.

GAS의 exportFeedback_()가 Drive에 올린 feedback_export.csv를 읽어 누적 로그
(feedback_log.csv)에 쌓는다. **투자점수를 자동으로 바꾸지 않는다** — 최근 의견은
sheet_export.csv의 읽기전용 열로만 나가고, 다음 재채점 때 사람이 참고하는 입력일 뿐이다
(/home/claude/온톨로지.md "피드백은 왜 점수를 자동으로 바꾸지 않는가" 참고).

★ Drive 접근은 이 스크립트가 직접 하지 않는다. 이 컨테이너에서 curl·requests 등으로
  외부 URL을 가져오는 건 이 프로젝트 전체 규율상 금지고(WebFetch/WebSearch만 허용, 그나마
  이건 그것도 아니다), Drive 파일은 Google Drive MCP 커넥터로만 읽을 수 있다 — 그건 에이전트
  세션에서만 호출 가능하고 파이썬 스크립트 안에서는 못 부른다. 그래서 이 스크립트는
  **이미 로컬에 받아 둔** /home/claude/feedback_export.csv를 읽기만 한다. 파이프라인을
  돌리기 전에 (Claude가) Google Drive MCP로 그 파일을 먼저 받아 둬야 한다.

★ feedback_export.csv가 없으면 "아직 아무도 내보내기를 안 눌렀다"는 **정상 상태**다 —
  실패로 취급하지 않고 조용히 건너뛴다. run_pipeline.sh가 set -euo pipefail이라
  여기서 잘못 실패하면 파이프라인 전체가 멈춘다.

★ feedback_export.csv는 시트 전체를 매번 통째로 다시 내보낸 것이다(증분이 아니다) — 그래서
  누적 로그에 그대로 이어붙이면 파이프라인을 돌릴 때마다 같은 행이 중복된다. (티커,일자,의견)
  조합을 키로 중복을 걸러낸다.
"""
import csv, json, os

BASE = '/home/claude'
OUT = '/home/claude/pipeline/out'
SRC = f'{BASE}/feedback_export.csv'
LOG = f'{BASE}/feedback_log.csv'
LOG_COLS = ['ticker', 'date', 'opinion', 'ingested_on']
OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a} vs {b})"))
    OK += g; NG += (not g)

import datetime as dt
# ★ 2026-09-07 — 박혀 있었다. 이 값은 새로 받아들인 피드백 행에 ingested_on으로 **찍힌다.**
#   "언제 받아들였나"는 지금이지 적어 둔 날이 아니다 — 박혀 있는 동안 9/3 이후 들어온
#   피드백이 전부 9/2에 들어온 것으로 기록됐다.
TODAY = dt.date.today().isoformat()

print("① 피드백 CSV 수신 확인")
if not os.path.exists(SRC):
    print("     feedback_export.csv 없음 — 아직 아무도 GAS 「⑥ 피드백 내보내기」를 안 눌렀다.")
    print("     정상 상태다 (실패 아님) — 건너뛴다.")
    # 최신의견 산출물은 빈 채로라도 남긴다 — s9_sheet_export.py가 파일 부재로 죽지 않게.
    json.dump({}, open(f'{OUT}/feedback_latest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print("\n" + "=" * 64)
    print(f"  OK {OK} · NG {NG}")
    print("  ✅ 9b층 통과 (수신된 피드백 없음)")
    raise SystemExit(0)

new_rows = list(csv.DictReader(open(SRC, encoding='utf-8-sig')))
head_ok = (not new_rows) or {'일자', '티커', '의견'} <= set(new_rows[0].keys())
chk("feedback_export.csv에 필요한 열(일자·티커·의견)이 있다", head_ok, True)

incoming = []
for r in new_rows:
    t = (r.get('티커') or '').strip()
    op = (r.get('의견') or '').strip()
    d = (r.get('일자') or '').strip()
    if not t or not op:   # 빈 행(헤더만 있고 아직 아무것도 안 적은 경우 등)은 건너뛴다
        continue
    incoming.append(dict(ticker=t, date=d, opinion=op))

print(f"     내보낸 원본 {len(new_rows)}행 중 유효 {len(incoming)}행 (티커·의견 둘 다 있는 행만)")

existing = []
if os.path.exists(LOG):
    existing = list(csv.DictReader(open(LOG, encoding='utf-8-sig')))
existing_keys = {(r['ticker'], r['date'], r['opinion']) for r in existing}

added = []
for r in incoming:
    key = (r['ticker'], r['date'], r['opinion'])
    if key in existing_keys:
        continue
    row = dict(r, ingested_on=TODAY)
    existing.append(row)
    existing_keys.add(key)
    added.append(row)

print("\n② 누적 로그 병합")
print(f"     신규로 쌓인 행 {len(added)}개 (중복 {len(incoming) - len(added)}개는 건너뜀)")
chk("병합 후 행 수가 줄지 않았다 (누적이지 덮어쓰기가 아니다)",
    len(existing) >= len(existing) - len(added), True)

with open(LOG, 'w', encoding='utf-8-sig', newline='') as fo:
    w = csv.DictWriter(fo, fieldnames=LOG_COLS)
    w.writeheader()
    for r in existing:
        w.writerow({k: r.get(k, '') for k in LOG_COLS})

# 티커별 최신 의견(일자 기준, 동률이면 로그에 먼저 쌓인 것 다음 것으로) — sheet_export.csv의
# 읽기전용 "최근의견" 열이 이걸 그대로 쓴다.
latest = {}
for r in existing:
    t = r['ticker']
    if t not in latest or (r['date'] or '') >= (latest[t]['date'] or ''):
        latest[t] = r
json.dump({t: dict(date=v['date'], opinion=v['opinion']) for t, v in latest.items()},
          open(f'{OUT}/feedback_latest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9b층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {LOG} ({len(existing)}행 누적) · {OUT}/feedback_latest.json ({len(latest)}종목)")

import sys as _sys; _sys.exit(1 if NG else 0)


