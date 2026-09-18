# -*- coding: utf-8 -*-
"""2b층 — 팩터 **패널**(기준일 시계열). IC·백테스트가 성립하려면 이 층이 먼저 있어야 한다.

★ 2026-09-18 복원본 — 원본은 컨테이너 초기화로 유실됐다
  지어낸 것과 역산한 것을 섞지 않으려고, 이 머리말에 **무엇을 무엇으로 되찾았는지** 적는다.

━━ 왜 이 층이 있나 ━━
  2층 `factors.csv`는 **기준일이 하나**다. IC(정보계수)는 「기준일 t의 팩터 순위와
  t→t+h 수익률 순위의 스피어만 상관」이라 기준일마다 하나씩 나온다 — 기준일이 하나면
  계산 자체가 성립하지 않는다. 그래서 같은 계산을 과거 기준일마다 다시 해 패널로 쌓는다.

━━ 되찾은 근거 (살아남은 산출물·코드가 증언한 것) ━━
  · 격자 간격 5거래일 · 기준일 201개 · 2022-09-09~2026-09-04 · 패널 6,179행 · 팩터 12종
    → 통합 대시보드 「퀀트 기반」 7절에 그대로 적혀 있다. 달력 1005거래일을 **뒤에서**
      5칸씩 세면 201개가 나오고 첫 기준일이 달력 5번째 날이 된다 — factorlib의 자체
      검사가 이 산술을 그대로 재현한다.
  · 얇은/넓은 구간 경계 2024-09-13 → 같은 절 "얇은 구간(2024-09-13 이전)".
    ★ 다만 **그 날짜를 만들어 낸 규칙 자체는 어느 코드에도 남아 있지 않다.** 아래
      THIN_RULE에 지금 쓰는 규칙을 글로 적고 그 결과 날짜를 산출물에 기록한다.
      손으로 2024-09-13을 박지 않는다 — 데이터가 바뀌면 거짓말이 되는 종류의 상수다.
  · 선행수익률 3종(5·21·63거래일)과 파일 분리 → `verify_pipeline.py` ④b가 "선행수익률 열이
    팩터 패널에 없다(파일이 분리돼 있다)"를 검사한다. 미래는 팩터 옆에 두지 않는다.
  · 계산 전부는 `factorlib.py`에 있다 → 2층이 "임계값만 2b층과 공유한다. 계산은 여기서
    독립적으로 한 번 더 한다"고 적어 뒀다. ⑤절이 그 두 구현을 오늘 기준일에서 맞댄다.

━━ 이 층이 **하지 않는** 것 ━━
  · 생존편향을 제거하지 않는다. 69종목은 전부 2026-08~09에 감시를 시작했는데 패널은
    2020년대 초까지 거슬러 간다. 그 구간은 「살아남을 것을 이미 알고 고른 목록」이다.
    이 층은 그 사실을 `panel_meta.json['contamination']`에 적어 **드러내기만** 한다.
    감시 시작일로 잘라내면 패널이 사실상 비어 IC를 아예 못 낸다 — 못 내는 것과
    오염된 것을 바꾸는 선택이고, 어느 쪽이 옳은지 이 층이 판정하지 않는다.
  · 값을 채우지 않는다. 이력이 모자라 모멘텀이 안 나오면 빈칸이다. 빈 값이 지어낸 값보다 낫다.
"""
import csv, json, os, statistics, sys
import datetime as dt
from collections import defaultdict

import factorlib as F

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'

STEP = 5                       # 격자 간격(거래일). 7층이 H == STEP을 전제로 돈다.
HORIZONS = (5, 21, 63)         # 선행수익률 기간(거래일)
THIN_THRESHOLD = 0.5           # 아래 THIN_RULE 참고
THIN_RULE = ('최대 횡단면의 50% 이상이 그 기준일부터 패널 끝까지 유지되는 첫 기준일. '
             '한 번 넓어졌다가 다시 얇아지는 구간을 「넓은 구간」에 넣지 않으려고 '
             '「그 뒤로 계속」을 조건에 넣었다. ★ 원본 규칙은 유실됐다 — 이 규칙은 '
             '살아남은 산출물의 경계(2024-09-13)를 설명하려고 다시 세운 것이고, '
             '그 날짜를 손으로 박지 않고 매 실행 데이터에서 다시 계산한다.')

