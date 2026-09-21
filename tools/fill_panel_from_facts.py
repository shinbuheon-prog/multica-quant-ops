# -*- coding: utf-8 -*-
"""재무 패널에 빠진 종목을 SEC 팩트에서 **제안본으로** 채운다 (2026-09-18).

★ 왜 필요한가
  `panel_merged.csv`가 59종목뿐인데 유니버스는 69종목이다. 빠진 10종목
  (ABT·AVGO·CCJ·ENPH·MP·NTSK·PATH·SOFI·TENB·XOM)은 재무가 통째로 없어서
  TTM·밸류·퀄리티·성장 팩터가 전부 빈칸이고, 그 여파가 여러 층의 검사로 새어 나온다
  (build_ops 「종목 69개」가 59로, 군집 A가 13에서 11로, 수기 판독 집계가 179에서 103으로).
  상수를 실측값에 맞춰 낮추면 검사는 초록이 되지만 **구멍은 그대로 남는다.**

  그런데 `ops/facts/facts.csv`(SEC companyfacts)에 그중 9종목이 이미 들어 있다.
  즉 채울 수 있다 — 지어내는 게 아니라 SEC 원본에서 옮기는 것이다.

★ 어느 값을 쓰는가 — **최초 공시값**이다
  한 분기에 여러 접수번호가 있으면 **가장 먼저 접수된 것**의 값을 쓴다. 나중에 고쳐진 값을
  쓰면서 1층이 붙이는 known_date(=최초 접수일)를 그대로 두면, 그때는 알 수 없던 숫자를
  그때 알았던 것처럼 쓰는 게 된다 — 이 시스템이 룩어헤드라고 부르는 바로 그것이다.
  나중에 바뀐 값은 1b층이 접수번호별로 따로 본다. 여기서 두 번 셀 이유가 없다.

★ 어느 기간을 쓰는가 — **공시일이 있는 기간만** (2026-09-18 2판에서 추가)
  companyfacts에는 상장 전 등록신고서(S-1 등)에 실린 분기까지 들어 있다. 그런데 그 분기는
  EDGAR 정기보고서가 없어 **접수일이 없고**, 접수일이 없으면 1층이 known_date를 못 붙이므로
  시점 기준 층에서 **영영 보이지 않는다.**
    · NTSK(2026 상장)는 팩트에 10분기가 있지만 정기보고서는 4건뿐이다.
    · 그 5개 분기를 패널에 적어 두면 「아직 못 본 값」과 「없는 값」이 패널 안에서 구분되지 않는다.
      2층의 「8분기 미만인 종목은 부족분이 전부 레지스트리 줄 수로 설명된다」 검사가
      실제로 여기서 깨졌다 — 검사가 옳았다.
  볼 수 없는 값은 데이터가 아니라 잡음이다. 그래서 **레지스트리에 접수일이 있는 기간만 쓴다.**
  뺀 기간은 조용히 버리지 않고 종목별로 세어 화면에 남긴다 — 레지스트리가 채워지면 돌아온다.

★ 하지 않는 것
  · `panel_merged.csv`를 덮어쓰지 않는다. 사람이 원문을 읽어 넣은 행이 84건 섞여 있는
    파일이다. 제안본을 옆에 놓고 **붙이는 일은 사람이 한다.**
  · 이미 패널에 있는 종목은 건드리지 않는다. 채우는 건 **통째로 빠진 종목**뿐이다.
  · 비어 있는 행을 만들지 않는다. 매출도 순이익도 없는 분기는 적지 않는다.
  · 레지스트리가 없으면 **그냥 돌지 않는다.** 없는 채로 전부 채우면 위의 구분이 사라지는데,
    그건 오류가 아니라 침묵이라 더 위험하다.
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


def read_registry(path):
    """공시일 레지스트리 → {티커: {결산일}}. 이 집합 밖의 기간은 쓰지 않는다."""
    reg = defaultdict(set)
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        p = line.split('|')
        if len(p) >= 3 and p[2]:
            reg[p[0]].add(p[2])
    return reg


def build(facts, tickers, reg, n_quarters=N_QUARTERS):
    by = defaultdict(list)
    for r in facts:
        if r['ticker'] in tickers:
            by[r['ticker']].append(r)

    out, skipped, dropped = [], [], defaultdict(list)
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

        all_ends = sorted({k[2] for k in dur}, reverse=True)
        # ★ 공시일이 없는 기간은 쓰지 않는다 (위 설명 참고)
        known = reg.get(t, set())
        usable = [e for e in all_ends if e in known]
        dropped[t] = [e for e in all_ends[:n_quarters] if e not in known]
        ends = usable[:n_quarters]
        if not ends:
            why = ('분기 길이 기간형 항목이 없음' if not all_ends
                   else f'분기는 {len(all_ends)}개 있으나 공시일이 있는 기간이 없음')
            skipped.append((t, why))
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
    return out, skipped, dropped


def self_test():
    print("자체검사 — 공시일이 없는 기간을 쓰지 않는가\n")
    import tempfile
    facts = []
    def f(t, con, s, e, val, accn, filed):
        facts.append(dict(ticker=t, concept=con, start=s, end=e, val=val,
                          accn=accn, filed=filed, tag='X', form='10-Q'))
    # A: 두 분기 다 공시일 있음 / B: 한 분기만 있음
    f('A', 'REV', '2026-01-01', '2026-03-31', '100', 'a1', '2026-05-01')
    f('A', 'REV', '2026-04-01', '2026-06-30', '110', 'a2', '2026-08-01')
    f('B', 'REV', '2024-01-01', '2024-03-31', '10', 'b0', '')          # 상장 전 — 접수일 없음
    f('B', 'REV', '2026-04-01', '2026-06-30', '90', 'b1', '2026-08-01')
    reg = {'A': {'2026-03-31', '2026-06-30'}, 'B': {'2026-06-30'}}
    rows, skipped, dropped = build(facts, {'A', 'B'}, reg)
    chk('공시일이 있는 기간만 쓴다',
        sorted((r['ticker'], r['period_end']) for r in rows),
        [('A', '2026-03-31'), ('A', '2026-06-30'), ('B', '2026-06-30')])
    chk('뺀 기간을 조용히 버리지 않고 센다', dropped['B'], ['2024-03-31'])
    chk('멀쩡한 종목은 아무것도 빼지 않는다', dropped['A'], [])
    # 레지스트리가 비면 그 종목은 통째로 빠지고 사유가 남는다
    rows2, skipped2, _ = build(facts, {'B'}, {'B': set()})
    chk('공시일이 하나도 없으면 쓰지 않고 사유를 남긴다',
        [s[0] for s in skipped2], ['B'])
    chk('그 사유가 「분기가 없다」가 아니다 (원인을 섞지 않는다)',
        '공시일' in skipped2[0][1], True)
    # 최초 공시값
    facts.append(dict(ticker='A', concept='REV', start='2026-04-01', end='2026-06-30',
                      val='999', accn='a9', filed='2026-11-01', tag='X', form='10-Q/A'))
    rows3, _, _ = build(facts, {'A'}, reg)
    chk('나중에 고쳐진 값이 아니라 최초 공시값을 쓴다',
        [r['revenue'] for r in rows3 if r['period_end'] == '2026-06-30'], ['110'])
    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--facts', default='ops/facts/facts.csv')
    ap.add_argument('--panel', help='현재 panel_merged.csv')
    ap.add_argument('--universe', default='ops/fundamentals/universe.csv')
    ap.add_argument('--filings', default='ops/filings/filings.txt',
                    help='공시일 레지스트리 — 이 안에 있는 기간만 쓴다')
    ap.add_argument('--out', help='제안본 (panel_merged.csv 아님)')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not (a.panel and a.out):
        ap.error('--panel 과 --out 이 필요합니다 (또는 --self-test)')
    assert os.path.basename(a.out) != 'panel_merged.csv', \
        '사람 소유 파일을 덮어쓰지 않는다 — 다른 이름으로 내보내고 사람이 붙인다.'
    if not os.path.exists(a.filings):
        print(f"  ⚠ 공시일 레지스트리가 없습니다: {a.filings}")
        print("     없는 채로 채우면 「아직 못 본 값」과 「없는 값」이 패널에서 구분되지 않습니다.")
        print("     Collect filing dates 워크플로를 먼저 돌리십시오. 여기서 멈춥니다.")
        return 2

    facts = list(csv.DictReader(open(a.facts, encoding='utf-8-sig')))
    panel = list(csv.DictReader(open(a.panel, encoding='utf-8-sig')))
    uni = [r['ticker'] for r in csv.DictReader(open(a.universe, encoding='utf-8-sig'))]
    reg = read_registry(a.filings)
    have = {r['ticker'] for r in panel}
    missing = sorted(set(uni) - have)
    print(f"① 유니버스 {len(uni)} · 패널 보유 {len(have)} · 재무 없는 종목 {len(missing)}")
    print(f"     {' '.join(missing)}")
    print(f"     공시일 레지스트리 {sum(len(v) for v in reg.values())}개 기간 / {len(reg)}종목")

    rows, skipped, dropped = build(facts, missing, reg)
    got = sorted({r['ticker'] for r in rows})
    print(f"\n② 팩트에서 채움 — {len(got)}종목 {len(rows)}행")
    for t in got:
        n = sum(1 for r in rows if r['ticker'] == t)
        d = len(dropped.get(t) or [])
        print(f"     {t:<6} {n:>2}분기  {min(r['period_end'] for r in rows if r['ticker']==t)}"
              f" ~ {max(r['period_end'] for r in rows if r['ticker']==t)}"
              + (f"   (공시일 없어 뺀 분기 {d}개: {' '.join(dropped[t][:3])})" if d else ""))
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
    # ★ 2판의 핵심 — 쓴 기간이 전부 레지스트리 안에 있다
    chk('쓴 기간은 전부 공시일 레지스트리에 있다 (시점 기준 층이 볼 수 있는 값만 적었다)',
        sorted({(r['ticker'], r['period_end']) for r in rows
                if r['period_end'] not in reg.get(r['ticker'], set())}), [])
    _drop = {t: v for t, v in dropped.items() if v}
    if _drop:
        print(f"     공시일이 없어 뺀 분기: " +
              ' · '.join(f'{t} {len(v)}개' for t, v in sorted(_drop.items())))
        print("       레지스트리가 채워지면 다음 실행에서 저절로 돌아옵니다.")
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
