# -*- coding: utf-8 -*-
"""주간관측·최근변화·예측정확도를 **받아오지 않고 계산한다**.

★ 왜 이 층이 생겼나 (2026-09-07)
  시트에 「주간관측·최근변화·예측정확도」 세 열이 있는데 **한 번도 채워진 적이 없다.**
  9e층이 매 실행 스킵되기 때문이고, 스킵하는 이유는 읽으려는 파일이 없기 때문이다 —
  snapshot_history.csv · ticker_status.csv · change_events.csv · drive_sync_log.csv 넷은
  아예 없고 prediction_accuracy.csv는 헤더 한 줄뿐이다.

  그 파일들은 예약작업(주간 스냅샷·공시 감지)이 쓰기로 돼 있었다. 예약작업은 매주
  **성공으로 끝난다.** 그런데 산출물이 없다. 확인해 보니 두 작업 다
  `persistent_session_id: None` — **매 실행이 새 세션·새 컨테이너**다. 그 안에서 쓴 파일은
  이 워크스페이스에 도달할 길이 없다. 설계 문서도 앞부분에서는 「스케줄 작업은 실행 사이
  파일을 못 남긴다」고 정확히 적어 두고, 뒷부분에서 그 작업에게 CSV를 쓰라고 시켰다.
  **성공으로 표시되면서 아무 일도 안 하는 자리**였고, 화면은 그냥 공란이라 조용했다.

★ 그래서 어떻게 바꾸나 — 이 프로젝트가 이미 두 번 쓴 방법을 그대로 쓴다
  「받아오지 말고 계산한다」. 재빌드 대기열(T2)도 원래 예약작업이 파일을 넣어 주는 구조였고,
  전송이 안 되는 것이 확인돼 두 날짜 비교로 바꿨다. 세 열도 마찬가지로 **이미 갖고 있는
  데이터만으로 전부 계산된다**:
    · 주간관석 = 건전성등급(judgment_scores.csv) + 50일선 이격(prices.csv)
    · 최근변화 = 지난 실행의 스냅샷과 이번 값을 비교 (스냅샷은 우리가 직접 쌓는다)
    · 예측정확도 = prediction_log.csv + prices.csv (90거래일 뒤 실현수익률)

★ 예측정확도에 대해 정직하게
  s9c층 주석은 「검증은 WebFetch가 필요해서 이 컨테이너가 못 한다」고 적어 뒀다. 그때는
  맞았다. 지금은 59종목 500~1,000거래일 수정주가가 워크스페이스에 있으므로 **현재가를
  다시 조회할 필요가 없다.** 전제가 바뀌었는데 주석이 안 바뀌어 있었다.

★ 하지 않는 것
  · 점수를 바꾸지 않는다. 세 열은 전부 **읽기전용 표시**다.
  · 만기가 안 된 예측을 채점하지 않는다. 지금 가장 오래된 채점이 2026-08-28이라
    90거래일이 하나도 안 지났다 — **0건이 정상이고, 그 사실을 공란 대신 말로 적는다.**
  · 첫 실행에는 비교할 지난 스냅샷이 없다. 그때 「변화 없음」이라고 적지 않는다 —
    「비교할 이전 스냅샷이 없다」와 「변한 게 없다」는 다르다.

2026-09-07 신설.
"""
import csv
import datetime as dt
import json
import os
import sys
from collections import defaultdict

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
HIST = f'{BASE}/signal_history.csv'          # 우리가 직접 쌓는 스냅샷 (append-only)
HIST_COLS = ['run_date', 'ticker', 'health_grade', 'close', 'ma50_pct', 'ma200_pct']
# ★ 2026-09-09 코덱스 코드감사 warning 수정 — 최근변화를 직전 스냅샷과 이번 값만 비교해
#   매 실행 새로 만들면, 어제 발생한 등급변경이 오늘 「변화 없음」이라는 이유로 바로 사라진다
#   (재현됨: test_recent_event_lost_next_day). 9e층(change_events.csv)은 이벤트를 append하고
#   14일 신선도로 해제하는데, 이 층만 그 규칙(온톨로지 원칙 5)을 안 지키고 있었다. 그래서
#   이 층도 이벤트를 로그에 쌓고 같은 14일 창으로 해제한다 — 9e층의 CE_SRC(change_events.csv,
#   예약작업이 쓰기로 한 파일)와는 별개다. 혼동 방지를 위해 이름을 다르게 둔다.
EVENTS_LOG = f'{BASE}/local_change_events.csv'
EVENTS_COLS = ['run_date', 'ticker', 'event']
FRESH_DAYS = 14      # 9e층(s9e_snapshot_signal.py)과 반드시 같은 값 — 스냅샷 2회차(격주)까지

