# -*- coding: utf-8 -*-
"""수정주가 교차 검증 — 남이 조정해 준 값을 우리가 배당으로 재현해 본다.

★ 왜 이 층이 생겼나 (2026-09-07)
  59종목 전부 수정주가를 갖고 있는데, 그 값은 **stockanalysis 한 곳에서** 왔다.
  수정주가는 원종가에 배당·분할을 되반영한 **가공값**이라, 조정이 틀려도 화면에서는
  그냥 매끄러운 곡선으로 보인다. 팩터·IC·백테스트가 전부 이 계열 위에 서 있으므로
  조정이 틀리면 그 위의 결론이 조용히 다 틀린다.

  원래 계획은 「배당·분할로 수정주가를 직접 생성」이었다. 그런데 이미 조정된 값을
  갖고 있으므로, 다시 만드는 것보다 **독립된 출처로 검산**하는 편이 값어치가 크다.
  배당 기록은 Alpha Vantage에서, 수정주가는 stockanalysis에서 온다 — 서로 모른다.

★ 무엇을 검사하나
  조정계수 F(t) = 수정주가(t) / 원종가(t) 를 만든다. 이론상 F는
    · 배당락일·분할일이 아닌 날에는 **변하지 않는다** (계단함수다)
    · 배당락일 d 에서는 정확히  F(d 직전영업일) / F(d) = 1 − 배당 / 원종가(d 직전영업일)
  이 두 가지는 stockanalysis가 어떻게 계산했는지 몰라도 **성립해야 하는 관계**다.
  그래서 남의 계산을 재현하는 게 아니라 **관계가 성립하는지**를 본다.

★ 대조군을 반드시 둔다
  배당락일이 하나도 없는 종목(MUFG — 마지막 배당락 2026-03-31로 창 밖)에서는
  F가 전 구간 1이어야 한다. 이게 없으면 「F가 안 변한다」는 검사가
  **모든 종목에서 그냥 참**일 수 있고, 그러면 검사가 아무것도 안 하는 것이다.

★ 하지 않는 것
  · 수정주가를 고치지 않는다. 어긋나면 **어긋났다고 적을 뿐**이다.
  · 원종가가 없는 구간은 검사하지 않는다. 무료 티어의 원종가는 100거래일이 한계이고,
    없는 구간을 통과로 세면 검사가 커버리지를 부풀린다 — 잰 구간을 그대로 밝힌다.

2026-09-07 신설.
"""
import csv
import datetime as dt
import json
import re
import os
import sys
from collections import defaultdict

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
DIV = f'{BASE}/av_dividends.csv'
COV = f'{BASE}/av_dividend_coverage.csv'   # 조회한 사실 자체 — 「무배당」과 「미조회」를 가른다
REPORT = f'{OUT}/adj_verify.json'

# ★ 허용오차를 데이터에서 뽑지 않는다 — 그러면 데이터가 나쁠수록 기준이 헐거워진다.
#   (실제로 처음엔 「배당락일이 아닌 날의 흔들림 최대값 × 10」으로 잡았다가, 한 종목의
#   불량 행 하나가 기준을 0.47까지 벌려 놓아 NEE의 실제 어긋남을 통과시켰다. 데이터에서
#   기준을 뽑으면 오염된 데이터가 스스로에게 면죄부를 준다.)
#   원종가와 수정주가는 둘 다 **소수 둘째 자리까지만 게재**된다. 그러므로 각 값에는
#   최대 반 센트의 반올림이 있고, F = 수정주가/원종가 의 상대오차는 그 둘의 합으로 막힌다.
#   이건 데이터가 아니라 **게재 규칙에서 나오는 한계**다.
HALF_CENT = 0.005

ok = ng = 0
SKIPPED = {}


def f_bound(adj_v, close_v):
    """F 한 개에 실릴 수 있는 최대 상대 반올림 오차."""
    return HALF_CENT / abs(adj_v) + HALF_CENT / abs(close_v)


