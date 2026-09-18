# -*- coding: utf-8 -*-
"""팩터 계산 공용 상수·함수 (2층이 임계값을, 2b층이 계산 전부를 쓴다).

★ 2026-09-18 복원본 — 원본은 컨테이너 초기화로 유실됐다
  `run_pipeline.sh`가 **호출**하는 스크립트 목록에는 안 잡히는 모듈이라(import로만 쓰인다)
  처음 유실 조사에서 빠져 있었고, 2층을 돌리다 ModuleNotFoundError로 드러났다.
  아래 값들은 지어낸 것이 아니라 살아남은 코드·문서에서 역산했다. 역산 근거를 각 값 옆에
  적어 둔다 — 근거 없이 정한 값이 하나라도 있으면 그 자리에 그렇게 쓴다.

━━ 이 모듈이 왜 「독립 구현」인가 ━━
  `s2_factors.py` 머리말: 「임계값만 2b층과 공유한다. 계산은 여기서 독립적으로 한 번 더
  한다 — 두 구현이 같은 값을 낼 때만 믿기 위해서다(2b층 ⑤ 교차검증)」.
  즉 2층은 오늘 하루치 횡단면을 제 손으로 계산하고, 2b층은 이 모듈로 **같은 날을 다시**
  계산해 둘이 일치하는지 본다. 일치하면 그날의 값을 믿고, 같은 코드로 과거 기준일을
  쭉 훑어 패널을 만든다. 그래서 이 모듈에는 임계값뿐 아니라 **횡단면 계산 전체**가 있다.

MIN_NAMES_FOR_Z = 12
  근거: 통합 대시보드 「퀀트 기반」 탭 — "표본이 12개 미만인 팩터는 아예 쓰지 않았습니다
  (백분위가 순위가 아니라 잡음이 됩니다)".

MIN_NAMES_FOR_SECTOR_Z = 3
  근거: `s2_factors.py`의 자체 검사 문구 — "값이 3종목 미만인 섹터는 zn을 비웠다
  (자기 자신을 빼서 0을 만들지 않았다)".

PRICE_STALE_DAYS = 7
  근거: `s2_factors.py` 211~219행 주석 — "factorlib(교차검증용 독립 구현)은 기준일로부터
  **PRICE_STALE_DAYS(7일)**보다 오래된 종가도 「그 시점에 없던 종목」으로 뺀다".
  이름과 값이 그 주석에 그대로 적혀 있다.

all-or-nothing 규칙
  근거: `s2_factors.py` 299~305행 — "factorlib.py는 가격 없는 종목을 「이 기준일 유니버스
  자체에 없다」로 완전히 뺀다(all-or-nothing)". 펀더멘털만 있어도 횡단면에 넣지 않는다.

winsor — 5/95 대칭 절사
  근거 둘이 맞물린다.
  ① `verify_pipeline.py`가 z-score를 독립 재계산하며 쓰는 식(「윈저 5/95」):
         s = sorted(values); a, b = s[int(n*0.05)], s[int(n*0.95)]
  ② `s2_factors.py`의 속성 검사: 합성 입력 n=10·20·29·30·40·60에서
     "윈저라이즈가 양끝을 같은 개수만큼 자른다".
  두 조건을 동시에 만족하는 것은 **양끝에서 같은 개수 k=int(n*0.05)를 잘라내는 것**이다.

VOL_WINDOW = 63 · MOM_WINDOWS = (21, 63, 126, 252)
  근거: `s6b_bench.py` — "IV의 변동성은 패널의 vol(**과거 63일**)이다", 그리고 통합
  대시보드 「퀀트 기반」 IC 표에 실린 팩터 이름 12종 — ps · pb · pe · op_margin ·
  net_margin · ocf_margin · rev_yoy · mom_21d · mom_63d · mom_126d · mom_252d · vol.
  ★ 2층 스냅샷의 mom_1m·mom_2m·vol과는 **정의가 다르다**. 2층 vol은 보유한 수익률
    전부의 표준편차이고 여기 vol은 과거 63일이다. 그래서 ⑤ 교차검증은 두 구현의 정의가
    글자 그대로 같은 **펀더멘털 7종**에서만 한다 — 정의가 다른 것을 같다고 검사하면
    그 검사는 거짓말이다.
"""
import csv
import math
import statistics
import datetime as dt
from collections import defaultdict

