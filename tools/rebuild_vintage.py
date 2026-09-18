# -*- coding: utf-8 -*-
"""vintage.csv에서 **건질 수 있는 것만** 건진다 — 리스테이트먼트 증거 보존용 (2026-09-18).

★ 무엇이 없어졌나
  1b층이 만들던 vintage.csv의 원천은 **접수번호별 원시 팩트 2,181행**이었다(살아남은 화면이
  그렇게 적어 뒀다). 그 원시 저장소는 컨테이너와 함께 사라졌고, 남아 있는
  `panel_merged.csv`는 (종목·기간·유형)마다 **한 행뿐**이라 vintage가 들어 있지 않다.
  즉 1b층은 코드를 되살려도 **입력이 없어 빈 파일을 낸다.**

★ 그런데 증거는 남았다
  살아남은 통합 대시보드가 `VINT`·`VINTALL` 배열을 **JSON 그대로 페이지 안에** 박아 놨다.
  접수번호(accn)·양식(form)·접수일(filed_date)·값(value)·종류(kind)·변경폭까지 들어 있다.
  리스테이트먼트가 걸린 (종목·항목·기간) 조합의 **전후 vintage 전부**가 그 안에 있다.
  COIN 영업현금흐름 $145.7M → $1,092.8M 같은 사례가 근거째 보존된다는 뜻이다.

★ 이 도구가 하는 일과 하지 않는 일
  · 한다 — 그 배열을 vintage.csv 모양으로 되돌려 **동결 스냅샷**으로 남긴다.
  · 하지 않는다 — 없어진 나머지 원시 팩트를 지어내지 않는다. 이 스냅샷은 **자라지 않는다.**
    새 리스테이트먼트를 잡으려면 SEC EDGAR에서 접수번호별 팩트를 다시 수집해야 하고,
    그건 공시일 레지스트리와 같은 길(GitHub Actions)로 할 수 있다 — 별도 작업이다.
  · 쓰지 않는다 — pipeline/out/vintage.csv를 직접 덮어쓰지 않는다. 사람이 앉힌다.
"""
import argparse, csv, json, re, sys

COLS = ['ticker', 'concept', 'start', 'period_end', 'seq', 'accn', 'filed_date',
        'form', 'value', 'kind', 'is_restatement', 'delta_pct']

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def grab(h, name):
    """페이지에 박힌 JS 배열 리터럴을 괄호 균형으로 잘라 읽는다."""
    i = h.find(name + ' = [')
    if i < 0:
        i = h.find(name + '=[')
    if i < 0:
        return None
    j = h.index('[', i)
    depth = 0
    for k in range(j, len(h)):
        if h[k] == '[':
            depth += 1
        elif h[k] == ']':
            depth -= 1
            if depth == 0:
                return json.loads(h[j:k + 1])
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dashboard', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    assert not a.out.endswith('/vintage.csv'), '사람이 앉힌다 — 다른 이름으로 내보낸다.'

    h = open(a.dashboard, encoding='utf-8').read()
    VINT, VALL = grab(h, 'VINT'), grab(h, 'VINTALL')
    print(f"① 화면에서 읽음 — VINT {len(VINT or [])}행 · VINTALL {len(VALL or [])}행")
    chk('두 배열을 모두 찾았다', bool(VINT) and bool(VALL), True)

    rows = sorted(VALL, key=lambda r: (r['ticker'], r['concept'], r['period_end'], int(r['seq'])))
    with open(a.out, 'w', encoding='utf-8', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=COLS)
        w.writeheader()
        w.writerows([{c: r.get(c, '') for c in COLS} for r in rows])

    keys = {(r['ticker'], r['concept'], r['period_end']) for r in rows}
    flagged = [r for r in rows if r['kind']]
    import collections
    kinds = collections.Counter(r['kind'] for r in flagged)
    print(f"\n② 스냅샷 — {len(rows)}행 · (종목·항목·기간) {len(keys)}조합 · 종류가 붙은 행 {len(flagged)}")
    print("     종류:", dict(kinds))
    print("     종목:", ' '.join(sorted({r['ticker'] for r in rows})))

    chk('VINT(종류 있는 행)이 전부 스냅샷 안에 있다',
        sorted((r['ticker'], r['concept'], r['period_end'], r['seq']) for r in VINT),
        sorted((r['ticker'], r['concept'], r['period_end'], r['seq']) for r in flagged))
    chk('모든 조합에 seq 0(최초 공시)이 있다',
        sorted(k for k in keys if not any(r for r in rows
               if (r['ticker'], r['concept'], r['period_end']) == k and int(r['seq']) == 0)), [])
    chk('접수번호가 빠진 행이 없다', [r['ticker'] for r in rows if not r['accn']], [])
    chk('값이 숫자가 아닌 행이 없다',
        [r['ticker'] for r in rows if not re.fullmatch(r'-?\d+(\.\d+)?', str(r['value']))], [])

    print("\n" + "=" * 60)
    print(f"  OK {OK} · NG {NG}")
    print(f"  저장: {a.out}")
    print("  ⚠ 동결 스냅샷입니다 — 원시 팩트 저장소(약 2,181행)가 없어져 **자라지 않습니다.**")
    print("     새 리스테이트먼트를 잡으려면 SEC 접수번호별 팩트를 다시 수집해야 합니다.")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
