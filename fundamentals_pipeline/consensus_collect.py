# -*- coding: utf-8 -*-
"""컨센서스 목표주가 갱신 — 세션이 받아오고, 이 스크립트가 넣는다(T1의 세션 버전).

★ 설계에서 이 층이 원래 어떻게 돼 있었나
  자동 갱신 설계의 T1은 "주간 스냅샷 예약작업이 컨센서스를 모아 `consensus_latest.csv`로 쓰고
  → 파이프라인이 읽는다"였다. 그 전송이 안 된다는 것이 확인돼(설계 1-B절) 막혀 있었다.
  시세와 같은 처방을 쓴다 — **받아오지 말고, 세션에서 받아 넣는다.**

★ 무엇을 위한 값인가 — 드리프트지 정답이 아니다
  워크북은 만들 때 시장이 보던 컨센서스(`재무입력` 탭의 「컨센서스 목표주가」)를 함께 적어 뒀다.
  그 값과 지금 값을 비교하면 **"내가 이 판단을 내린 뒤 시장의 시각이 얼마나 움직였는가"**가
  나온다. 15% 이상 벌어지면 재검토 후보로 표시한다.
  ※ 컨센서스가 맞다는 뜻이 아니다. 워크북 목표주가를 컨센서스로 **덮어쓰지 않는다** —
    이 프로젝트는 "표시만 한다, 새 판단은 안 만든다"로 돌아간다.

★ 어디서 받나 (2026-09-06 실측)
  WebFetch는 직전 검색 결과에 나온 URL만 열 수 있다(`PROVENANCE_REQUIRED`). 그래서
  ① WebSearch로 그 종목 목표주가 페이지를 찾고 ② 결과 URL을 WebFetch로 여는 두 단계다.
  미국 종목은 stockanalysis.com/stocks/<티커>/forecast/ 가 표준 출처였다(워크북들이 쓴 출처).

사용법
    python3 consensus_collect.py --plan --budget 10
    python3 consensus_collect.py --set AAPL --value 331.5 --n 44 \\
        --source "stockanalysis.com/forecast (2026-09-06 조회)"
    python3 consensus_collect.py --report
"""
import argparse
import csv
import datetime
import json
import os
import sys

BASE = '/home/claude'
STORE = os.path.join(BASE, 'consensus_latest.csv')
FRESH = os.path.join(BASE, 'valuation_models', 'valuation_freshness.json')
DRIFT_REVIEW = 0.15          # 워크북 기준선 대비 이만큼 벌어지면 재검토 후보 — 설계 T1의 초기값
HDR = ['ticker', 'consensus', 'n_analysts', 'collected_on', 'source']


def base_consensus():
    if not os.path.exists(FRESH):
        return {}
    f = json.load(open(FRESH, encoding='utf-8'))['tickers']
    return {t: v.get('consensus_base') for t, v in f.items()}


def load_store():
    if not os.path.exists(STORE):
        return {}
    return {r['ticker']: r for r in csv.DictReader(open(STORE, encoding='utf-8-sig'))}


def save_store(rows):
    with open(STORE, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=HDR)
        w.writeheader()
        for t in sorted(rows):
            w.writerow({k: rows[t].get(k, '') for k in HDR})


def drift_of(base, latest):
    if not base or not latest:
        return None
    return latest / base - 1