# ── 임계값 (정책이다. 계산이 아니다 — 그래서 한 곳에만 적는다)
MIN_NAMES_FOR_Z = 12          # 횡단면 z를 낼 최소 종목 수
MIN_NAMES_FOR_SECTOR_Z = 3    # 섹터 중립화를 할 최소 종목 수
PRICE_STALE_DAYS = 7          # 기준일로부터 이보다 오래된 종가는 「그 시점에 없던 종목」
WINSOR_P = 0.05               # 양끝 절사 비율
SHARES_MIN_NI = 1e6           # 희석주식수 역산에 쓸 순이익 하한 (0 근처면 발산한다)

VOL_WINDOW = 63
MOM_WINDOWS = (21, 63, 126, 252)
FUNDAMENTAL_FACTORS = ['ps', 'pb', 'pe', 'op_margin', 'net_margin', 'ocf_margin', 'rev_yoy']
PANEL_FACTORS = FUNDAMENTAL_FACTORS + [f'mom_{w}d' for w in MOM_WINDOWS] + ['vol']
INVERT = {'ps', 'pb', 'pe', 'vol'}   # 낮을수록 좋다 → 부호 반전


def winsor(values, p=WINSOR_P):
    """양끝을 **같은 개수만큼** 잘라 극단값을 경계값으로 눌러 둔다.

    잘라 버리는 게 아니라 경계값으로 바꾼다(winsorize) — 표본 수가 줄면 그만큼
    횡단면이 얇아지기 때문이다. 입력 순서를 그대로 유지한 같은 길이의 리스트를 돌려준다.
    """
    vals = list(values)
    n = len(vals)
    if n == 0:
        return []
    k = int(n * p)
    s = sorted(vals)
    lo, hi = s[k], s[n - 1 - k]
    return [min(max(v, lo), hi) for v in vals]


def _f(v):
    try:
        return float(v) if str(v).strip() else None
    except ValueError:
        return None


# ═════════════════════════════ 적재 — 1층 산출물만 읽는다
def load_prices(path):
    """prices.csv → {티커: (날짜리스트 오름차순, 수정주가리스트)}"""
    px = defaultdict(dict)
    with open(path, encoding='utf-8-sig') as fo:
        for r in csv.DictReader(fo):
            v = _f(r['adjclose'])
            if v is not None:
                px[r['ticker']][r['date']] = v
    out = {}
    for t, s in px.items():
        ds = sorted(s)
        out[t] = (ds, [s[d] for d in ds])
    return out


def load_pit(path):
    """panel_pit.csv → {티커: [행]} (period_end 오름차순, 같은 날이면 분기를 뒤로)

    공시일(known_date)이 없는 행은 **버린다.** 언제 알았는지 모르는 값은 어느 기준일에도
    쓸 수 없다 — 추정해서 채우지 않는다는 원칙이 여기서도 같다.
    """
    by = defaultdict(list)
    with open(path, encoding='utf-8-sig') as fo:
        for r in csv.DictReader(fo):
            if r.get('known_date'):
                by[r['ticker']].append(r)
    for t in by:
        by[t].sort(key=lambda r: (r['period_end'], r['period_type'] == 'Q'))
    return dict(by)


def trading_calendar(PX):
    """가격이 있는 모든 종목의 날짜 합집합 — 이 시스템의 거래일 달력이다."""
    cal = set()
    for ds, _ in PX.values():
        cal.update(ds)
    return sorted(cal)


def asof_grid(calendar, step):
    """달력의 **마지막 날에서 거꾸로** step 거래일마다 기준일을 잡는다.

    ★ 왜 거꾸로인가 — 앞에서부터 세면 달력 앞쪽에 하루가 추가될 때마다 격자 전체가
      한 칸씩 밀려 과거 기준일이 통째로 바뀐다. 뒤에서부터 세면 마지막 날이 항상
      기준일이고 과거 격자가 고정된다. (살아남은 산출물이 이 규칙을 증언한다:
      마지막 기준일 2026-09-04가 달력의 마지막 날이었고, 첫 기준일 2022-09-09는
      달력 시작 2022-09-02로부터 정확히 4거래일 뒤 — 즉 뒤에서 5칸씩 센 자리다.)
    """
    idx = list(range(len(calendar) - 1, -1, -step))
    return [calendar[i] for i in reversed(idx)]


