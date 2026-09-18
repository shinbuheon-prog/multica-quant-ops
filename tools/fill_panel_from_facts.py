# -*- coding: utf-8 -*-
"""재무 패널에 빠진 종목을 SEC 팩트에서 **제안본으로** 채운다 (2026-09-18).

★ 왜 필요한가
  `panel_merged.csv`가 59종목뿐인데 유니버스는 69종목이다. 빠진 10종목
  (ABT·AVGO·CCJ·ENPH·MP·NTSK·PATH·SOFI·TENB·XOM)은 재무가 통째로 없어서
  TTM·밸류·퀄리티·성장 팩터가 전부 빈칸이고, 그 여파가 여러 층의 검사로 새어 나온다
  (build_ops 「종목 69개」가 59로, 군집 A가 13에서 11로, 수기 판독 집계가 179에서 103으로).
  상수를 실측값에 맞춰 낮추면 검사는 초록이 되지만 **구멍은 그대로 남는다.**

  그런데 이번에 받아 둔 `ops/facts/facts.csv`(SEC companyfacts 62,760행)에 그중 9종목이
  이미 들어 있다. 즉 채울 수 있다 — 지어내는 게 아니라 SEC 원본에서 옮기는 것이다.

★ 어느 값을 쓰는가 — **최초 공시값**이다
  한 분기에 여러 접수번호가 있으면 **가장 먼저 접수된 것**의 값을 쓴다. 나중에 고쳐진 값을
  쓰면서 1층이 붙이는 known_date(=최초 접수일)를 그대로 두면, 그때는 알 수 없던 숫자를
  그때 알았던 것처럼 쓰는 게 된다 — 이 시스템이 룩어헤드라고 부르는 바로 그것이다.
  나중에 바뀐 값은 1b층이 접수번호별로 따로 본다. 여기서 두 번 셀 이유가 없다.

★ 하지 않는 것
  · `panel_merged.csv`를 덮어쓰지 않는다. 사람이 원문을 읽어 넣은 행이 84건 섞여 있는
    파일이다. 제안본을 옆에 놓고 **붙이는 일은 사람이 한다.**
  · 이미 패널에 있는 종목은 건드리지 않는다. 채우는 건 **통째로 빠진 종목**뿐이다.
  · 비어 있는 행을 만들지 않는다. 매출도 순이익도 없는 분기는 적지 않는다.
"""
import argparse, csv, os, sys
from collections import defaultdict

COLS = ['ticker', 'period_end', 'period_type', 'revenue', 'op_income', 'net_income',
        'eps_diluted', 'ocf', 'equity', 'provenance', 'src_detail', 'note']
# 팩트의 짧은 이름 → 패널 열
DUR = {'REV': 'revenue', 'OI': 'op_income', 'NI': 'net_income',
       'EPS': 'eps_diluted', 'OCF': 'ocf'}        # 기간형 (start~end)
INST = {'EQ': 'equity'}                            # 시점형 (end만)
Q_MIN, Q_MAX = 80, 100                             # 분기로 볼 기간 길이(일)
N_QUARTERS = 10                                    # 패널의 관행 — 대다수 종목이 10분기다

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def days(a, b):
    import datetime as dt
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def earliest(rows):
    """같은 (항목·기간)에서 **가장 먼저 접수된** 행. 접수일을 모르면 맨 뒤로 민다."""
    return min(rows, key=lambda r: ((r['filed'] or '9999-99-99'), r['accn']))