MA_S, MA_L = 50, 200
JUMP = 10.0          # 하루 ±10% 이상이면 「급변」. 일간 변동으로는 드문 폭이다.
VERIFY_DAYS = 90     # 예측 검증 기간(거래일). s9c층·온톨로지와 같은 값이어야 한다.

ok = ng = 0


def chk(label, got, want):
    global ok, ng
    good = got == want
    print(f"  {'✓' if good else '✗'} {label}: {got}" + ('' if good else f' (기대 {want})'))
    if good:
        ok += 1
    else:
        ng += 1


def detect(prev_row, now_row):
    """지난 스냅샷과 이번 값에서 변화 이벤트를 뽑는다.

    ★ 함수로 뺀 이유: 이 판정은 「직전 스냅샷이 있어야」 발화하는데, 첫 적재에는 없고
      같은 기준일이 두 번 오면 또 안 나온다. 그래서 **실제 데이터로는 몇 주 뒤에야
      처음 돌아간다.** 그때까지 이 코드가 맞는지 아무도 모르는 상태가 된다 —
      이 프로젝트에서 그건 「장식이 된 검사」와 같은 자리다.
      그래서 아래 self_test()가 매 실행 네 가지 이벤트를 인공 입력으로 통과시킨다.
    """
    ev = []
    if prev_row['health_grade'] and now_row['health_grade'] \
            and prev_row['health_grade'] != now_row['health_grade']:
        ev.append(f"등급변경 {prev_row['health_grade']}→{now_row['health_grade']}")
    for col, lab in (('ma50_pct', '50일선'), ('ma200_pct', '200일선')):
        if prev_row[col].strip() and now_row[col].strip():
            a, b = float(prev_row[col]), float(now_row[col])
            if (a < 0) != (b < 0):
                ev.append(f"{lab} {'상향' if b > 0 else '하향'}돌파")
    if prev_row['close'].strip() and now_row['close'].strip():
        mv = (float(now_row['close']) / float(prev_row['close']) - 1) * 100
        if abs(mv) >= JUMP:
            ev.append(f"급변 {mv:+.1f}%")
    return ev


def self_test():
    """네 가지 이벤트가 실제로 잡히는지, 그리고 아무 일 없을 때 안 잡히는지 확인한다."""
    def row(g='B', c='100', m50='5', m200='5'):
        return {'health_grade': g, 'close': c, 'ma50_pct': m50, 'ma200_pct': m200}
    cases = [
        ('등급변경', row(g='B'), row(g='A'), '등급변경 B→A'),
        ('50일선 상향돌파', row(m50='-2'), row(m50='3'), '50일선 상향돌파'),
        ('200일선 하향돌파', row(m200='4'), row(m200='-1'), '200일선 하향돌파'),
        ('급변', row(c='100'), row(c='112'), '급변 +12.0%'),
    ]
    got = {}
    for name, a, b, want in cases:
        got[name] = want in detect(a, b)
    got['변화 없으면 아무것도 안 잡는다'] = (detect(row(), row()) == [])
    # 값이 비어 있으면 비교하지 않는다 — 빈 값을 0으로 읽으면 없는 돌파가 생긴다
    got['빈 값은 비교하지 않는다'] = (detect(row(m50=''), row(m50='5')) == [])
    return got