# ═════════════════════════════ 한 기준일의 횡단면
def price_view(ds, cl, asof, stale_days=PRICE_STALE_DAYS):
    """기준일 시점의 가격 관측. 없거나 오래됐으면 None — 그 종목은 그날 유니버스에 없다."""
    lo, hi = 0, len(ds)
    while lo < hi:                       # 기준일 이하 마지막 인덱스 (이분탐색)
        mid = (lo + hi) // 2
        if ds[mid] <= asof:
            lo = mid + 1
        else:
            hi = mid
    i = lo - 1
    if i < 0:
        return None
    age = (dt.date.fromisoformat(asof) - dt.date.fromisoformat(ds[i])).days
    if age > stale_days:
        return None
    return dict(i=i, date=ds[i], price=cl[i])


def momentum(cl, i, w):
    """i 시점에서 과거 w거래일 수익률(%). 이력이 모자라면 None — 0으로 채우지 않는다."""
    if i - w < 0 or cl[i - w] <= 0:
        return None
    return (cl[i] / cl[i - w] - 1) * 100


def volatility(cl, i, w=VOL_WINDOW):
    """i 시점에서 과거 w거래일 로그수익률의 연율 표준편차(%). 수익률 w개가 필요하다."""
    if i - w < 0:
        return None
    rr = [math.log(cl[j] / cl[j - 1]) for j in range(i - w + 1, i + 1)
          if cl[j] > 0 and cl[j - 1] > 0]
    if len(rr) < w:
        return None
    mu = sum(rr) / len(rr)
    sd = math.sqrt(sum((x - mu) ** 2 for x in rr) / (len(rr) - 1))
    return sd * math.sqrt(252) * 100


def fwd_return(cl, i, h):
    """i → i+h 거래일 선행수익률(**비율**, %가 아니다). 미래가 아직 없으면 None."""
    if i + h >= len(cl) or cl[i] <= 0:
        return None
    return cl[i + h] / cl[i] - 1


def visible_quarters(rows, asof):
    """기준일까지 공시된 분기 행만, 오래된 순으로."""
    return [r for r in rows
            if r['period_type'] == 'Q' and r['known_date'] and r['known_date'] <= asof]


def _ttm(qs, field):
    """직전 4개 분기 합. 4개가 안 차면 None — 연율화로 메우지 않는다."""
    vs = [_f(r[field]) for r in qs[-4:]]
    if len(vs) < 4 or any(v is None for v in vs):
        return None
    return sum(vs)


def _latest_any(rows, asof, field):
    """분기·누계 가리지 않고 기준일까지 공시된 가장 최근 값 (자본처럼 시점형 항목용)."""
    for r in reversed(rows):
        if not (r['known_date'] and r['known_date'] <= asof):
            continue
        v = _f(r[field])
        if v is not None:
            return v
    return None


def raw_factors(asof, PX, PIT, tickers, stale_days=PRICE_STALE_DAYS):
    """기준일 하나의 **원시 팩터**. 가격이 없거나 오래된 종목은 통째로 빠진다(all-or-nothing).

    반환: {티커: dict(price, price_date, n_visible_q, <팩터>...)}
    """
    out = {}
    for t in tickers:
        if t not in PX:
            continue
        ds, cl = PX[t]
        pv = price_view(ds, cl, asof, stale_days)
        if pv is None:
            continue
        i = pv['i']
        rows = PIT.get(t, [])
        qs = visible_quarters(rows, asof)
        rev_t, ni_t = _ttm(qs, 'revenue'), _ttm(qs, 'net_income')
        oi_t, ocf_t = _ttm(qs, 'op_income'), _ttm(qs, 'ocf')
        eq = _latest_any(rows, asof, 'equity')
        sh = None
        for r in reversed(qs):           # 희석주식수 = 순이익 / 희석EPS (항등식)
            ni, eps = _f(r['net_income']), _f(r['eps_diluted'])
            if ni is not None and eps not in (None, 0) and abs(ni) > SHARES_MIN_NI:
                sh = ni / eps
                break
        mcap = sh * pv['price'] if sh else None
        g_yoy = None
        if len(qs) >= 5:
            a, b = _f(qs[-1]['revenue']), _f(qs[-5]['revenue'])
            if a is not None and b not in (None, 0):
                g_yoy = (a / b - 1) * 100
        d = dict(
            price=pv['price'], price_date=pv['date'], n_visible_q=len(qs),
            shares=sh, mcap=mcap, ttm_rev=rev_t, ttm_ni=ni_t, equity=eq,
            ps=(mcap / rev_t) if (mcap and rev_t and rev_t > 0) else None,
            pb=(mcap / eq) if (mcap and eq and eq > 0) else None,
            pe=(mcap / ni_t) if (mcap and ni_t and ni_t > 0) else None,
            op_margin=(oi_t / rev_t * 100) if (oi_t is not None and rev_t and rev_t > 0) else None,
            net_margin=(ni_t / rev_t * 100) if (ni_t is not None and rev_t and rev_t > 0) else None,
            ocf_margin=(ocf_t / rev_t * 100) if (ocf_t is not None and rev_t and rev_t > 0) else None,
            rev_yoy=g_yoy,
            vol=volatility(cl, i),
        )
        for w in MOM_WINDOWS:
            d[f'mom_{w}d'] = momentum(cl, i, w)
        out[t] = d
    return out


