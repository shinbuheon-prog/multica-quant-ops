# -*- coding: utf-8 -*-
"""9i층 — 밸류에이션 재빌드 대기열 (2026-09-06 신설).

★ 설계에서 이 층이 원래 어떻게 돼 있었나
  자동 갱신 설계의 T2는 "공시 감지 예약작업이 `rebuild_queue.csv`에 append하고 → 파이프라인이
  읽는다"였다. 그런데 예약 실행의 파일 산출물이 이 워크스페이스에 도착하지 않는다는 것이
  확인돼(설계 1-B절) 그 경로가 막혔다.

★ 그래서 접근을 바꿨다 — 받아오지 말고 **계산한다**
  "이 워크북이 새 공시보다 낡았는가"는 사실 외부에서 받아올 필요가 없다. 두 날짜를 비교하면
  된다: 워크북이 어느 시점 기준인가(`valuation_freshness.json`)와 그 종목의 최근 공시일이
  언제인가(`sheet_export.csv`의 「최근공시일」 — 이미 파이프라인이 SEC 접수 기록에서 뽑아 둔 값).
  전송 경로도, 예약작업도, 웹조회도 필요 없다. **의존이 하나 줄었다.**

★ 대기열은 두 조각으로 나뉜다 — 이 구분이 이 층의 핵심이다
  · **후보(candidates)** — 매 실행 다시 계산한다. 사실이 바뀌면 자동으로 바뀐다.
  · **처리 이력(state)** — 사람이 "이건 처리했다/보류한다"고 정한 것. `rebuild_queue_state.csv`에
    남고 **이 스크립트는 그 파일을 절대 안 지운다**(사용자 소유 행 원칙). 후보 계산 결과에서
    그 이력을 빼서 「지금 볼 것」을 만든다.
  이렇게 나누면 "자동으로 다시 계산되는 것"과 "사람이 내린 결정"이 섞이지 않는다.

편입 사유 (reason)
  filing  워크북 기준일 이후에 새 정기공시가 접수됐다 → 재무입력이 낡았을 수 있다
  price   기준가 대비 시세가 ±20% 이상 움직였다 → 목표주가 해석이 달라질 수 있다
  stale   워크북 경과 90일 이상 → 신선도 임계 초과
  event   사람이 단 이벤트 태그 중 재빌드가 필요한 것(예: BE의 10-Q 지연 해소)
  ※ 어느 사유든 **재빌드하라는 지시가 아니라 "보라"는 표시**다. 실제 재빌드는 사람이
    제안표를 확인하고 승인할 때만 일어난다 — "표시만 한다, 새 판단은 안 만든다".
"""
import csv
import datetime
import json
import os
import sys

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
FRESH = f'{BASE}/valuation_models/valuation_freshness.json'
# ── 시트가 아니라 **시트의 원천**을 읽는다 (2026-09-07 저녁 변경) ──────────────────
#   ★ 전에는 sheet_export.csv에서 「최근공시일」·「기준가괴리」 두 칸을 읽었다. 그래서 이 층이
#     9층(시트) **뒤**에 서야 했다. 그 상태로 대기열을 시트 열로 내보내려 하면 순환이 된다 —
#     9층이 이 층을 읽고 이 층이 9층을 읽는다. 9y층의 순서 검사가 바로 깨진다.
#   ★ 두 칸의 원천은 시트가 아니다. 「최근공시일」은 signals.json의 status.last_known을,
#     「기준가괴리」는 valuation_signal_latest.json의 price_drift를 9층이 **그대로 옮겨 적은**
#     값이다. 원천을 직접 읽으면 값은 한 글자도 안 바뀌고 순환만 사라진다.
#   ★ 덤으로 이 스크립트 자신의 주석과 앞뒤가 맞게 됐다 — 아래 price 판정에 「문자열 파싱은
#     표시 형식이 바뀌면 조용히 깨진다」고 적어 놓고 정작 시트에 렌더된 문자열을 파싱하고
#     있었다. 이제는 렌더 한 단계를 덜 거친다.
SIG = f'{BASE}/pipeline/out/signals.json'
VSIG = f'{BASE}/pipeline/out/valuation_signal_latest.json'
STATE = f'{BASE}/rebuild_queue_state.csv'      # 사람이 소유. 이 스크립트는 읽기만 한다.
QUEUE = f'{BASE}/rebuild_queue.csv'            # 매 실행 다시 만든다(계산 결과).

