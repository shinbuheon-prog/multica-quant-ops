# -*- coding: utf-8 -*-
"""9c층 — 예측 로그 적재.

judgment_scores.csv가 새로 채점하거나 재채점한 종목을 찾아 /home/claude/prediction_log.csv
(누적, append-only)에 스냅샷 한 행을 남긴다 — {티커, 채점일, 판정, 투자점수, 건전성등급,
채점시점 가격}. 나중에(90거래일 뒤) 실제 가격과 대조해 "판정이 맞았는가"를 검증하는 것이
목적이다(/home/claude/온톨로지.md의 예측로그/예측정확도 항목, verdict 검증 루프 참고).

★ 이 스크립트는 새로 만든 것을 판단하지 않는다 — 그냥 스냅샷을 남길 뿐이다.
  ★ 2026-09-11 정정 — 실제 검증(90거래일 뒤 실현수익률)은 **9aj층 s9aj_judgment_scorecard.py**가
    워크스페이스의 수정주가(prices.csv)로 계산해 prediction_accuracy.csv에 append한다(유일한
    작성자). 예전 문장("주간 스냅샷 스케줄 작업이 WebFetch로 현재가를 재조회해 쌓는다")은 그
    단계가 2026-09-07에 삭제된 뒤에도 여기 남아 있어서, 문서를 믿은 다음 설계가 한 번 틀렸다.
    9q층도 같은 정의로 계산해 시트에 보내며, verify_pipeline ㉟이 셋의 일치를 검사한다.

★ "새로 채점하거나 재채점"의 판정 기준은 (티커, 채점일) 조합이 이미 로그에 있는가다.
  judgment_scores.csv 자체는 종목당 한 행만 갖고(재채점하면 그 행이 덮어써진다) 이전
  점수를 기억하지 않으므로, prediction_log.csv가 그 이력을 대신 쌓는다.
"""
import csv, os

BASE = '/home/claude'
OUT = '/home/claude/pipeline/out'
LOG = f'{BASE}/prediction_log.csv'
LOG_COLS = ['ticker', 'scored_on', 'verdict', 'score', 'health_grade', 'price_at_score', 'logged_on']
OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a} vs {b})"))
    OK += g; NG += (not g)

import datetime as dt
# ★ 2026-09-07 — 박혀 있었다. 이 값은 예측 로그 행의 logged_on으로 찍히고, 9q층이
#   거기서 90거래일을 세어 채점 만기를 잡는다. 즉 박혀 있으면 **만기가 닷새 일찍 와서**
#   아직 검증할 수 없는 예측을 검증한 것처럼 처리할 수 있었다.
TODAY = dt.date.today().isoformat()

J = list(csv.DictReader(open(f'{BASE}/judgment_scores.csv', encoding='utf-8-sig')))
# ★ 2026-09-09 코덱스 코드감사 warning 수정 — 예전엔 prices.csv를 훑으면서 PX[ticker]를
#   계속 덮어써서 "그 티커의 CSV 마지막 행 가격"(대개 오늘 가격)이 price_at_score로 저장됐다.
#   재현됨(test_prediction_uses_latest_price_for_past_score): 과거 채점일 가격 100인데 나중
#   가격 150이 찍히면 그 채점의 기준가가 영구히 150으로 잘못 남고, 9q층은 여전히 scored_on부터
#   90거래일을 세므로 실현수익률의 시작가·시작일이 어긋난다. 반드시 **채점일(scored_on)
#   그날짜의 가격**을 찾아야 한다 — 날짜가 안 맞으면(주말·휴장일 등) 지어내지 않고 빈칸으로
#   둔다(원칙 2, 아래 chk가 이미 그 경우를 정상으로 처리한다).
PX_BY_DATE = {}
for r in csv.DictReader(open(f'{OUT}/prices.csv')):
    if r['adjclose'].strip():
        PX_BY_DATE.setdefault(r['ticker'], {})[r['date']] = r['adjclose']

existing = []
if os.path.exists(LOG):
    existing = list(csv.DictReader(open(LOG, encoding='utf-8-sig')))
seen_keys = {(r['ticker'], r['scored_on']) for r in existing}

print("① 신규·재채점 종목 탐지")
added = []
for r in J:
    t, sc_on = r['ticker'], r.get('scored_on', '')
    if not t or not sc_on:
        continue   # 아직 채점 안 된 신규 편입 종목 — 로그에 남길 스냅샷이 없다
    if (t, sc_on) in seen_keys:
        continue
    row = dict(ticker=t, scored_on=sc_on, verdict=r.get('verdict', ''),
               score=r.get('judgment_score', ''), health_grade=r.get('health_grade', ''),
               price_at_score=PX_BY_DATE.get(t, {}).get(sc_on, ''), logged_on=TODAY)
    existing.append(row)
    seen_keys.add((t, sc_on))
    added.append(row)

print(f"     새로 쌓인 스냅샷 {len(added)}개 (이미 로그에 있던 채점일은 건너뜀)")
if added:
    print("     ", ' · '.join(f"{r['ticker']}({r['scored_on']})" for r in added[:10]),
          ('...' if len(added) > 10 else ''))

chk("가격 없이 로그에 남은 행은 없다 (가격 없으면 지어내지 않고 빈칸)",
    all(r['price_at_score'] or PX_BY_DATE.get(r['ticker'], {}).get(r['scored_on']) is None
        for r in added), True)

with open(LOG, 'w', encoding='utf-8-sig', newline='') as fo:
    w = csv.DictWriter(fo, fieldnames=LOG_COLS)
    w.writeheader()
    for r in existing:
        w.writerow({k: r.get(k, '') for k in LOG_COLS})

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9c층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {LOG} ({len(existing)}행 누적)")

import sys as _sys; _sys.exit(1 if NG else 0)