def build(facts, tickers, n_quarters=N_QUARTERS):
    by = defaultdict(list)
    for r in facts:
        if r['ticker'] in tickers:
            by[r['ticker']].append(r)

    out, skipped = [], []
    for t in sorted(tickers):
        rs = by.get(t) or []
        if not rs:
            skipped.append((t, 'SEC 팩트에 없음'))
            continue
        # 분기 후보 — 기간형 항목 중 길이가 분기 범위인 것
        dur = defaultdict(list)          # (concept, start, end) -> rows
        inst = defaultdict(list)         # (concept, end) -> rows
        for r in rs:
            if r['concept'] in DUR and r['start'] and r['end']:
                if Q_MIN <= days(r['start'], r['end']) <= Q_MAX:
                    dur[(r['concept'], r['start'], r['end'])].append(r)
            elif r['concept'] in INST and r['end'] and not r['start']:
                inst[(r['concept'], r['end'])].append(r)

        ends = sorted({k[2] for k in dur}, reverse=True)[:n_quarters]
        if not ends:
            skipped.append((t, '분기 길이 기간형 항목이 없음'))
            continue
        for end in sorted(ends):
            row = dict.fromkeys(COLS, '')
            row.update(ticker=t, period_end=end, period_type='Q',
                       provenance='SEC XBRL 자동')
            accns = set()
            for (con, st, en), rows_ in dur.items():
                if en != end or con not in DUR:
                    continue
                e = earliest(rows_)
                row[DUR[con]] = e['val']
                accns.add(e['accn'])
            for (con, en), rows_ in inst.items():
                if en != end:
                    continue
                e = earliest(rows_)
                row[INST[con]] = e['val']
                accns.add(e['accn'])
            if not (row['revenue'] or row['net_income']):
                continue                  # 빈 행은 적지 않는다
            row['src_detail'] = ' '.join(sorted(accns)[:2])
            row['note'] = 'SEC companyfacts 최초 공시값 (tools/fill_panel_from_facts.py)'
            out.append(row)
    return out, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--facts', default='ops/facts/facts.csv')
    ap.add_argument('--panel', required=True, help='현재 panel_merged.csv')
    ap.add_argument('--universe', default='ops/fundamentals/universe.csv')
    ap.add_argument('--out', required=True, help='제안본 (panel_merged.csv 아님)')
    a = ap.parse_args()
    assert os.path.basename(a.out) != 'panel_merged.csv', \
        '사람 소유 파일을 덮어쓰지 않는다 — 다른 이름으로 내보내고 사람이 붙인다.'

    facts = list(csv.DictReader(open(a.facts, encoding='utf-8-sig')))
    panel = list(csv.DictReader(open(a.panel, encoding='utf-8-sig')))
    uni = [r['ticker'] for r in csv.DictReader(open(a.universe, encoding='utf-8-sig'))]
    have = {r['ticker'] for r in panel}
    missing = sorted(set(uni) - have)
    print(f"① 유니버스 {len(uni)} · 패널 보유 {len(have)} · 재무 없는 종목 {len(missing)}")
    print(f"     {' '.join(missing)}")

    rows, skipped = build(facts, missing)
    got = sorted({r['ticker'] for r in rows})
    print(f"\n② 팩트에서 채움 — {len(got)}종목 {len(rows)}행")
    for t in got:
        n = sum(1 for r in rows if r['ticker'] == t)
        print(f"     {t:<6} {n:>2}분기  {min(r['period_end'] for r in rows if r['ticker']==t)}"
              f" ~ {max(r['period_end'] for r in rows if r['ticker']==t)}")
    for t, why in skipped:
        print(f"     · {t}: {why}")

    print("\n③ 검사")
    chk('채운 종목이 전부 유니버스 안에 있다', sorted(set(got) - set(uni)), [])
    chk('이미 패널에 있는 종목을 건드리지 않았다', sorted(set(got) & have), [])
    chk('한 종목의 같은 기간이 두 줄이 아니다',
        len({(r['ticker'], r['period_end']) for r in rows}), len(rows))
    chk('매출이나 순이익이 없는 행이 없다',
        [r['ticker'] for r in rows if not (r['revenue'] or r['net_income'])], [])
    chk('열이 패널과 같다', list(rows[0]) if rows else COLS, COLS)
    chk('기간말이 전부 ISO 날짜다',
        [r['period_end'] for r in rows if len(r['period_end']) != 10], [])
    # 최초 공시값을 썼는지 — 한 행을 팩트에서 손으로 다시 골라 대조한다
    if rows:
        s = rows[0]
        cand = [f for f in facts if f['ticker'] == s['ticker'] and f['concept'] == 'NI'
                and f['end'] == s['period_end'] and f['start']
                and Q_MIN <= days(f['start'], f['end']) <= Q_MAX]
        if cand and s['net_income']:
            chk(f"최초 공시값을 썼다 ({s['ticker']} {s['period_end']} 순이익)",
                s['net_income'], earliest(cand)['val'])
    print(f"     채운 뒤 재무 보유 종목: {len(have)} → {len(have | set(got))}")

    with open(a.out, 'w', encoding='utf-8', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=COLS); w.writeheader(); w.writerows(rows)

    print("\n" + "=" * 62)
    print(f"  OK {OK} · NG {NG}")
    print(f"  저장: {a.out}")
    print("  ⚠ **제안본**입니다. panel_merged.csv에 붙이는 일은 사람이 합니다 —")
    print("     그 파일에는 사람이 원문을 읽어 넣은 행이 84건 섞여 있습니다.")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