DRIFT_REVIEW = 0.20
STALE_DAYS = 90
# 이벤트 태그 중 "워크북을 다시 만들어야 풀리는" 것만 대기열에 넣는다.
# 그리드 아티팩트(NEE·PFE·JNJ)나 통화 불일치(MUFG)는 재빌드로 안 풀리므로 제외한다 —
# 표시로 남기는 것이 맞고, 대기열에 넣으면 영원히 안 빠지는 항목이 된다.
EVENT_NEEDS_REBUILD = ('10-Q지연',)

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a} vs {b})"))
    OK += g
    NG += (not g)


def num(s):
    try:
        return float(str(s).replace(',', '').replace('$', '').replace('%', '').strip())
    except (TypeError, ValueError):
        return None


print("① 입력")
if not os.path.exists(FRESH):
    print("     valuation_freshness.json 없음 — 아직 추출 전이다. 정상 상태로 건너뛴다.")
    json.dump({}, open(f'{OUT}/rebuild_queue_latest.json', 'w', encoding='utf-8'))
    sys.exit(0)

fresh = json.load(open(FRESH, encoding='utf-8'))['tickers']
_sg = json.load(open(SIG, encoding='utf-8'))['signals'] if os.path.exists(SIG) else {}
_vs = json.load(open(VSIG, encoding='utf-8')) if os.path.exists(VSIG) else {}
print(f"     워크북 {len(fresh)}종목 · 시그널 {len(_sg)}종목 · 밸류신호 {len(_vs)}종목")

# 사람이 처리한 이력 — 없으면 정상(아직 아무것도 처리 안 한 상태)
state = {}
if os.path.exists(STATE):
    for r in csv.DictReader(open(STATE, encoding='utf-8-sig')):
        t = (r.get('ticker') or '').strip()
        if t:
            state.setdefault(t, []).append(r)
    print(f"     처리 이력 {sum(len(v) for v in state.values())}건 ({len(state)}종목)")
else:
    print("     처리 이력 파일 없음 — 아직 아무것도 처리하지 않은 상태(정상)")

print("\n② 후보 계산")
today = datetime.date.today()
cands = []
for tk, f in fresh.items():
    wb_date = f.get('price_ref_date')
    reasons = []

    # ── filing: 워크북 기준일 이후에 접수된 정기공시가 있는가
    filed = ((_sg.get(tk) or {}).get('status', {}).get('last_known') or '').strip()
    if wb_date and filed and filed > wb_date:
        reasons.append(('filing', f'공시 {filed} > 워크북 {wb_date}'))

    # ── price: 기준가 대비 시세가 크게 움직였는가 (9f층이 이미 계산해 둔 문자열을 쓰지 않고
    #    숫자로 다시 판정한다 — 문자열 파싱은 표시 형식이 바뀌면 조용히 깨진다)
    drift_s = ((_vs.get(tk) or {}).get('price_drift') or '').strip()
    d = num(drift_s.replace('⚠', ''))
    if d is not None and abs(d) >= DRIFT_REVIEW * 100:
        reasons.append(('price', f'기준가 대비 {d:+.1f}%'))

    # ── stale: 워크북이 임계를 넘게 낡았는가
    age = f.get('age_days')
    if isinstance(age, int) and age >= STALE_DAYS:
        reasons.append(('stale', f'워크북 경과 {age}일'))

    # ── event: 재빌드로 풀리는 이벤트 태그가 달려 있는가
    ev = f.get('event') or ''
    for key in EVENT_NEEDS_REBUILD:
        if key in ev:
            reasons.append(('event', ev.split('—')[0].strip()))
            break

    for reason, why in reasons:
        cands.append(dict(ticker=tk, reason=reason, detail=why,
                          workbook_date=wb_date or '', detected_on=today.isoformat()))

by_reason = {}
for c in cands:
    by_reason[c['reason']] = by_reason.get(c['reason'], 0) + 1
