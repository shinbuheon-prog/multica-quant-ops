# -*- coding: utf-8 -*-
"""9e층 — 주간관측·최근변화·예측정확도 신호 (2026-09-06 신설).

'관심종목 주간 스냅샷 적재' 스케줄 작업이 매주 계산하는 표A(주간 집계)·표B(종목 상태)·
표C(변화 이벤트)는 원래 그 작업 **자신의 프롬프트 텍스트 안에서만** 누적됐다(스케줄 작업은
실행 사이에 파일을 못 남기므로 상태를 프롬프트에 저장하는 게 기존 방식이었다). 그래서
지표 시트·대시보드 어디에도 안 보였다. 이제 그 작업이 표B·표C를 **병행해서 CSV로도** 남긴다
(표A는 티커별 신호가 아니라 전역 집계라 대시보드가 build_ops_dash.py에서 직접 읽는다 — 이
층의 대상이 아니다). 이 층은 그 CSV 둘과, 9aj층(s9aj_judgment_scorecard.py)이 쓰는 prediction_accuracy.csv를
읽어 sheet_export.csv의 읽기전용 열 셋으로 내보낸다.

★ 새 원점수가 아니다 — filing_alert(9d층)과 같은 원칙. 이 층이 투자점수·판정·건전성등급을
  바꾸지 않는다.

★ 세 신호의 해제 규칙이 셋 다 다르다(온톨로지.md에 이유를 적어 둔다 — 헷갈리기 쉽다):
  · 주간관측(ticker_status.csv) — 표B 자체가 "매주 통째로 덮어씀"이므로 파일에 있는 값이
    항상 이미 최신이다. 이 층이 따로 해제할 게 없다.
  · 최근변화(change_events.csv) — **신선도 기반** 자동 해제. filing_alert처럼 "재채점하면
    사라짐"이 아니라 "14일(스냅샷 2회차)이 지나면 사라짐"이다. 이 이벤트는 재채점으로
    지워질 사실이 아니라 그냥 "그 주에 있었던 일"이기 때문이다.
  · 예측정확도(prediction_accuracy.csv) — **해제 없음**. 검증된 과거 기록(실현수익률 대조)은
    시간이 지나도 사실이므로 만료 개념 자체가 없다. 항상 최신 검증 1건만 보여준다(같은
    티커가 여러 번 재채점·재검증됐을 수 있으므로).

★ 세 원본 파일 중 하나라도 없으면 "그 신호는 아직 없다"는 **정상 상태**다 — 실패로 취급하지
  않고 그 부분만 빈 값으로 건너뛴다(run_pipeline.sh가 set -euo pipefail이라 여기서 잘못
  실패하면 파이프라인 전체가 멈춘다). filing_alerts.csv 부재 처리(s9d_filing_alert.py)와
  동일 원칙 — "모르면 지운다"가 아니라 "모르면 보여준다"의 반대편(모르면 그냥 공란).
"""
import csv, json, os
import datetime as dt

BASE = '/home/claude'
OUT = '/home/claude/pipeline/out'
TS_SRC = f'{BASE}/ticker_status.csv'          # 표B — 매주 통째로 덮어씀
CE_SRC = f'{BASE}/change_events.csv'          # 표C — append
PC_SRC = f'{BASE}/prediction_accuracy.csv'    # 9aj층 산출물 — append (2026-09-11: 유일한 작성자. 옛 '6단계'는 09-07 삭제)

OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a} vs {b})"))
    OK += g; NG += (not g)

# ★ 2026-09-07 — 박혀 있었다. 아래 (TODAY - 이벤트일)로 14일 신선도 컷오프를 재는데,
#   기준이 안 움직이면 컷오프도 안 움직인다 — 오래된 이벤트가 영원히 '최근'으로 남는다.
TODAY = dt.date.today()
FRESH_DAYS = 14  # 최근변화 신선도 창 — 스냅샷 2회차(격주)까지

# ── ① 주간관측 (표B, ticker_status.csv) ──────────────────────────────────
print("① 주간관측 — ticker_status.csv (표B, 매주 덮어씀이라 이미 latest)")
ts_active = {}
if not os.path.exists(TS_SRC):
    print("     ticker_status.csv 없음 — 주간 스냅샷이 아직 한 번도 CSV를 안 남겼다는 뜻.")
    print("     정상 상태다 (실패 아님) — 공란으로 건너뛴다.")