def zscore(values):
    """결측은 채우지 않는다. 있는 것끼리 윈저 후 표준화한다. 표본이 얇으면 전부 None."""
    ks = [k for k in values if values[k] is not None]
    if len(ks) < MIN_NAMES_FOR_Z:
        return {k: None for k in values}
    w = dict(zip(ks, winsor([values[k] for k in ks])))
    m = statistics.mean(w.values())
    sd = statistics.pstdev(w.values())
    if sd == 0:
        return {k: None for k in values}
    return {k: ((w[k] - m) / sd if k in w else None) for k in values}


def normalize(raw, sectors, factors=None):
    """원시 팩터 → (z, zn). 2층 ⑤절과 같은 규칙이다 — 그래서 두 구현을 맞대볼 수 있다."""
    factors = factors or PANEL_FACTORS
    Z, ZN = {}, {}
    for k in factors:
        z = zscore({t: raw[t].get(k) for t in raw})
        if k in INVERT:
            z = {t: (-v if v is not None else None) for t, v in z.items()}
        Z[k] = z
        bys = defaultdict(list)
        for t, v in z.items():
            if v is not None:
                bys[sectors[t]].append(v)
        mean = {s: statistics.mean(v) for s, v in bys.items() if len(v) >= MIN_NAMES_FOR_SECTOR_Z}
        ZN[k] = {t: (v - mean[sectors[t]] if (v is not None and sectors[t] in mean) else None)
                 for t, v in z.items()}
    return Z, ZN