print(f"     후보 {len(cands)}건 · 사유별 {by_reason or '없음'}")

print("\n③ 처리 이력 반영 (사람이 처리한 것은 빼고 「지금 볼 것」만 남긴다)")
open_items = []
for c in cands:
    done = False
    for s in state.get(c['ticker'], []):
        st = (s.get('status') or '').strip()
        on = (s.get('decided_on') or '').strip()
        # 같은 사유를 그 사유가 감지된 날 이후에 처리했으면 닫힌 것으로 본다.
        if st in ('완료', '보류') and (not s.get('reason') or s['reason'] == c['reason']) \
                and on and on >= c['detected_on']:
            done = True
            break
        # 재무입력 재빌드는 워크북 기준일을 새로 만들므로, 처리일이 워크북 기준일 이후면 닫힘.
        # ★ 2026-09-09 코덱스 코드감사 warning 수정 — 이 완화 조건이 처리 기록 자신의
        #   reason(s['reason'])은 한 번도 확인하지 않았다. 'price' 사유로 완료 처리된 기록이
        #   그 기록의 workbook_date만으로 나중에 온 전혀 다른 'filing' 후보까지 닫아 버릴 수
        #   있었다(재현됨: test_rebuild_completion_clears_newer_filing) — 완료 기록은 실제로
        #   처리한 사유에만 연결돼야 한다(위 첫 조건과 같은 원칙).
        if st == '완료' and on and c['workbook_date'] and on >= c['workbook_date'] \
                and c['reason'] == 'filing' \
                and (not s.get('reason') or s['reason'] == 'filing'):
            done = True
            break
    if not done:
        open_items.append(c)
print(f"     처리 이력으로 닫힌 항목 {len(cands) - len(open_items)}건 · 남은 항목 {len(open_items)}건")

with open(QUEUE, 'w', encoding='utf-8', newline='') as fp:
    w = csv.writer(fp)
    w.writerow(['ticker', 'reason', 'detail', 'workbook_date', 'detected_on'])
    for c in sorted(open_items, key=lambda x: (x['reason'], x['ticker'])):
        w.writerow([c['ticker'], c['reason'], c['detail'], c['workbook_date'], c['detected_on']])

json.dump({'generated': today.isoformat(),
           'n_candidates': len(cands), 'n_open': len(open_items),
           'by_reason': by_reason,
           'items': sorted(open_items, key=lambda x: (x['reason'], x['ticker']))},
          open(f'{OUT}/rebuild_queue_latest.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print("\n④ 검사")
chk("대기열의 모든 종목이 워크북을 실제로 갖고 있다",
    sorted({c['ticker'] for c in open_items} - set(fresh)), [])
chk("사유가 정의된 넷 중 하나다",
    sorted({c['reason'] for c in open_items} - {'filing', 'price', 'stale', 'event'}), [])
# ★ 입력이 조용히 비면 filing·price 두 사유가 통째로 사라지고 대기열은 「깨끗해 보인다」.
#   원천을 시트에서 옮겨 온 날 넣는다 — 옮기다 이름을 잘못 짚으면 여기서 걸린다.
chk("공시일 원천이 워크북 종목의 과반에 값을 준다 (빈 입력이 사유를 조용히 지우지 않는다)",
    sum(1 for tk in fresh if ((_sg.get(tk) or {}).get('status', {}).get('last_known'))) * 2
    > len(fresh), True)
chk("기준가괴리 원천을 실제로 읽었다 (밸류신호가 비면 price 사유가 영영 안 뜬다)",
    len(_vs) > 0, True)
# 불변식: 처리 이력 파일은 이 스크립트가 만들지도 지우지도 않는다(사람 소유)
chk("처리 이력 파일을 이 층이 건드리지 않았다",
    os.path.exists(STATE) == bool(state), True)
if open_items:
    print("\n     지금 볼 것:")
    for c in sorted(open_items, key=lambda x: (x['reason'], x['ticker'])):
        print(f"       {c['ticker']:6s} [{c['reason']}] {c['detail']}")

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9i층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: rebuild_queue.csv({len(open_items)}행) · rebuild_queue_latest.json")
sys.exit(1 if NG else 0)