else:
    ts_rows = list(csv.DictReader(open(TS_SRC, encoding='utf-8-sig')))
    ts_head_ok = (not ts_rows) or {'ticker', 'health_grade', 'ma50_pct'} <= set(ts_rows[0].keys())
    chk("ticker_status.csv에 필요한 열이 전부 있다", ts_head_ok, True)
    for r in ts_rows:
        t = (r.get('ticker') or '').strip()
        if not t:
            continue
        ts_active[t] = dict(health_grade=r.get('health_grade', ''), ma50_pct=r.get('ma50_pct', ''))
    print(f"     종목 {len(ts_active)}개")

# ── ② 최근변화 (표C, change_events.csv) ──────────────────────────────────
print("\n② 최근변화 — change_events.csv (표C), 14일 신선도 컷오프로 자동 해제")
ce_active = {}
ce_stale = []
if not os.path.exists(CE_SRC):
    print("     change_events.csv 없음 — 아직 기록된 변화 이벤트가 없다는 뜻. 정상 상태다.")
else:
    ce_rows = list(csv.DictReader(open(CE_SRC, encoding='utf-8-sig')))
    ce_head_ok = (not ce_rows) or {'date', 'ticker', 'type', 'from_to', 'note'} <= set(ce_rows[0].keys())
    chk("change_events.csv에 필요한 열이 전부 있다", ce_head_ok, True)

    # 티커별 가장 최근 이벤트만 남긴다 (date 기준).
    latest = {}
    for r in ce_rows:
        t = (r.get('ticker') or '').strip()
        d = (r.get('date') or '').strip()
        if not t or not d:
            continue
        if t not in latest or d >= latest[t]['date']:
            latest[t] = r
    print(f"     이벤트 이력이 있는 종목 {len(latest)}개")

    for t, r in latest.items():
        try:
            ev_date = dt.date.fromisoformat(r['date'])
            age = (TODAY - ev_date).days
        except ValueError:
            age = None
        # 날짜를 못 읽으면(형식 오류) 신선도를 판단할 수 없으니 숨기지 않는다 — "모르면 보여준다".
        if age is not None and age > FRESH_DAYS:
            ce_stale.append(t)
            continue
        ce_active[t] = dict(date=r['date'], type=r.get('type', ''),
                             from_to=r.get('from_to', ''), note=r.get('note', ''))
    print(f"     {FRESH_DAYS}일 지나 자동 해제된 종목 {len(ce_stale)}개: "
          f"{', '.join(sorted(ce_stale)) or '(없음)'}")
    print(f"     아직 살아있는 신호 {len(ce_active)}개: {', '.join(sorted(ce_active)) or '(없음)'}")
    chk("활성 신호 + 해제된 신호 = 이벤트 이력이 있는 전체 종목 (어느 쪽으로도 안 새지 않았다)",
        len(ce_active) + len(ce_stale), len(latest))

# ── ③ 예측정확도 (prediction_accuracy.csv) — 해제 없음, 항상 최신 검증만 ──
print("\n③ 예측정확도 — prediction_accuracy.csv, 해제 없음 (검증된 과거는 안 지워짐)")
pc_active = {}
if not os.path.exists(PC_SRC):
    print("     prediction_accuracy.csv 없음 — 아직 검증된 예측이 없다는 뜻. 정상 상태다.")
else:
    pc_rows = list(csv.DictReader(open(PC_SRC, encoding='utf-8-sig')))
    pc_head_ok = (not pc_rows) or {'ticker', 'scored_on', 'verdict', 'price_at_score',
                                    'price_now', 'realized_return_pct', 'verified_on'} <= set(pc_rows[0].keys())
    chk("prediction_accuracy.csv에 필요한 열이 전부 있다", pc_head_ok, True)
    latest = {}
    for r in pc_rows:
        t = (r.get('ticker') or '').strip()
        vo = (r.get('verified_on') or '').strip()
        if not t or not vo:
            continue
        if t not in latest or vo >= latest[t]['verified_on']:
            latest[t] = r
    for t, r in latest.items():
        pc_active[t] = dict(verdict=r.get('verdict', ''), realized_return_pct=r.get('realized_return_pct', ''),
                             verified_on=r.get('verified_on', ''))
    print(f"     검증 이력이 있는 종목 {len(pc_active)}개 (티커당 최신 검증 1건)")