def chk(label, got, want):
    global ok, ng
    good = got == want
    print(f"  {'✓' if good else '✗'} {label}: {got}" + ('' if good else f' (기대 {want})'))
    if good:
        ok += 1
    else:
        ng += 1


def read_rows(path, skip_hash=True):
    fh = open(path, encoding='utf-8')
    lines = [l for l in fh if not (skip_hash and l.startswith('#'))]
    return list(csv.DictReader(lines))


def load_close():
    """원종가. prices_adj(종가+수정주가 동시 게재)와 prices_av(AV 원시 OHLCV) 둘 다 본다.

    ★ 여기서 내가 실제로 틀렸던 것 (2026-09-07)
      처음엔 prices_adj의 종가를 무조건 읽었다. 그랬더니 BE의 2026-08-28 종가가
      수정주가와 4.5% 어긋났고, 나는 그것을 「파이프라인이 장중 값을 쓰고 있다」고
      진단했다. **틀렸다.** 1층 `read_px`는 그 행을 이미 버리고 있었다 — 수정주가 칸이
      비어 있기 때문이다(장중에 받아 아직 안 나온 것이고, 파일 헤더도
      `ADJCLOSE_MISSING=2026-08-28`이라고 스스로 적어 두고 있다).
      틀린 건 파이프라인이 아니라 **여기, 같은 규칙을 옮겨 적지 않은 새 읽기 함수**였다.
      규칙이 한 파일에만 살아 있으면 다음 파일에서 그대로 재발한다 —
      장기 주가 적재기에서 이미 한 번 겪은 일이다.
    """
    close = defaultdict(dict)
    for p in sorted(os.listdir(f'{BASE}/prices_adj')):
        if not p.endswith('.csv'):
            continue
        tk = p[:-4]
        skip = []
        for r in read_rows(f'{BASE}/prices_adj/{p}'):
            if not r.get('close', '').strip():
                continue
            if not r.get('adjclose', '').strip():
                # 1층 read_px의 ④와 같은 규칙이다. 수정주가가 안 나온 행은 장중에 받은
                # 행이고, 그 「종가」는 종가가 아니다.
                skip.append(r['date'])
                continue
            close[tk][r['date']] = float(r['close'])
        SKIPPED[tk] = sorted(skip)
    for p in sorted(os.listdir(f'{BASE}/prices_av')):
        if not p.endswith('.csv'):
            continue
        tk = p[:-4]
        for r in read_rows(f'{BASE}/prices_av/{p}'):
            if r.get('close', '').strip():
                close[tk].setdefault(r['timestamp'], float(r['close']))
    return close


def load_adj():
    adj = defaultdict(dict)
    for p in sorted(os.listdir(f'{BASE}/prices_long')):
        if not p.endswith('.csv'):
            continue
        tk = p[:-4]
        fh = open(f'{BASE}/prices_long/{p}', encoding='utf-8')
        fh.readline()
        for r in csv.DictReader(fh):
            if r['adjclose'].strip():
                adj[tk][r['date']] = float(r['adjclose'])
    return adj