# ═════════════════════════════ 자체 검사 — 네트워크도 데이터도 없이 돈다
def _self_test():
    ok = ng = 0

    def chk(name, a, b, tol=0):
        nonlocal ok, ng
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
            good = abs(a - b) <= tol
        else:
            good = a == b
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
        ok += good
        ng += not good

    # ① 윈저 — s2_factors의 속성 검사와 같은 것
    def trim_counts(n):
        v = list(range(n))
        w = winsor(v)
        return (sum(1 for a, b in zip(v, w) if b > a), sum(1 for a, b in zip(v, w) if b < a))

    asym = [(n, *trim_counts(n)) for n in (10, 20, 29, 30, 40, 60)
            if trim_counts(n)[0] != trim_counts(n)[1]]
    chk("윈저가 양끝을 같은 개수만큼 자른다 (n=10~60)", asym, [])
    chk("n=40이면 두 개씩", trim_counts(40), (2, 2))
    import random
    random.seed(7)
    same = True
    for n in (29, 30, 43, 52, 59, 69):
        v = [random.random() for _ in range(n)]
        s = sorted(v)
        a, b = s[int(n * 0.05)], s[int(n * 0.95)]
        if [min(max(x, a), b) for x in v] != winsor(v):
            same = False
    chk("실데이터 크기에서 verify의 5/95 식과 결과가 같다", same, True)
    chk("빈 입력은 빈 출력", winsor([]), [])
    chk("버리지 않고 눌러서 길이가 유지된다", len(winsor(list(range(100)))), 100)

    # ② 격자 — 살아남은 산출물이 증언하는 규칙(뒤에서 5칸씩)
    cal = [f'd{i:04d}' for i in range(1005)]
    g = asof_grid(cal, 5)
    chk("달력 1005일·간격 5 → 기준일 201개 (살아남은 패널과 같은 수)", len(g), 201)
    chk("마지막 기준일 = 달력의 마지막 날", g[-1], cal[-1])
    chk("첫 기준일 = 달력 5번째 날 (앞에서 4칸)", g[0], cal[4])
    chk("기준일 간격이 정확히 5거래일", {cal.index(g[i + 1]) - cal.index(g[i])
                                        for i in range(len(g) - 1)}, {5})
    chk("달력이 1일이면 기준일도 1개", asof_grid(['x'], 5), ['x'])

    # ③ 가격 뷰 — 신선도 규칙
    ds = ['2026-09-01', '2026-09-02', '2026-09-10']
    cl = [10.0, 11.0, 12.0]
    chk("기준일 이하 마지막 종가를 고른다", price_view(ds, cl, '2026-09-05')['price'], 11.0)
    chk("7일까지는 살아 있다", price_view(ds, cl, '2026-09-09')['price'], 11.0)
    chk("기준일 이전 가격이 하나도 없으면 None", price_view(ds, cl, '2026-08-31'), None)
    chk("8일 지난 종가는 뺀다 (그 시점에 없던 종목)", price_view(ds[:2], cl[:2], '2026-09-10'), None)
    chk("기준일 당일 종가가 있으면 그것을 쓴다", price_view(ds, cl, '2026-09-10')['date'], '2026-09-10')

    # ④ 모멘텀·변동성·선행수익률 — 손으로 검산 가능한 값
    c = [100.0 * (1.01 ** k) for k in range(300)]
    chk("21일 모멘텀 = (1.01^21 - 1)·100", momentum(c, 299, 21), (1.01 ** 21 - 1) * 100, 1e-9)
    chk("이력이 모자라면 모멘텀 None", momentum(c, 10, 21), None)
    chk("일정 성장률이면 변동성 0", volatility(c, 299), 0.0, 1e-9)
    chk("수익률 63개가 안 차면 변동성 None", volatility(c, 62), None)
    chk("5일 선행수익률 = 1.01^5 - 1", fwd_return(c, 100, 5), 1.01 ** 5 - 1, 1e-12)
    chk("미래가 없으면 선행수익률 None", fwd_return(c, 299, 5), None)
    chk("선행수익률은 %가 아니라 비율", fwd_return(c, 0, 1) < 0.02, True)

    # ⑤ z·zn — 얇으면 비운다
    vals = {f't{i}': float(i) for i in range(11)}
    chk("11종목이면 z를 내지 않는다 (12 미만)",
        set(zscore(vals).values()), {None})
    vals = {f't{i}': float(i) for i in range(20)}
    z = zscore(vals)
    chk("20종목이면 z 평균 0", statistics.mean(v for v in z.values() if v is not None), 0.0, 1e-12)
    raw = {f't{i}': {'ps': float(i + 1)} for i in range(20)}
    sec = {f't{i}': ('A' if i < 2 else 'B') for i in range(20)}
    Z, ZN = normalize(raw, sec, ['ps'])
    chk("밸류는 부호를 반전한다 (싼 쪽이 높은 z)", Z['ps']['t0'] > Z['ps']['t19'], True)
    chk("2종목 섹터는 zn을 비운다", {ZN['ps']['t0'], ZN['ps']['t1']}, {None})
    chk("3종목 이상 섹터는 zn 평균 0",
        statistics.mean(ZN['ps'][t] for t in sec if sec[t] == 'B'), 0.0, 1e-12)

    # ⑥ 팩터 목록 — 살아남은 대시보드의 12종과 같아야 한다
    chk("패널 팩터 12종", len(PANEL_FACTORS), 12)
    chk("패널 팩터 이름이 대시보드 IC 표와 같다", sorted(PANEL_FACTORS),
        sorted(['ps', 'pb', 'pe', 'op_margin', 'net_margin', 'ocf_margin', 'rev_yoy',
                'mom_21d', 'mom_63d', 'mom_126d', 'mom_252d', 'vol']))

    print(f"\n  OK {ok} · NG {ng}")
    return 1 if ng else 0


if __name__ == '__main__':  # pragma: no cover
    raise SystemExit(_self_test())