def main():
    global ok, ng
    print("■ 주간관측·최근변화·예측정확도 (9q층 — 받아오지 않고 계산한다)")

    px = defaultdict(list)
    for r in csv.DictReader(open(f'{OUT}/prices.csv', encoding='utf-8')):
        if r['adjclose'].strip():
            px[r['ticker']].append((r['date'], float(r['adjclose'])))
    for t in px:
        px[t].sort()
    J = {r['ticker']: r for r in csv.DictReader(open(f'{BASE}/judgment_scores.csv',
                                                     encoding='utf-8-sig'))}
    # ★ 2026-09-09 코덱스 재감사 warning 수정 (원칙 2·4) — prices.csv가 있어도 모든 행의
    #   adjclose가 공란이면(가격 수집 전이거나 이번 실행에서 수집이 실패한 정상 상태) px가
    #   빈 dict가 되고, max(빈 시퀀스)가 ValueError로 죽어 set -euo pipefail 아래서 9q
    #   이후 전 층을 멈췄다. s9ad_macro_regime.py가 이미 쓴 패턴과 같다 — 크래시 대신
    #   "미수집"으로 정상 종료하고 빈 결과를 남긴다.
    if not px:
        print("  (prices.csv에 유효한 종가가 하나도 없음 — 가격 수집 전이거나 이번 실행 수집 실패, "
              "빈 결과를 남기고 정상 종료)")
        json.dump({'status': '미수집', 'run_date': None,
                   'weekly_watch': {}, 'recent_change': {}, 'change_note': '가격 데이터 없음 (미수집)',
                   'prediction_check': {}, 'pending': 0},
                  open(f'{OUT}/local_signals.json', 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        return 0
    run_date = max(d for v in px.values() for d, _ in v)

    # ───────────────────────────── ① 주간관측
    watch, rows_now = {}, []
    for t in sorted(J):
        s = px.get(t, [])
        if len(s) < MA_S:
            continue
        cl = [v for _, v in s]
        ma50 = sum(cl[-MA_S:]) / MA_S
        d50 = (cl[-1] / ma50 - 1) * 100
        d200 = ((cl[-1] / (sum(cl[-MA_L:]) / MA_L) - 1) * 100) if len(cl) >= MA_L else None
        g = (J[t].get('health_grade') or '').strip()
        watch[t] = (f"{g} · " if g else '') + f"50일선 {d50:+.1f}%"
        rows_now.append({'run_date': run_date, 'ticker': t, 'health_grade': g,
                         'close': f'{cl[-1]:.4f}', 'ma50_pct': f'{d50:.2f}',
                         'ma200_pct': '' if d200 is None else f'{d200:.2f}'})
    print(f"\n① 주간관측 {len(watch)}종목 (기준일 {run_date})")
    chk('50일선을 못 재는 종목은 관측에서 빠진다 (짧은 계열에 0을 채우지 않는다)',
        sorted(t for t in J if t not in watch), sorted(t for t in J if len(px.get(t, [])) < MA_S))
    # ★ 2026-09-07 — 온톨로지에 「주간관측의 등급 부분은 건전성등급과 반드시 같다」고 적었다.
    #   적어만 두면 장식이다. 여기서 검사한다. (전에는 이 둘이 서로 다른 루브릭이라 "달라도
    #   정상"이었는데, 계산을 세션 안으로 옮기면서 주간관측이 건전성등급을 그대로 가져다
    #   쓰게 됐다 — 그때 문서를 안 고쳐서 「달라도 정상」이라는 옛 설명이 남아 있었다.)
    chk('주간관측의 등급 부분이 건전성등급과 같다 (등급이 없으면 접두사 없이 이격만 적는다)',
        sorted(t for t, v in watch.items()
               if v != ((f"{(J[t].get('health_grade') or '').strip()} · "
                         if (J[t].get('health_grade') or '').strip() else '')
                        + v.split(' · ')[-1])), [])

    # ───────────────────────────── ② 최근변화 — 지난 스냅샷과 비교, 14일 신선도로 유지
    prev = {}
    if os.path.exists(HIST):
        h = [r for r in csv.DictReader(open(HIST, encoding='utf-8-sig'))]
        dates = sorted({r['run_date'] for r in h if r['run_date'] < run_date})
        if dates:
            prev = {r['ticker']: r for r in h if r['run_date'] == dates[-1]}
    new_events, note = {}, ''
    if not prev:
        note = ('비교할 이전 스냅샷이 없다 — 이번이 첫 적재다. '
                '「변화 없음」이 아니라 「아직 비교 못 함」이다')
        print(f"\n② 최근변화 — {note}")
    else:
        base = sorted({r['run_date'] for r in
                       csv.DictReader(open(HIST, encoding='utf-8-sig'))
                       if r['run_date'] < run_date})[-1]
        for r in rows_now:
            t = r['ticker']
            p = prev.get(t)
            if not p:
                continue
            ev = detect(p, r)
            if ev:
                new_events[t] = ' · '.join(ev) + f" ({base}→{run_date})"
        print(f"\n② 이번 실행에서 새로 감지된 변화 {len(new_events)}종목 (직전 스냅샷 {base} 대비)")
        for t, e in sorted(new_events.items())[:8]:
            print(f"     {t:6s} {e}")
    chk('이전 스냅샷이 없을 때 변화 0건을 「변화 없음」이라 적지 않는다',
        bool(prev) or note != '', True)

    # 새로 감지된 이벤트를 로그에 쌓는다(같은 run_date를 두 번 안 쌓음 — HIST와 같은 방식).
    ev_new_file = not os.path.exists(EVENTS_LOG)
    ev_already_dates = set()
    if not ev_new_file:
        ev_already_dates = {r['run_date'] for r in csv.DictReader(open(EVENTS_LOG, encoding='utf-8-sig'))}
    if new_events and run_date not in ev_already_dates:
        with open(EVENTS_LOG, 'a', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=EVENTS_COLS, lineterminator='\n')
            if ev_new_file:
                w.writeheader()
            for t, e in sorted(new_events.items()):
                w.writerow({'run_date': run_date, 'ticker': t, 'event': e})

    # 화면에 내보내는 「최근변화」는 이번 실행에서 새로 잡힌 것뿐 아니라, 로그에 쌓인
    # 이벤트 중 14일 이내인 것도 포함한다 — 9e층과 같은 신선도 규칙(원칙 5).
    events, ev_stale = {}, []
    if os.path.exists(EVENTS_LOG):
        ev_rows = list(csv.DictReader(open(EVENTS_LOG, encoding='utf-8-sig')))
        latest_by_ticker = {}
        for r in ev_rows:
            t = r['ticker']
            if t not in latest_by_ticker or r['run_date'] >= latest_by_ticker[t]['run_date']:
                latest_by_ticker[t] = r
        for t, r in latest_by_ticker.items():
            try:
                age = (dt.date.fromisoformat(run_date) - dt.date.fromisoformat(r['run_date'])).days
            except ValueError:
                age = None
            if age is not None and age > FRESH_DAYS:
                ev_stale.append(t)
                continue
            events[t] = r['event']
    print(f"     14일 신선도 반영 후 활성 최근변화 {len(events)}종목 "
          f"(그중 이번 신규 {len(new_events)}) · 이번에 만료된 종목 {len(ev_stale)}개: "
          f"{', '.join(sorted(ev_stale)) or '(없음)'}")
    # ★ 실제 이벤트는 몇 주 뒤에야 처음 나온다. 그때까지 이 판정이 맞는지 모르는 채로
    #   두면 「한 번도 안 돌아간 코드」가 된다. 인공 입력으로 매 실행 확인한다.
    _st = self_test()
    print("     판정 자체 검사: " + ' · '.join(f"{k}{'✓' if v else '✗'}" for k, v in _st.items()))
    chk('네 가지 변화 판정이 인공 입력에서 실제로 발화한다 (실데이터가 없어도 코드는 검증한다)',
        sorted(k for k, v in _st.items() if not v), [])

    # ───────────────────────────── ③ 예측정확도 — 만기가 지난 것만 채점
    # ★ 2026-09-09 코덱스 코드감사 critical #1 수정 — 같은 티커에 만기 완료 예측과
    #   새 만기 전 예측이 함께 있으면, 티커만으로 비교하던 옛 검사는 정상적인 과거 검증을
    #   미래참조로 오판했다(재현됨: test_mature_and_pending_same_ticker_false_failure).
    #   채점 완료·만기 전 판정은 반드시 (ticker, scored_on) 단위로 구분해야 한다 —
    #   같은 티커라도 채점일이 다르면 완전히 다른 예측이다.
    checks, checks_keys, pending_keys, pending = {}, set(), set(), 0
    if os.path.exists(f'{BASE}/prediction_log.csv'):
        for r in csv.DictReader(open(f'{BASE}/prediction_log.csv', encoding='utf-8-sig')):
            t, d0 = r['ticker'], r['scored_on']
            if not r['price_at_score'].strip() or t not in px:
                continue
            after = [(d, v) for d, v in px[t] if d >= d0]
            if len(after) <= VERIFY_DAYS:
                pending += 1
                pending_keys.add((t, d0))      # 아직 90거래일이 안 지났다 — 채점하지 않는다
                continue
            d1, v1 = after[VERIFY_DAYS]
            ret = (v1 / float(r['price_at_score']) - 1) * 100
            checks[t] = f"{r['verdict']} · 실현 {ret:+.1f}% ({d1} 검증)"
            checks_keys.add((t, d0))
    print(f"\n③ 예측정확도 — 검증 완료 {len(checks)}건 · 만기 전 {pending}건")
    if not checks:
        print(f"     가장 오래된 채점이 아직 {VERIFY_DAYS}거래일을 안 지났다. "
              f"0건이 정상이며, 없는 값을 지어내지 않는다")
    # ★ 만기 전인데 채점된 게 하나라도 있으면 그건 미래를 앞당겨 본 것이다 — 치명적이다.
    #   (ticker, scored_on) 쌍으로 비교하므로 같은 티커의 다른 예측끼리는 절대 안 부딛힌다.
    chk('만기가 안 지난 예측이 채점되지 않았다 (미래를 당겨 쓰지 않는다, 티커+채점일 단위)',
        sorted(checks_keys & pending_keys), [])

    # ───────────────────────────── ④ 저장 — 스냅샷은 지우지 않고 쌓는다
    new = not os.path.exists(HIST)
    with open(HIST, 'a', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=HIST_COLS, lineterminator='\n')
        if new:
            w.writeheader()
        already = set()
        if not new:
            already = {r['run_date'] for r in csv.DictReader(open(HIST, encoding='utf-8-sig'))}
        if run_date not in already:
            w.writerows(rows_now)
    n_hist = sum(1 for _ in open(HIST, encoding='utf-8')) - 1
    print(f"\n④ 스냅샷 이력 {n_hist}행 · 기준일 {run_date} "
          f"{'추가' if run_date not in already else '이미 있어 건너뜀'}")
    chk('같은 기준일을 두 번 쌓지 않는다 (파이프라인은 하루에도 여러 번 돈다)',
        len({(r['run_date'], r['ticker']) for r in
             csv.DictReader(open(HIST, encoding='utf-8-sig'))}), n_hist)

    json.dump({'status': 'ok', 'run_date': run_date,
               'weekly_watch': watch, 'recent_change': events, 'change_note': note,
               'prediction_check': checks, 'pending': pending},
              open(f'{OUT}/local_signals.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print("\n" + "=" * 64)
    print(f"  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9q층 실패')
    print(f"  ✅ 9q층 통과 — 주간관측 {len(watch)} · 최근변화 {len(events)} · "
          f"예측검증 {len(checks)}(만기 전 {pending})")
    print(f"  저장: local_signals.json · {os.path.basename(HIST)}")


if __name__ == '__main__':
    main()


