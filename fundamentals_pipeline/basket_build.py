# -*- coding: utf-8 -*-
"""바구니 — 종목이 어느 묶음에 속하는가. **계산이 아니라 사람이 정한 목록을 이어받는다.**

★ 2026-09-18 복원본 — 원본은 컨테이너 초기화로 유실됐다
  원본은 `baskets.csv`를 읽고 다시 쓰는 구조였다(layer_graph). 즉 이 층은 배정을 만들지
  않고 **있던 배정을 이어받아 유니버스 변화에 맞춰 다시 내놓는다.** 그 목록 자체가
  컨테이너와 함께 사라졌고, 사용자가 내보내 둔 두 파일에서 되읽어 `baskets_seed.csv`로
  레포에 앉혔다(tools/rebuild_baskets.py 참고). 씨앗을 레포에 두는 것이 이번 사고의 교훈이다.

★ 원본과 **일부러 다르게** 한 곳 — 사람 소유 파일을 쓰지 않는다
  layer_graph는 이 층이 `watchlist_priceonly.csv`를 쓰기도 한다고 적어 뒀다. 그 파일은
  기준가·목표주가·메모까지 사람이 손으로 적어 넣는 관심종목 대장이고, 「자동화가 건드리지
  않는다」로 못 박힌 목록에 들어 있다. 복원본은 **읽기만 한다.** 가격전용 종목의 바구니가
  비어 있으면 고쳐 넣지 않고 화면에 이름을 띄운다 — 채우는 것은 사람이다.
  (원본이 정말 그 파일을 고쳤는지, 아니면 정적 분석이 같은 이름을 잘못 물었는지는 확인할
   길이 없다. 확인 못 하는 쪽으로는 쓰지 않는 게 맞다.)

★ 배정이 없는 종목을 만나면
  지어내지 않는다. 새로 편입된 종목은 **NG로 뜬다** — 바구니는 사람이 정하는 값이라
  그게 맞는 신호다. 조용히 빈칸으로 흘려보내면 시트에서 바구니 없는 행이 되고,
  그때는 왜 비었는지 아무도 모른다.
"""
import csv, os, sys

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
CUR = f'{OUT}/baskets.csv'                    # 지난 회차 산출물 (있으면 이것이 우선)
SEED = f'{BASE}/baskets_seed.csv'             # 레포에 둔 씨앗 (컨테이너가 비어도 남는다)
UNI = f'{OUT}/universe.csv'
# 사람 소유 대장. 정본이 없으면 내보내기본을 읽는다 — 어느 쪽을 읽었는지 화면에 적는다.
PO_CANDIDATES = [f'{BASE}/watchlist_priceonly.csv', f'{BASE}/watchlist_priceonly_export.csv']

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


# ═════════════════════════════ 1. 이어받을 배정
src = CUR if os.path.exists(CUR) else SEED
if not os.path.exists(src):
    raise SystemExit(f'배정 목록이 없습니다 — {CUR} 도 {SEED} 도 없습니다. '
                     f'tools/rebuild_baskets.py로 씨앗을 먼저 만드십시오.')
PREV = {r['ticker']: r for r in csv.DictReader(open(src, encoding='utf-8-sig'))}
print(f"① 이어받기 — {os.path.basename(src)}에서 {len(PREV)}종목")

U = [r['ticker'] for r in csv.DictReader(open(UNI, encoding='utf-8-sig'))]
po_path = next((p for p in PO_CANDIDATES if os.path.exists(p)), None)
PO = ([r['ticker'] for r in csv.DictReader(open(po_path, encoding='utf-8-sig'))]
      if po_path else [])
print(f"     유니버스 {len(U)}종목 · 가격전용 {len(PO)}종목"
      + (f" ({os.path.basename(po_path)})" if po_path else " (대장 없음)"))
chk("가격전용 대장을 읽었다", bool(po_path), True)
chk("유니버스와 가격전용이 겹치지 않는다", sorted(set(U) & set(PO)), [])


# ═════════════════════════════ 2. 배정 이어붙이기 — 만들지 않는다
rows, missing = [], []
for t, grp in [(t, 'sec') for t in U] + [(t, 'priceonly') for t in PO]:
    p = PREV.get(t)
    if not p or not (p.get('basket') or '').strip():
        missing.append((t, grp))
        continue
    rows.append(dict(ticker=t, basket=p['basket'].strip(),
                     basket_name=(p.get('basket_name') or '').strip(), group=grp))
gone = sorted(set(PREV) - set(U) - set(PO))

print(f"\n② 배정 — {len(rows)}종목")
from collections import Counter
dist = Counter(r['basket'] for r in rows)
for c in sorted(dist):
    nm = next(r['basket_name'] for r in rows if r['basket'] == c)
    print(f"     {c} {nm:<22} {dist[c]:>3}종목")
if gone:
    print(f"     · 목록에는 있으나 지금 유니버스·관심종목에 없는 종목 {len(gone)}: {' '.join(gone)}")
if missing:
    print(f"     · 배정이 없는 종목 {len(missing)}: "
          + ' '.join(f'{t}({g})' for t, g in missing))
    print("       바구니는 사람이 정하는 값입니다 — baskets_seed.csv에 한 줄 적어 주십시오.")

chk("배정이 없는 종목이 없다 (새 종목이면 사람이 바구니를 정해야 한다)",
    sorted(t for t, _ in missing), [])
chk("배정에 이름이 붙어 있다", sorted(r['ticker'] for r in rows if not r['basket_name']), [])
chk("한 종목이 두 줄이 아니다", len({r['ticker'] for r in rows}), len(rows))
chk("코드 하나에 이름 하나다 (목록이 갈라지지 않았다)",
    sorted(c for c in dist if len({r['basket_name'] for r in rows if r['basket'] == c}) > 1), [])


# ═════════════════════════════ 3. 저장 — baskets.csv **하나만** 쓴다
with open(CUR, 'w', encoding='utf-8', newline='') as fo:
    w = csv.DictWriter(fo, fieldnames=['ticker', 'basket', 'basket_name', 'group'])
    w.writeheader(); w.writerows(rows)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 바구니 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {CUR}  (watchlist_priceonly.csv는 읽기만 했습니다 — 사람 소유)")
sys.exit(1 if NG else 0)