def cmd_plan(budget):
    base, store = base_consensus(), load_store()
    today = datetime.date.today()
    # 우선순위: ① 아직 한 번도 안 받은 종목 ② 받은 지 오래된 종목
    order = []
    for t, b in base.items():
        if b is None:
            continue
        r = store.get(t)
        if not r:
            order.append((9999, t, '미수집'))
        else:
            age = (today - datetime.date.fromisoformat(r['collected_on'])).days
            order.append((age, t, f"{age}일 전"))
    order.sort(key=lambda x: (-x[0], x[1]))
    pick = order[:budget]
    print(f"■ 컨센서스 수집 계획 — 상위 {len(pick)}종목 (기준선 보유 {len(order)}종목)")
    print(f"  {'티커':8s}{'워크북 기준선':>14s}   {'최근 수집':12s}")
    for _, t, s in pick:
        print(f"  {t:8s}{base[t]:>14,.2f}   {s:12s}")
    print("\n  다음 단계(세션에서): 종목마다")
    print("    ① WebSearch 로 목표주가 페이지를 찾고 ② 결과 URL을 WebFetch 로 연다")
    print("    ③ python3 consensus_collect.py --set <티커> --value <값> --n <애널리스트 수> --source \"<출처>\"")


def cmd_set(ticker, value, n, source, dry_run=False):
    base, store = base_consensus(), load_store()
    if ticker not in base:
        sys.exit(f"  ✗ {ticker}은 워크북이 없다(컨센서스 기준선 없음).")
    b = base[ticker]
    print(f"■ {ticker} 컨센서스 갱신")
    print(f"  워크북 기준선 {b if b else '(없음)'} · 신규 {value:,.2f}"
          + (f" · 애널리스트 {n}인" if n else "") + f" · 출처: {source}")
    if value <= 0:
        sys.exit("  ✗ 값이 0 이하다.")
    d = drift_of(b, value)
    if d is not None:
        mark = '⚠ 재검토 후보' if abs(d) >= DRIFT_REVIEW else '정상 범위'
        print(f"  드리프트 {d * 100:+.1f}% → {mark} (임계 ±{DRIFT_REVIEW:.0%})")
    if dry_run:
        print("  (dry-run — 저장하지 않음)")
        return
    store[ticker] = dict(ticker=ticker, consensus=f"{value:.4f}",
                         n_analysts=str(n or ''),
                         collected_on=datetime.date.today().isoformat(), source=source)
    save_store(store)
    print(f"  ✓ 저장: consensus_latest.csv ({len(store)}종목)")
    print("  다음: bash /home/claude/run_pipeline.sh 를 돌려야 시트·대시보드에 반영된다.")


def cmd_report():
    base, store = base_consensus(), load_store()
    print(f"■ 컨센서스 드리프트 — 수집 {len(store)}종목 / 기준선 보유 "
          f"{sum(1 for v in base.values() if v)}종목")
    if not store:
        print("  아직 수집한 값이 없다. --plan 으로 대상을 고르고 --set 으로 넣는다.")
        return
    hits = []
    for t, r in sorted(store.items()):
        d = drift_of(base.get(t), float(r['consensus']))
        flag = '⚠' if d is not None and abs(d) >= DRIFT_REVIEW else ' '
        print(f"  {flag} {t:8s} 기준선 {base.get(t) or 0:>10,.2f} → 최신 {float(r['consensus']):>10,.2f}"
              f"  {('%+.1f%%' % (d * 100)) if d is not None else '—':>9s}  ({r['collected_on']})")
        if flag == '⚠':
            hits.append(t)
    print(f"\n  재검토 후보(±{DRIFT_REVIEW:.0%} 이상) {len(hits)}종목: {', '.join(hits) or '없음'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--plan', action='store_true')
    ap.add_argument('--budget', type=int, default=10)
    ap.add_argument('--set', metavar='TICKER')
    ap.add_argument('--value', type=float)
    ap.add_argument('--n', type=int)
    ap.add_argument('--source')
    ap.add_argument('--report', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    if a.plan:
        cmd_plan(a.budget)
    elif a.set:
        if a.value is None or not a.source:
            sys.exit("--set 에는 --value 와 --source 가 필요하다(출처 없는 값은 안 넣는다)")
        cmd_set(a.set, a.value, a.n, a.source, a.dry_run)
    elif a.report:
        cmd_report()
    else:
        ap.print_help()


if __name__ == '__main__':
    main()