OK = NG = 0
def chk(name, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        good = abs(a - b) <= tol; d = f"  (계산 {a} vs 기대 {b}, 허용 {tol})"
    else:
        good = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if good else "  NG ") + name + ("" if good else d))
    OK += good; NG += (not good)

def num(v):
    """숫자를 **왕복 가능한 정밀도**로 쓴다.

    ★ verify_pipeline ④b는 패널의 price를 prices.csv에서 다시 읽어 1e-9로 대조하고
      선행수익률은 1e-7로 대조한다. %.6f로 반올림해 저장하면 그 검사가 깨진다 —
      반올림은 「계산이 틀렸다」와 구분이 안 되는 오차를 만든다."""
    return '' if v is None else repr(float(v))

def num6(v):
    return '' if v is None else f'{float(v):.6f}'


# ═════════════════════════════ 1. 적재
UNI = list(csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig')))
SECTOR = {r['ticker']: r['sector'] for r in UNI}
WATCH = {r['ticker']: r['watch_added'] for r in UNI}
UMETA = json.load(open(f'{OUT}/universe_meta.json', encoding='utf-8'))
ASOF = UMETA['generated']                       # 기준일의 단일 출처는 0층이다

PX = F.load_prices(f'{OUT}/prices.csv')
PIT = F.load_pit(f'{OUT}/panel_pit.csv')
CAL = F.trading_calendar(PX)
GRID = F.asof_grid(CAL, STEP)

print(f"① 적재 — 유니버스 {len(SECTOR)}종목 · 가격 보유 {len(PX)}종목 · 거래일 {len(CAL)}일")
print(f"     달력 {CAL[0]} ~ {CAL[-1]} · 격자 {STEP}거래일 → 기준일 {len(GRID)}개 "
      f"({GRID[0]} ~ {GRID[-1]})")
chk("격자의 마지막이 달력의 마지막 날이다 (뒤에서 센다)", GRID[-1], CAL[-1])
chk("패널이 기준일 여러 개를 갖는다 (IC의 전제)", len(GRID) > 50, True)
chk("가격 보유 종목이 전부 유니버스 안에 있다", sorted(set(PX) - set(SECTOR)), [])


# ═════════════════════════════ 2. 기준일마다 횡단면을 다시 계산
rows, fwd_rows = [], []
counts = []
for a in GRID:
    raw = F.raw_factors(a, PX, PIT, SECTOR)
    counts.append((a, len(raw)))
    if not raw:
        continue
    Z, ZN = F.normalize(raw, SECTOR)
    for t in sorted(raw):
        d = raw[t]
        r = dict(ticker=t, asof=a, sector=SECTOR[t],
                 price=num(d['price']), price_date=d['price_date'],
                 n_visible_q=d['n_visible_q'])
        for k in ('shares', 'mcap', 'ttm_rev', 'ttm_ni', 'equity'):
            r[k] = num6(d[k])
        for k in F.PANEL_FACTORS:
            r[k] = num6(d[k])
            r[f'z_{k}'] = num6(Z[k][t])
            r[f'zn_{k}'] = num6(ZN[k][t])
        rows.append(r)
        ds, cl = PX[t]
        i = F.price_view(ds, cl, a)['i']
        fr = dict(asof=a, ticker=t)
        for h in HORIZONS:
            fr[f'fwd_{h}d'] = num(F.fwd_return(cl, i, h))
        fwd_rows.append(fr)

_n = [n for _, n in counts]
print(f"\n② 패널 — {len(rows)}행 (기준일 {len({r['asof'] for r in rows})}개 × 종목)")
print(f"     횡단면 크기: 최소 {min(_n)} · 중앙값 {statistics.median(_n):.0f} · 최대 {max(_n)}")
chk("패널과 선행수익률이 1:1", len(fwd_rows), len(rows))
chk("(기준일, 종목)이 중복되지 않는다",
    len({(r['asof'], r['ticker']) for r in rows}), len(rows))

# ★ 2026-09-18 — 결함 대장 「panel-ragged-edge」(2026-09-06)가 **이 파일에 COVER_MIN이 있어야
#   한다**고 지목해 두었는데 복원본에 없었다. 9l층이 「대장이 지목했으나 코드에 없다」로
#   잡아 줬다 — 대장이 제 일을 한 것이고, 여기 다시 넣는 게 맞는 대응이다.
#   원래 사고: 격자의 마지막을 달력 마지막 날로 잡았는데 그날은 소수 종목만 값이 있는
#   들쭉날쭉한 끝단이었다. 가격 조회가 앞의 값을 채워 주는 바람에(forward fill) 커버리지를
#   재면 늘 100%로 보였고, 채워진 값과 실제 관측을 구분하지 않아 안 잡혔다.
#   지금은 `price_view`가 PRICE_STALE_DAYS(7일)보다 묵은 종가를 「그 시점에 없던 종목」으로
#   빼므로 채워지지 않는다. 그래도 **채워지지 않는다는 사실 자체를 검사로 묶어 둔다** —
#   그 규칙이 언젠가 느슨해지면 조용히 넘어가는 대신 여기서 깨진다.
COVER_MIN = 0.5          # 최대 횡단면 대비 이 아래면 「들쭉날쭉한 끝단」으로 본다
_cover_floor = max(_n) * COVER_MIN
_ragged = [(a, n) for a, n in counts if 0 < n < _cover_floor]
print(f"     COVER_MIN {COVER_MIN:.0%}(={_cover_floor:.0f}종목) 미만 기준일 {len(_ragged)}개"
      + (f" — {' · '.join(f'{a}({n})' for a, n in _ragged[:5])}" if _ragged else ""))
chk(f"횡단면이 최대의 {COVER_MIN:.0%}에 못 미치는 기준일이 없다 (들쭉날쭉한 끝단)", _ragged, [])
chk("격자의 마지막 기준일도 들쭉날쭉하지 않다 (사고가 났던 바로 그 자리)",
    counts[-1][1] >= _cover_floor, True)


# ═════════════════════════════ 3. 얇은 구간 / 넓은 구간 경계
have = [(a, n) for a, n in counts if n > 0]
thr = max(n for _, n in have) * THIN_THRESHOLD
i = len(have) - 1
while i >= 0 and have[i][1] >= thr:
    i -= 1
THIN_BREAK = have[i + 1][0] if i + 1 < len(have) else have[-1][0]
WIDE = [a for a, n in have if a >= THIN_BREAK]
print(f"\n③ 구간 — 경계 {THIN_BREAK} (최대 횡단면 {max(_n)}의 {THIN_THRESHOLD:.0%} = "
      f"{thr:.0f}종목 이상이 끝까지 유지되는 첫 기준일)")
print(f"     얇은 구간 {len(have) - len(WIDE)}개 · 넓은 구간 {len(WIDE)}개")
chk("경계가 격자 위의 날짜다", THIN_BREAK in set(GRID), True)
chk("넓은 구간의 횡단면이 전부 기준 이상",
    [a for a, n in have if a >= THIN_BREAK and n < thr], [])
chk("넓은 구간이 비어 있지 않다", len(WIDE) > 0, True)


# ═════════════════════════════ 4. 룩어헤드를 스스로 뒤진다 (verify ④b와 같은 검사)
print("\n④ 룩어헤드 — 원천에서 직접 뒤진다")
PITQ = defaultdict(list)
for r in csv.DictReader(open(f'{OUT}/panel_pit.csv', encoding='utf-8-sig')):
    if r['known_date'] and r['period_type'] == 'Q':
        PITQ[r['ticker']].append(r['known_date'])
badq = [(r['ticker'], r['asof']) for r in rows
        if int(r['n_visible_q']) != sum(1 for k in PITQ[r['ticker']] if k <= r['asof'])]
chk("가시 분기 수를 1층에서 다시 세어도 같다 (룩어헤드 0건)", badq, [])

PX2 = defaultdict(dict)
for r in csv.DictReader(open(f'{OUT}/prices.csv', encoding='utf-8-sig')):
    PX2[r['ticker']][r['date']] = float(r['adjclose'])
badp = []
for r in rows[::37]:
    s = PX2[r['ticker']]
    prior = [d for d in s if d <= r['asof']]
    if not prior or abs(s[max(prior)] - float(r['price'])) > 1e-9:
        badp.append((r['ticker'], r['asof']))
chk("패널 가격 = 기준일 이하 마지막 종가 (표본 재계산)", badp, [])

badf = []
for r in rows[::53]:
    fr = next(x for x in fwd_rows if x['asof'] == r['asof'] and x['ticker'] == r['ticker'])
    s = PX2[r['ticker']]; ds = sorted(s)
    i = max(j for j, d in enumerate(ds) if d <= r['asof'])
    exp = (s[ds[i + 21]] / s[ds[i]] - 1) if i + 21 < len(ds) else None
    got = float(fr['fwd_21d']) if str(fr['fwd_21d']).strip() else None
    if (exp is None) != (got is None) or (exp is not None and abs(exp - got) > 1e-7):
        badf.append((r['ticker'], r['asof'], exp, got))
chk("21일 선행수익률 재계산 (표본)", badf, [])
chk("선행수익률 열이 팩터 패널에 없다 (파일이 분리돼 있다)",
    [c for c in rows[0] if c.startswith('fwd_')], [])
chk("선행수익률은 별도 파일에만 있다",
    sorted(c for c in fwd_rows[0] if c.startswith('fwd_')), ['fwd_21d', 'fwd_5d', 'fwd_63d'])
_future = [r for r in rows if r['price_date'] > r['asof']]
chk("패널의 가격 날짜가 기준일을 넘지 않는다", _future, [])


# ═════════════════════════════ 5. 교차검증 — 2층과 같은 날을 두 구현이 따로 계산한다
print("\n⑤ 교차검증 — 2층 factors.csv와 같은 날을 두 구현이 따로 계산한다")
CUR = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/factors.csv', encoding='utf-8-sig'))}
# ★ 2층의 기준일(ASOF)은 **오늘**이고 격자의 마지막 기준일은 **마지막 거래일**이다.
#   오늘이 휴장일이거나 장 마감 전이면 둘이 다르다 — 예전 산출물도 그랬다(기준일 마지막
#   2026-09-04, 대시보드 생성 2026-09-08). 격자에 오늘을 억지로 끼워 넣지 않는다.
#   대신 **그 사이에 새로 공시된 것이 없다는 것을 먼저 증명하고** 맞댄다. 새 공시가 있으면
#   두 구현은 정당하게 달라지므로, 그때는 차이를 감추지 않고 그 사실을 화면에 남긴다.
LAST = GRID[-1]
_between = sorted({(r['ticker'], r['known_date']) for r in csv.DictReader(
    open(f'{OUT}/panel_pit.csv', encoding='utf-8-sig'))
    if r['known_date'] and LAST < r['known_date'] <= ASOF})
print(f"     2층 기준일 {ASOF} · 격자 마지막 기준일 {LAST}")
chk("두 날짜 사이에 새로 공시된 재무 행이 없다 (있으면 두 구현이 정당하게 갈린다)", _between, [])
mine = {r['ticker']: r for r in rows if r['asof'] == LAST}
if not mine:
    chk(f"격자 마지막 기준일({LAST})에 패널 행이 있다", bool(mine), True)
else:
    # 정의가 **글자 그대로 같은** 펀더멘털 7종만 맞댄다. 2층의 vol은 보유 수익률 전부의
    # 표준편차, 여기 vol은 과거 63일이고 mom도 창이 다르다 — 정의가 다른 것을 같다고
    # 검사하면 그 검사는 거짓말이다. 무엇을 안 맞댔는지 화면에 남긴다.
    common = [t for t in mine if t in CUR]
    # 2층의 횡단면 모집단을 같은 규칙으로 다시 세운다 — 가격이 있고, 기준일로부터
    # PRICE_STALE_DAYS를 넘지 않은 종목. 집합이 갈리면 z가 통째로 달라지므로 먼저 본다.
    _d0 = dt.date.fromisoformat(ASOF)
    _s2set = sorted(t for t, r in CUR.items() if r['price_asof']
                    and (_d0 - dt.date.fromisoformat(r['price_asof'])).days <= F.PRICE_STALE_DAYS)
    chk("두 구현의 횡단면 종목 집합이 같다", sorted(mine), _s2set)
    worst = ('없음', 0.0)
    n_cmp = n_blank = 0
    for k in F.FUNDAMENTAL_FACTORS:
        for t in common:
            for col in (k, f'z_{k}', f'zn_{k}'):
                a, b = mine[t][col].strip(), CUR[t][col].strip()
                if (a == '') != (b == ''):
                    worst = (f'{col}/{t} 한쪽만 빈칸', 9e9)
                elif not a:
                    n_blank += 1
                else:
                    n_cmp += 1
                    if abs(float(a) - float(b)) > worst[1]:
                        worst = (f'{col}/{t}', abs(float(a) - float(b)))
    print(f"     맞댄 것: 펀더멘털 {len(F.FUNDAMENTAL_FACTORS)}종 × (원시·z·zn) × {len(common)}종목 "
          f"— 실제로 값이 있어 비교된 칸 {n_cmp}개 (양쪽 다 빈칸 {n_blank}개)")
    print(f"     안 맞댄 것: mom_21d·mom_63d·mom_126d·mom_252d·vol "
          f"(2층은 mom_1m·mom_2m·전기간 vol로 **정의가 다르다**)")
    # ★ 빈칸끼리 비교하면 아무 차이도 안 나온다. 그러면 이 검사는 통과해도 아무것도
    #   확인하지 못한 것이다 — 그래서 실제로 비교한 칸 수를 먼저 검사한다.
    chk("비교한 칸이 충분히 있다 (빈칸끼리 맞대고 통과하지 않았다)", n_cmp > 300, True)
    chk(f"두 독립 구현의 최대 차이 (최대 지점: {worst[0]})", worst[1], 0.0, 1e-9)


# ═════════════════════════════ 6. 저장
hdr = list(rows[0].keys())
with open(f'{OUT}/factors_panel.csv', 'w', encoding='utf-8', newline='') as fo:
    w = csv.DictWriter(fo, fieldnames=hdr); w.writeheader()
    w.writerows(rows)
with open(f'{OUT}/fwd_returns.csv', 'w', encoding='utf-8', newline='') as fo:
    w = csv.DictWriter(fo, fieldnames=list(fwd_rows[0].keys())); w.writeheader()
    w.writerows(fwd_rows)

_first_watch = min(WATCH.values())
_contam = (f'생존편향에 오염돼 있다. 패널은 {GRID[0]}까지 거슬러 가는데 '
           f'{len(SECTOR)}종목의 최초 감시 시작일은 {_first_watch}다 — 그 이전 구간은 '
           '「살아남을 것을 이미 알고 고른 목록」으로 계산한 것이라 수익률이 과대평가된다. '
           '이 층은 그 사실을 제거하지 않고 기록만 한다. 감시 시작일로 잘라내면 패널이 '
           '사실상 비어 IC를 아예 못 내기 때문이고, 어느 쪽이 옳은지는 판정하지 않는다.')

json.dump(dict(
    generated=ASOF,
    factors=F.PANEL_FACTORS,
    inverted=sorted(F.INVERT),
    horizons=list(HORIZONS),
    step_trading_days=STEP,
    n_rows=len(rows), n_asof=len(have),
    asof_first=have[0][0], asof_last=have[-1][0],
    thin_break=THIN_BREAK, thin_break_rule=THIN_RULE,
    n_asof_wide=len(WIDE), n_asof_thin=len(have) - len(WIDE),
    names_min=min(_n), names_max=max(_n), names_median=statistics.median(_n),
    calendar_first=CAL[0], calendar_last=CAL[-1], n_trading_days=len(CAL),
    contamination=_contam,
), open(f'{OUT}/panel_meta.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

chk("오염 사실이 메타에 적혀 있다", '생존편향' in _contam, True)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 2b층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {OUT}/factors_panel.csv · fwd_returns.csv · panel_meta.json")
sys.exit(1 if NG else 0)