def _multi_history(rows):
    """티커별로 검증일 오름차순 이력 리스트를 만든다. 2건 미만인 티커는 뺀다.

    ★ 2026-09-10 신설 — 맥킨지 "AI 네이티브 기업" 리스트의 Earned Autonomy/Closed Loop
      차용 검토에서 나온 기능. **정답/오답 판정을 절대 하지 않는다** — 이 코드베이스
      어디에도 "판정이 맞았다"를 계산하는 로직이 없고(요청문·회의에서 확인됨), 그걸
      지금 새로 만들면 판정 카테고리별 "맞은 걸로 칠 수익률 범위"라는 새 루브릭을
      발명하는 셈이라 "새 판단은 안 만든다" 원칙과 부딪힌다. 그래서 이 함수는 verdict·
      realized_return_pct·verified_on **세 키만** 원문 그대로 나열한다 — 연속으로
      몇 번 "틀렸는지"는 사람이 직접 읽고 판단한다.
    """
    by_t = {}
    for r in rows:
        t = (r.get('ticker') or '').strip()
        vo = (r.get('verified_on') or '').strip()
        if not t or not vo:
            continue
        by_t.setdefault(t, []).append(dict(verdict=r.get('verdict', ''),
                                            realized_return_pct=r.get('realized_return_pct', ''),
                                            verified_on=vo))
    return {t: sorted(hist, key=lambda h: h['verified_on'])
            for t, hist in by_t.items() if len(hist) >= 2}


pc_multi = _multi_history(pc_rows) if os.path.exists(PC_SRC) else {}
print(f"     검증 이력 2건 이상 누적된 종목 {len(pc_multi)}개 "
      "(정답 판정 없음 — 사람이 직접 읽는 원시 이력)")

print("\n④ 자체 시험 — 검증 이력 누적 감지 (실제 데이터가 아직 없어 인공 입력으로 확인)")
# ★ prediction_accuracy.csv는 채점 후 90거래일이 지나야 첫 행이 쌓인다(가장 이른 시점이
#   2027년 1월 — 온톨로지.md 참고) — 지금 실제로는 0행이라, 이 로직은 "한 번도 안 돌아간
#   코드는 검증된 코드가 아니다" 원칙에 따라 인공 입력으로 직접 시험한다.
_probe = _multi_history([
    {'ticker': '__TEST__', 'verdict': '중립', 'realized_return_pct': '3.1', 'verified_on': '2026-01-05'},
    {'ticker': '__TEST__', 'verdict': '고위험 투기', 'realized_return_pct': '-8.2', 'verified_on': '2026-04-10'},
    {'ticker': '__ONLY_ONE__', 'verdict': '중립', 'realized_return_pct': '1.0', 'verified_on': '2026-02-01'},
])
chk("검증 이력 2건 이상인 종목만 남는다 (1건짜리는 제외)", sorted(_probe.keys()), ['__TEST__'])
chk("남은 이력이 검증일 오름차순으로 정렬된다",
    [h['verified_on'] for h in _probe.get('__TEST__', [])], ['2026-01-05', '2026-04-10'])
chk("정답/오답 라벨을 만들지 않는다 (verdict·realized_return_pct·verified_on 세 키만 있다)",
    sorted(_probe.get('__TEST__', [{}])[0].keys()), ['realized_return_pct', 'verdict', 'verified_on'])

json.dump(ts_active, open(f'{OUT}/ticker_status_latest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump(ce_active, open(f'{OUT}/change_event_latest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump(pc_active, open(f'{OUT}/prediction_check_latest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump(pc_multi, open(f'{OUT}/prediction_history_multi.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9e층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: ticker_status_latest.json({len(ts_active)}) · "
      f"change_event_latest.json({len(ce_active)}) · prediction_check_latest.json({len(pc_active)}) · "
      f"prediction_history_multi.json({len(pc_multi)})")

import sys as _sys; _sys.exit(1 if NG else 0)