def main():
    global ok, ng
    print("■ 수정주가 교차 검증 (9p층)")
    # ★ 2026-09-26 — 이 층은 원천이 없으면 FileNotFoundError로 **죽었다**. set -e 때문에
    #   파이프라인 전체가 여기서 멈춘다. 그런데 이 층의 일은 「남의 조정을 우리 배당 기록으로
    #   검산」하는 것이라, 대조할 한쪽이 없으면 검산 자체가 성립하지 않는다.
    #   2026-09-18 컨테이너 초기화로 prices_adj·prices_av 두 벌이 사라졌고, 09-23 회차에서
    #   이미 「대체할 사본이 없어 건너뛴다」고 정해 두었다 — 그 결정을 코드로 옮긴다.
    #   **없는 것을 통과시키지도, 실패시키지도 않는다**(9y층 되돌리는-층 예외와 같은 모양).
    _missing = [d for d in ('prices_adj', 'prices_av')
                if not os.path.isdir(f'{BASE}/{d}') or not os.listdir(f'{BASE}/{d}')]
    if _missing:
        print(f"  · 원천이 없어 이번 회차는 건너뜁니다 — {' · '.join(_missing)}")
        print("    (2026-09-18 초기화로 유실. 되찾으면 검사가 그대로 다시 돕니다.)")
        print("    이 층을 「통과」로 세지 않습니다 — 확인하지 못한 것입니다.")
        json.dump({'status': '건너뜀', '사유': '원천 없음', '없는_원천': _missing,
                   'on': dt.date.today().isoformat()},
                  open(f'{OUT}/adj_verify.json', 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        return
    close, adj = load_close(), load_adj()
    divs = defaultdict(dict)
    for r in read_rows(DIV):
        divs[r['ticker']][r['ex_dividend_date']] = float(r['amount'])
    # ★ 조회한 사실은 배당 행이 아니라 **커버리지 파일**이 갖고 있다. 배당이 0건인 종목은
    #   av_dividends.csv에 한 줄도 없어서, 그 파일만 보면 「안 받아 온 종목」과 똑같아 보인다.
    #   실제로 그 둘을 섞어 진짜 배당락일을 「출처 불일치」로 잘못 센 적이 있다.
    covered = {r['ticker'] for r in read_rows(COV)} if os.path.exists(COV) else set(divs)

    # ★ 2026-09-07 추가 — 「무배당 0건」이 사실인지 **API가 죽어 있었던 흔적**인지 가른다.
    #   그날 실제로 겪은 일이다: 무료 한도(25회/일)를 다 쓴 뒤 DIVIDENDS를 부르면 오류가
    #   아니라 **빈 응답 `{}`**이 온다. ATI를 물었더니 `{}`가 왔는데, 그걸 그대로 「배당 없음」
    #   으로 적었으면 한도 소진 흔적을 사실로 대장에 박을 뻔했다. 답을 이미 아는 종목(JNJ,
    #   배당 기록 보유)을 대조로 한 번 더 물어 봤더니 그것도 `{}`였다 — 즉 무배당이 아니라
    #   **모름**이었다. 그래서 아무것도 안 적었다.
    #   여기서 거는 규칙: **0건을 적은 날에는, 같은 날 0건이 아닌 행도 있어야 한다.**
    #   그날 API가 실제로 값을 돌려줬다는 증거다. 하루치가 통째로 0이면 그건 「그날 상장사
    #   전부가 무배당이었다」가 아니라 「그날 응답이 안 왔다」는 뜻이다.
    #   (한도가 하루 중간에 떨어진 경우까지는 이 검사로 못 잡는다 — 그건 위 대조 호출
    #   절차가 막는다. 검사가 못 닿는 자리를 안 닿는다고 적어 둔다.)
    if os.path.exists(COV):
        by_day = defaultdict(list)
        for r in read_rows(COV):
            by_day[r['checked_on']].append(int(r['n_exdates']))
        dead_days = sorted(d for d, ns in by_day.items() if ns and max(ns) == 0)
        chk('「배당 0건」을 적은 날마다 같은 날 0건이 아닌 행도 있다 '
            '(응답이 안 온 날을 「무배당」으로 적지 않았다)', dead_days, [])

    # ★ 배당 기록을 받아 온 종목만 검사 대상이다. 기록이 없는 종목은 「배당이 없는 종목」이
    #   아니라 **아직 안 받아 온 종목**이다 — 처음에 그 둘을 섞어 23종목을 「대조군」이라
    #   불렀고, 그 안의 BWXT·GLW·VRT의 배당락일을 「출처 불일치」로 잘못 셌다.
    #   무료 호출 한도(25/일) 때문에 전 종목을 받을 수 없으므로, 못 받은 종목은
    #   통과시키지도 실패시키지도 않고 **검사 대상에서 뺀다.**
    have = sorted(set(close) & set(adj) & covered)
    tks = [t for t in have if len(set(close[t]) & set(adj[t])) >= 40]
    print(f"\n① 배당 기록이 있고 원종가·수정주가가 같은 날짜에 둘 다 있는 종목 {len(tks)}개: "
          f"{' · '.join(tks)}")
    print(f"   배당 유무를 아직 확인 안 한 {len(set(adj) - covered)}종목은 검사 대상이 아니다 "
          f"(무료 한도 25회/일 · 종목당 1회)")
    chk('배당 0건인 종목이 「미조회」와 섞이지 않는다 (커버리지 파일이 조회 사실을 따로 갖는다)',
        sorted(covered - set(divs)) != [] and set(covered) >= set(divs), True)
    print(f"   (원종가는 Alpha Vantage 무료 티어라 최근 100거래일이 한계다 — "
          f"그 밖의 구간은 검사하지 않는다)")

    rows, steps, drift = {}, [], []
    for t in tks:
        days = sorted(set(close[t]) & set(adj[t]))
        F = {d: adj[t][d] / close[t][d] for d in days}
        ex = {d: a for d, a in divs.get(t, {}).items() if days[0] < d <= days[-1]}
        # 배당락일이 아닌 날에 F가 움직이면 두 출처가 그날 서로 다른 값을 말하는 것이다.
        # 반올림으로 설명되는 폭을 넘는 것만 남긴다 — 반올림은 데이터가 아니라 게재 규칙에서 온다.
        for i in range(1, len(days)):
            d0, d1 = days[i - 1], days[i]
            if d1 in ex:
                continue
            r = abs(F[d1] / F[d0] - 1)
            b = f_bound(adj[t][d0], close[t][d0]) + f_bound(adj[t][d1], close[t][d1])
            if r > b * 2:
                drift.append({'ticker': t, 'date': d1, 'rel': r, 'bound': b * 2,
                              'adj': adj[t][d1], 'close': close[t][d1]})
        rows[t] = {'days': len(days), 'range': [days[0], days[-1]], 'ex_in_window': sorted(ex)}
        for d in sorted(ex):
            if d not in days or days.index(d) == 0:
                rows[t].setdefault('skipped', []).append(f'{d}: 원종가 구간 밖이거나 첫날')
                continue
            prev = days[days.index(d) - 1]
            got = F[prev] / F[d]
            want = 1 - ex[d] / close[t][prev]
            b = (f_bound(adj[t][prev], close[t][prev]) + f_bound(adj[t][d], close[t][d])
                 + HALF_CENT / close[t][prev])      # 이론값 쪽 직전종가 반올림까지 더한다
            steps.append({'ticker': t, 'ex_date': d, 'amount': ex[d],
                          'prev_close': close[t][prev], '관측계단': got, '이론계단': want,
                          '차이': got - want, '반올림한계': b * 2})

    _sk = sorted({d for v in SKIPPED.values() for d in v})
    print(f"\n①-b 수정주가가 아직 안 나온 행(=장중에 받은 행)의 종가는 쓰지 않았다: "
          f"{' · '.join(_sk) or '없음'} "
          f"({sum(1 for v in SKIPPED.values() if v)}개 파일 · 1층 read_px ④와 같은 규칙)")
    chk('그런 행이 실제로 있다 (없으면 이 걸러내기가 아무 일도 안 한 것이다)',
        len(_sk) > 0, True)

    print(f"\n② 배당락일이 아닌 날에 조정계수가 움직인 곳 — 두 출처가 어긋난 날")
    print(f"   판정 기준은 데이터가 아니라 **게재 자릿수**에서 나온다: 원종가·수정주가 모두")
    print(f"   소수 둘째 자리까지이므로 각 값에 반 센트, F 비교 한 건에 그 합의 2배까지가 한계다")
    bydate = defaultdict(list)
    for x in drift:
        bydate[x['date']].append(x)
    for d, xs in sorted(bydate.items(), key=lambda kv: -len(kv[1]))[:5]:
        print(f"     {d}: {len(xs)}종목 — " + ' · '.join(
            f"{x['ticker']}({x['rel']:.2%})" for x in sorted(xs, key=lambda y: -y['rel'])[:6]))
    chk('배당락일이 아닌 날에 조정계수가 반올림 이상으로 움직인 (종목,날짜)가 없다',
        len(drift), 0)

    print(f"\n③ 배당락일 {len(steps)}건 — 조정계수의 계단이 배당과 맞는가")
    bad = []
    for s in steps:
        okk = abs(s['차이']) <= s['반올림한계']
        if not okk:
            bad.append(f"{s['ticker']} {s['ex_date']} 차이 {s['차이']:+.2e} > 한계 {s['반올림한계']:.2e}")
        print(f"   {'✓' if okk else '✗'} {s['ticker']:5s} {s['ex_date']} 배당 ${s['amount']:<7.4f} "
              f"직전종가 ${s['prev_close']:<8.2f} 관측 {s['관측계단']:.6f} vs 이론 {s['이론계단']:.6f}"
              f" (차이 {s['차이']:+.1e} · 한계 {s['반올림한계']:.1e})")
    chk('배당락일마다 조정계수의 계단이 배당액과 일치한다', bad, [])

    print("\n④ 검사가 실제로 발화하는지 — 대조군과 검정력")
    ctrl = [t for t in tks if not rows[t]['ex_in_window']]
    print(f"   배당 기록은 있는데 창 안에 배당락일이 없는 대조군 {len(ctrl)}종목: "
          f"{' · '.join(ctrl) or '없음'}")
    chk('그런 대조군이 존재한다 (없으면 「배당락일이 아니면 F가 안 변한다」를 확인할 수 없다)',
        len(ctrl) > 0, True)
    chk('대조군에서는 조정계수가 한 번도 움직이지 않는다',
        sorted({x['ticker'] for x in drift} & set(ctrl)), [])
    # ★ 계단이 반올림 한계보다 확실히 커야 「일치한다」는 말에 뜻이 있다.
    _weak = [f"{s['ticker']} {s['ex_date']}" for s in steps
             if abs(1 - s['이론계단']) <= s['반올림한계'] * 3]
    print(f"   계단이 반올림 한계의 3배에 못 미쳐 검정력이 약한 건: {len(_weak)}건"
          + (f" — {' · '.join(_weak)}" if _weak else ''))
    chk('검정력이 있는 배당락일이 최소 5건 있다 (한두 건으로 「검증했다」고 하지 않는다)',
        len(steps) - len(_weak) >= 5, True)

    print("\n⑤ 검사한 구간을 그대로 밝힌다 (검사 못 한 곳을 통과로 세지 않는다)")
    tot_adj = sum(len(adj[t]) for t in adj)
    tot_chk = sum(rows[t]['days'] for t in tks)
    print(f"   수정주가 전체 {tot_adj:,}일 중 원종가가 있어 검사한 날 {tot_chk:,}일 "
          f"({tot_chk / tot_adj * 100:.1f}%) · 종목 {len(tks)}/{len(adj)}")
    chk('검사 못 한 구간이 있다는 사실이 기록된다', tot_chk < tot_adj, True)

    json.dump({'status': 'ok', 'half_cent': HALF_CENT, 'tickers': rows,
               'steps': steps, 'control': ctrl, 'drift': drift,
               'checked_days': tot_chk, 'total_adj_days': tot_adj,
               'ok': ok, 'ng': ng},
              open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print("\n" + "=" * 64)
    print(f"  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9p층 실패')
    print(f"  ✅ 9p층 통과 — 배당락일 {len(steps)}건에서 남의 수정주가가 "
          f"우리 배당 기록과 맞는다 (대조군 {len(ctrl)}종목 포함)")
    print(f"  저장: {os.path.basename(REPORT)}")


if __name__ == '__main__':
    main()


