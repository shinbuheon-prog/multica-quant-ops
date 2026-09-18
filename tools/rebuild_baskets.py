# -*- coding: utf-8 -*-
"""baskets.csv **씨앗**을 살아남은 내보내기에서 되찾는다 (2026-09-18).

★ 왜 씨앗인가
  `basket_build.py`는 baskets.csv를 **읽고 다시 쓴다** — 즉 바구니 배정은 계산이 아니라
  **사람이 정해 두고 층이 이어받는 목록**이다. 그 목록이 컨테이너와 함께 사라졌다.
  다시 계산해 낼 수 있는 값이 아니므로, 사용자가 이미 내보내 둔 두 파일에서 되읽는다.
      · sheet_export.csv          → SEC 채점 69종목의 「바구니」(이름)
      · watchlist_priceonly_export.csv → 가격전용 16종목의 basket(코드)·basket_name(이름)
  이번 사고의 교훈대로 씨앗은 **레포에 둔다.** 컨테이너에만 사는 목록은 또 사라진다.

★ 코드↔이름 대응을 어떻게 확정했나 (지어낸 것이 아니다)
  · 가격전용 내보내기가 (B1, 테크·소프트웨어·반도체) · (B2, 항공우주·방위·산업재) ·
    (B6, 국내) 세 쌍을 값으로 갖고 있다.
  · 온톨로지.md가 `B3_금융·인프라` · `B5_헬스케어·바이오·정밀계측`을 폴더 이름 형태로 적어 뒀다.
  · 남은 이름 하나(전력·에너지)가 남은 코드 하나(B4)에 대응한다.
  · 검산: layer_graph의 basket_build 라벨이 75종목 시점 분포를 적어 뒀다
    (B1 17 · B2 13 · B3 15 · B4 10 · B5 14 · B6 6). 지금 85종목 분포와 각 바구니가
    늘어난 방향이 어긋나지 않는지 아래에서 확인한다.

★ 이 도구가 하지 않는 것
  · 배정을 만들지 않는다. 두 내보내기에 없는 종목은 빈칸으로 남기고 목록으로 보고한다.
  · watchlist_priceonly.csv를 건드리지 않는다 (사람 소유).
"""
import argparse, csv, sys
from collections import Counter

NAME_TO_CODE = {
    '테크·소프트웨어·반도체': 'B1',
    '항공우주·방위·산업재': 'B2',
    '금융·인프라': 'B3',
    '전력·에너지': 'B4',
    '헬스케어·바이오·정밀계측': 'B5',
    '국내': 'B6',
}
# layer_graph의 basket_build 라벨(75종목 시점)
BASELINE_75 = {'B1': 17, 'B2': 13, 'B3': 15, 'B4': 10, 'B5': 14, 'B6': 6}

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sheet', required=True)
    ap.add_argument('--priceonly', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()

    sec = list(csv.DictReader(open(a.sheet, encoding='utf-8-sig')))
    po = list(csv.DictReader(open(a.priceonly, encoding='utf-8-sig')))
    print(f"① SEC 채점 {len(sec)}종목 · 가격전용 {len(po)}종목")

    rows, unknown = [], []
    for r in sec:
        nm = (r['바구니'] or '').strip()
        code = NAME_TO_CODE.get(nm, '')
        if nm and not code:
            unknown.append((r['티커'], nm))
        rows.append(dict(ticker=r['티커'], basket=code, basket_name=nm,
                         group='sec', source='sheet_export.csv'))
    for r in po:
        rows.append(dict(ticker=r['ticker'], basket=(r.get('basket') or '').strip(),
                         basket_name=(r.get('basket_name') or '').strip(),
                         group='priceonly', source='watchlist_priceonly_export.csv'))

    with open(a.out, 'w', encoding='utf-8', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=['ticker', 'basket', 'basket_name', 'group', 'source'])
        w.writeheader(); w.writerows(rows)

    print("\n② 검사")
    chk('행 수 = SEC + 가격전용', len(rows), len(sec) + len(po))
    chk('티커가 중복되지 않는다', len({r['ticker'] for r in rows}), len(rows))
    chk('모르는 바구니 이름이 없다 (대응표가 실제로 전부를 덮는다)', unknown, [])
    chk('배정이 빈 종목이 없다', sorted(r['ticker'] for r in rows if not r['basket']), [])
    # 가격전용 내보내기가 가진 (코드, 이름) 쌍이 대응표와 어긋나지 않는지 — 값으로 확인한다
    _pairs = {(r['basket'], r['basket_name']) for r in rows if r['group'] == 'priceonly'}
    chk('가격전용 파일의 코드·이름 쌍이 대응표와 같다',
        sorted(p for p in _pairs if NAME_TO_CODE.get(p[1]) != p[0]), [])

    dist = Counter(r['basket'] for r in rows)
    print(f"\n③ 바구니 분포 (지금 {len(rows)}종목)")
    for c in sorted(dist):
        nm = next(r['basket_name'] for r in rows if r['basket'] == c)
        print(f"     {c} {nm:<22} {dist[c]:>3}종목  (75종목 시점 {BASELINE_75.get(c, '?')})")
    chk('바구니가 6개다', sorted(dist), sorted(BASELINE_75))
    # 종목은 늘기만 했으므로 어느 바구니도 75종목 시점보다 줄지 않아야 한다.
    # 줄었다면 대응표가 틀렸거나 종목이 빠진 것이다 — 어느 쪽이든 사람이 봐야 한다.
    chk('75종목 시점보다 줄어든 바구니가 없다',
        sorted(c for c in BASELINE_75 if dist.get(c, 0) < BASELINE_75[c]), [])

    print("\n" + "=" * 60)
    print(f"  OK {OK} · NG {NG}")
    print(f"  저장: {a.out}")
    print("  ⚠ 바구니 배정은 사람이 정한 값입니다 — 이 파일은 되읽은 것이고, 바꾸는 것은 사람입니다.")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
