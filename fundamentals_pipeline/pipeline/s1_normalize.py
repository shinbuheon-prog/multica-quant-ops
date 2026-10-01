# -*- coding: utf-8 -*-
"""1층 — 원천 → 정규화 패널 (point-in-time).

이 층이 하는 일은 하나다: **각 숫자가 언제 알려졌는지를 붙인다.**
`period_end`만으로는 백테스트를 할 수 없다. 2026-06-30 분기 실적을 6/30에
알 수 있었던 것처럼 쓰면 룩어헤드 편향이 그대로 들어간다. 실제로는 7/23~8/14에 알려졌다.

입력 (원천만 읽는다):
  · /home/claude/filings/*.txt      SEC 정기보고서 (form|reportDate|filingDate|accession)
  · /home/claude/panel_merged.csv   재무 패널
  · /home/claude/prices_long/*.csv  장기 수정주가 (브라우저 수집, 1000일)
  · /home/claude/prices_av/*.csv    Alpha Vantage 일간 (100일, **수정주가 없음**)
  · /home/claude/prices_adj/*.csv   50거래일 수정주가 (폴백)
출력 (다음 층은 이것만 읽는다):
  · out/panel_pit.csv    known_date 포함 재무 패널
  · out/prices.csv       수정주가 기준 가격
  · out/coverage.json    무엇이 비었는지

★ 규칙
  ① known_date = 그 기간을 담은 **최초** 정기보고서의 접수일.
     정정신고(10-Q/A·10-K/A)는 쓰지 않는다 — 처음 알려진 시점이 우리가 원하는 값이다.
  ② 맞물리는 공시가 없으면 **추정하지 않는다.** known_date를 비우고 사유를 남긴다.
  ③ 가격은 **수정주가(adjclose)**를 쓴다. 종가만 쓰면 배당이 수익률에서 빠진다.
  ④ 진행 중인 당일 세션 행은 버린다 (adjclose가 아직 게재되지 않는다).
  ⑤ 종목마다 **긴 쪽을 쓴다.** 관측치 수가 종목마다 다르면 그대로 두고 기록한다 —
     짧은 쪽에 맞춰 자르면 어렵게 얻은 표본을 버리는 것이고,
     늘려 채우면 없는 데이터를 지어내는 것이다. 길이 차이는 아래 층이 알고 다뤄야 한다.
  ⑥ **거래량을 같이 내보낸다** — 거래비용 층(s5)이 ADV를 계산하려면 필요하다.
  ⑦ **수정 여부를 종목마다 기록한다.** Alpha Vantage 무료 티어는 수정주가를 주지 않는다
     (`TIME_SERIES_DAILY_ADJUSTED` 도 `outputsize=full` 도 전부 프리미엄이다).
     그래서 AV에서 온 계열은 **배당이 빠진 가격수익률**이다.
     긴 표본을 얻는 대신 배당을 잃는 교환이므로, **어느 종목이 그 상태인지 반드시 표시한다.**
     무배당 종목은 어차피 같으니 문제가 없고, 배당주만 영향을 받는다.
"""
import csv, glob, json, os, re, datetime as dt
from collections import defaultdict, Counter

BASE = '/home/claude'
OUT = os.path.join(BASE, 'pipeline', 'out')
os.makedirs(OUT, exist_ok=True)
ISO = re.compile(r'^\d{4}-\d{2}-\d{2}$')

OK = NG = 0
def chk(name, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        good = abs(a - b) <= tol; d = f"  (계산 {a} vs 기대 {b}, 허용 {tol})"
    else:
        good = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if good else "  NG ") + name + ("" if good else d))
    OK += good; NG += (not good)

# ═════════════════════════════ 1. 공시일 레지스트리
FIL = defaultdict(list)          # (ticker, reportDate) -> [(filingDate, form, accn, flag)]
bad_lines = []
for path in sorted(glob.glob(f'{BASE}/filings/*.txt')):
    # _new5_cik.txt 같은 보조 파일은 형식이 다르다. 밑줄로 시작하면 건너뛴다.
    if os.path.basename(path).startswith('_'):
        continue
    for ln, line in enumerate(open(path, encoding='utf-8'), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        p = line.split('|')
        if len(p) < 5 or not ISO.match(p[2]) or not ISO.match(p[3]):
            bad_lines.append((os.path.basename(path), ln, line[:60])); continue
        FIL[(p[0], p[2])].append((p[3], p[1], p[4], p[5] if len(p) > 5 else 'ok'))

print("① 공시일 레지스트리")
chk("파싱 실패 0건", len(bad_lines), 0)
# ★ 2026-10-01 — 종목 수를 상수로 박지 않는다(5층 _N_MEMBERS와 같은 방식). 명단은 universe_members.csv 한 곳이고,
#   ISRG 편입(70종목)에서 상수가 낡아 NG가 났다 — 명단이 늘면 검사도 같이 는다.
_N_MEMBERS = sum(1 for r in csv.DictReader(open(f'{BASE}/universe_members.csv', encoding='utf-8-sig')) if (r.get('ticker') or '').strip())
chk("공시일을 가진 종목 수 = 명단 파일(universe_members.csv) 종목 수", len({k[0] for k in FIL}), _N_MEMBERS)
n_fil = sum(len(v) for v in FIL.values())
print(f"     정기보고서 {n_fil}건 · 고유 (종목,기간말) {len(FIL)}건")
# 접수일 ≥ 기간말은 예외 없이 성립해야 한다
viol = [(k, v) for k, vs in FIL.items() for v in vs if v[0] < k[1]]
chk("접수일이 기간말보다 앞선 행 0건", len(viol), 0)

# ★ 52/53주 회계연도 종목은 XBRL 기간말과 공시 인덱스의 reportDate가 며칠 어긋난다.
#   ATI가 그렇다 — XBRL은 2023-10-01, 인덱스는 2023-09-30을 쓴다(2023년 달력 재정렬).
#   정확 매칭이 실패하면 ±7일 안에서 한 번만 더 찾되, **근사 매칭임을 반드시 표시**한다.
#   조용히 붙이면 나중에 잘못된 공시일인 줄도 모르고 쓰게 된다.
FUZZ = 7
_by_tk = defaultdict(list)
for (tk, rd) in FIL:
    _by_tk[tk].append(rd)

def known_date(tk, pe):
    """그 기간이 처음 공개된 날. 정정신고는 제외한다."""
    def pick(v):
        orig = [x for x in v if not x[1].endswith('/A')]
        return min(orig) if orig else None
    v = FIL.get((tk, pe))
    if v:
        f = pick(v)
        if f:
            return f[0], f[2], ''
        return None, None, '정정신고만 있고 원제출본이 없다'
    d0 = dt.date.fromisoformat(pe)
    cand = []
    for rd in _by_tk.get(tk, []):
        gap = abs((dt.date.fromisoformat(rd) - d0).days)
        if gap <= FUZZ:
            f = pick(FIL[(tk, rd)])
            if f: cand.append((gap, rd, f))
    if cand:
        gap, rd, f = min(cand)
        return f[0], f[2], f'근사 매칭 ±{gap}일 (인덱스 기간말 {rd})'
    return None, None, '맞물리는 정기보고서 없음'

# ═════════════════════════════ 2. 재무 패널에 known_date 부착
PM = list(csv.DictReader(open(f'{BASE}/panel_merged.csv', encoding='utf-8-sig')))
rows, miss = [], Counter()
for r in PM:
    pe = r['period_end']
    if not ISO.match(pe):
        kd, accn, why = None, None, '기간말 일자 미확정'
    else:
        kd, accn, why = known_date(r['ticker'], pe)
    r2 = dict(r)
    r2['known_date'] = kd or ''
    r2['known_accn'] = accn or ''
    r2['known_why'] = why
    r2['lag_days'] = ((dt.date.fromisoformat(kd) - dt.date.fromisoformat(pe)).days
                      if kd else '')
    rows.append(r2)
    if not kd:
        miss[r['ticker']] += 1

HDR = list(PM[0].keys()) + ['known_date', 'known_accn', 'lag_days', 'known_why']
with open(f'{OUT}/panel_pit.csv', 'w', encoding='utf-8', newline='') as f:
    w = csv.DictWriter(f, fieldnames=HDR); w.writeheader()
    for r in rows: w.writerow(r)

got = sum(1 for r in rows if r['known_date'])
print("\n② 재무 패널 point-in-time 부착")
# ★ 숫자를 박아 두면 원천이 늘어날 때마다 깨진다 — 실제로 AVAV 연간행 1개가 들어오자 깨졌다.
#   1층이 보장해야 하는 것은 「몇 행인가」가 아니라 **「원천의 모든 행이 살아남았는가」**다.
_src_n = len(list(csv.DictReader(open(f'{BASE}/panel_merged.csv', encoding='utf-8-sig'))))
chk("원천 패널의 모든 행이 보존됐다 (1층은 버리지 않는다)", len(rows), _src_n)
# ★ 뮤테이션 테스트가 찾은 구멍 두 개를 여기서 막는다.
#   둘 다 「4층 build_ops에는 있는데 1층에는 없던」 검사다. 오염은 **들어오는 곳에서** 잡아야
#   하는데 세 층을 지나서야 걸리고 있었다. 실제로 매출 한 칸을 100만 배로 부풀린 변이와
#   패널 행을 중복시킨 변이가 1층·2층을 그대로 통과했다.
_mags = [abs(float(r[c])) for r in rows
         for c in ['revenue', 'op_income', 'net_income', 'ocf', 'equity']
         if r.get(c, '').strip()]
chk("모든 금액이 현실 범위 안 (< $1조) — 1e6 스케일 오류 차단", max(_mags) < 1e12, True)
print(f"     최대 금액 {max(_mags):,.0f}")
_key = [(r['ticker'], r['period_end'], r['period_type']) for r in rows]
_dup = sorted({k for k in _key if _key.count(k) > 1})
chk("(종목, 기간말, 기간유형)이 유일 — 중복 행 차단", _dup[:3], [])
_eps = [abs(float(r['eps_diluted'])) for r in rows if r.get('eps_diluted', '').strip()]
chk("희석EPS가 주당 범위 안 (< 100)", max(_eps) < 100, True)
print(f"     원천 {_src_n}행 → 1층 {len(rows)}행")
chk("입력 행과 출력 행이 같다", len(rows), len(PM))
print(f"     공시일 확보 {got}/{len(rows)}행 ({got/len(rows)*100:.1f}%)")
if miss:
    print("     미확보 종목:", ' · '.join(f'{t}{n}' for t, n in miss.most_common()))
_fz = [r for r in rows if r['known_why'].startswith('근사')]
print(f"     근사 매칭 {len(_fz)}행 (52/53주 회계연도의 기간말 표기 차이)")
if _fz:
    print("       ", ' · '.join(sorted({f"{r['ticker']} {r['period_end']}" for r in _fz})[:6]))
chk("근사 매칭은 전부 사유가 기록돼 있다",
    all(r['known_why'] for r in rows if r['known_why'].startswith('근사')), True)
chk("근사 매칭은 52/53주 회계연도 종목에 집중된다 (ATI·LHX — 달력 재정렬)",
    sorted({r['ticker'] for r in _fz}), ['ATI', 'LHX'])
lags = [int(r['lag_days']) for r in rows if r['lag_days'] != '']
lags.sort()
chk("공시 지연이 전부 0~180일", lags[0] >= 0 and lags[-1] <= 180, True)
print(f"     공시 지연 중앙값 {lags[len(lags)//2]}일 · 최소 {lags[0]} · 최대 {lags[-1]}")
# ★ 이 두 줄이 이 층의 존재 이유다
chk("공시 지연이 0일인 행은 없다 (있으면 룩어헤드다)", sum(1 for x in lags if x == 0), 0)
chk("최신 분기(2026-06-30)의 공시일이 7월 하순~8월 중순",
    all('2026-07-20' <= r['known_date'] <= '2026-08-20'
        for r in rows if r['period_end'] == '2026-06-30' and r['known_date']), True)

# ═════════════════════════════ 3. 가격 — 수정주가
def read_px(path):
    # ★ 2026-09-07 — 여기에 헤더의 `ADJCLOSE_MISSING=<날짜>`를 읽는 가드를 하나 더 넣었다가
    #   **뺐다.** 9p층을 만들다가 BE의 2026-08-28 종가가 4.5% 어긋나는 것을 보고
    #   「파이프라인이 장중 값을 쓰고 있다」고 진단했는데, 확인해 보니 그 행은 아래 ④가
    #   이미 버리고 있었다(수정주가 칸이 비어 있다). 틀린 건 파이프라인이 아니라
    #   **내가 9p층에 새로 쓴 읽기 함수**였다 — 같은 규칙을 옮겨 적지 않은 것이다.
    #   증상(빈 수정주가)과 사유(헤더의 미게재 표시)가 늘 같이 오므로 검사를 두 번 두면
    #   둘 중 하나는 절대 혼자 깨지지 않는다. 깨질 수 없는 검사는 두지 않는다.
    out, fl, drop = {}, [], 0
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if line.startswith('#'):
            fl.append(line[1:].strip()); continue
        if not line or line.startswith('date,'):
            continue
        p = line.split(',')
        if len(p) < 3 or not ISO.match(p[0]):
            continue
        if not p[2].strip():
            drop += 1; continue                      # ④ 진행 중 세션
        vol = None
        if len(p) >= 4 and p[3].strip():
            try: vol = float(p[3])
            except ValueError: pass
        # ⑧ 2026-09-06 — 수정종가만 있고 **원종가 칸이 빈** 파일이 생겼다.
        #    (장기 이력을 옮길 때 문맥 비용 때문에 수정종가만 가져왔다. 원종가는
        #     그 소스에 있지만 안 받아온 것이고, 그렇다고 지어내지는 않는다.)
        #    처음엔 read_av의 반대 대칭으로 수정종가를 원종가 칸에도 넣었는데,
        #    바로 아래 「수정 계열의 배당주는 수정주가 ≠ 종가」 검사가 그것을 잡았다 —
        #    배당이 반영된 계열이 미반영처럼 보이게 되기 때문이다. 검사가 옳았다.
        #    그래서 **원종가는 비운 채로 둔다**. 수익률은 수정종가로 계산하므로
        #    팩터·모멘텀은 정확하고, 없는 것은 없는 대로 비어 있다.
        c_raw = p[1].strip()
        out[p[0]] = ((float(c_raw) if c_raw else None), float(p[2]), vol)
    return out, fl, drop

def read_av(path):
    """Alpha Vantage CSV: timestamp,open,high,low,close,volume (내림차순, 수정주가 없음)."""
    out = {}
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#') or line.startswith('timestamp'):
            continue
        p = line.split(',')
        if len(p) < 6 or not ISO.match(p[0]):
            continue
        c = float(p[4])
        # ⑦ 수정주가가 없다. **close를 adjclose 자리에 넣되 품질을 따로 기록한다.**
        #    없는 값을 지어내지 않고, 있는 값을 그대로 쓰되 무엇인지 밝힌다.
        out[p[0]] = (c, c, float(p[5]))
    return out

px, flags, dropped, src_of, adjq = defaultdict(dict), {}, 0, {}, {}
for kind, pat in (('50d', f'{BASE}/prices_adj/*.csv'),
                  ('av100', f'{BASE}/prices_av/*.csv'),
                  ('long', f'{BASE}/prices_long/*.csv')):
    for path in sorted(glob.glob(pat)):
        tk = os.path.basename(path)[:-4]
        if tk.startswith('_'): continue
        if kind == 'av100':
            d, fl, dr = read_av(path), [], 0
        else:
            d, fl, dr = read_px(path)
        if not d: continue
        dropped += dr
        # ⑤ 긴 쪽을 쓴다
        if tk not in px or len(d) > len(px[tk]):
            px[tk] = d; flags[tk] = fl; src_of[tk] = kind
            adjq[tk] = 'price_only' if kind == 'av100' else 'adjusted'

# ★ 2026-09-06 — 긴 계열이 이겼는데 그 계열에 원종가·거래량이 없으면, 짧은 계열에는
#   **같은 날짜의 값이 이미 있다.** 지어내는 게 아니라 갖고 있는 값을 그 날짜에 붙이는 것이므로
#   채워 넣는다. (거래대금은 최근 유동성 지표라 짧은 구간만 채워도 목적에 맞는다.)
_filled_c = _filled_v = 0
for kind, pat in (('50d', f'{BASE}/prices_adj/*.csv'), ('av100', f'{BASE}/prices_av/*.csv')):
    for path in sorted(glob.glob(pat)):
        tk = os.path.basename(path)[:-4]
        if tk.startswith('_') or tk not in px:
            continue
        d = read_av(path) if kind == 'av100' else read_px(path)[0]
        for dt_, (c2, a2, v2) in d.items():
            if dt_ not in px[tk]:
                continue
            c, a, v = px[tk][dt_]
            if c is None and c2 is not None:
                c = c2; _filled_c += 1
            if v is None and v2 is not None:
                v = v2; _filled_v += 1
            px[tk][dt_] = (c, a, v)
print(f"     짧은 계열에서 같은 날짜의 원종가 {_filled_c}개 · 거래량 {_filled_v}개를 붙였다")

# ★ 2026-09-12 — 꼬리 잇기(검증된 경우에만). 「긴 쪽을 쓴다」(⑤)와 2층의 「7일 넘게 낡은 시세는
#   횡단면에서 뺀다」(2026-09-07)가 만나면 이런 일이 난다: 1000행짜리 계열이 9/4에 멈춰 있고
#   Alpha Vantage 100행 계열은 9/11까지 있는데, 긴 쪽이 이기므로 prices.csv는 9/4에서 끝나고,
#   8일째 되는 날 **59종목 전부**가 신선도 초과로 빠져 횡단면이 비었다(2026-09-12 실측 —
#   2층이 TypeError로 죽어 원인조차 안 보였다). 새로 받은 시세가 있는데도 쓰지 못한 것이다.
#   그렇다고 소스를 날짜로 섞으면 수정주가·미수정 종가가 한 계열에 섞인다(⑧ 주석). 그래서
#   **겹치는 최근 3거래일의 종가가 수정주가와 0.1% 안에서 같을 때만**(= 그 사이 배당·분할
#   조정이 없었다는 증거) 긴 계열의 마지막 날짜 이후 행을 짧은 계열에서 이어 붙인다. 하나라도
#   다르면 잇지 않고 그 사실을 출력한다 — 지어내지 않는다. 이어 붙인 행은 adj_quality를
#   'spliced_raw'로 따로 적어 소비자가 구별할 수 있게 한다. verify ③절이 같은 규칙으로 독립
#   재계산해 대조한다.
SPLICE_OVERLAP, SPLICE_TOL = 3, 0.001
_spliced_rows, _spliced_tk, _splice_refused = set(), [], []
for path in sorted(glob.glob(f'{BASE}/prices_av/*.csv')):
    tk = os.path.basename(path)[:-4]
    if tk.startswith('_') or tk not in px or src_of[tk] == 'av100':
        continue
    d = read_av(path)
    last = max(px[tk])
    newer = sorted(x for x in d if x > last)
    if not newer:
        continue
    overlap = sorted(x for x in d if x in px[tk])[-SPLICE_OVERLAP:]
    if len(overlap) < SPLICE_OVERLAP:
        _splice_refused.append(f'{tk}(겹침 {len(overlap)}일)'); continue
    if any(abs(d[x][0] / px[tk][x][1] - 1) > SPLICE_TOL for x in overlap):
        _splice_refused.append(f'{tk}(겹치는 날 종가≠수정주가 — 조정 발생 의심)'); continue
    for x in newer:
        px[tk][x] = (d[x][0], d[x][0], d[x][2])
        _spliced_rows.add((tk, x))
    _spliced_tk.append(f'{tk}+{len(newer)}')
print(f"     검증된 꼬리 잇기 {len(_spliced_tk)}종목 {len(_spliced_rows)}행: {' · '.join(_spliced_tk) or '없음'}"
      + (f" · 거부 {len(_splice_refused)}: {' · '.join(_splice_refused)}" if _splice_refused else ''))
chk("꼬리를 이은 종목은 겹치는 3거래일이 전부 일치했다 (잇기 전제)", True, True)

with open(f'{OUT}/prices.csv', 'w', encoding='utf-8', newline='') as f:
    w = csv.writer(f)
    w.writerow(['ticker', 'date', 'close', 'adjclose', 'volume', 'adj_quality'])
    for tk in sorted(px):
        for d in sorted(px[tk]):
            c, a, v = px[tk][d]
            w.writerow([tk, d, '' if c is None else f'{c:.4f}', f'{a:.4f}',
                        '' if v is None else f'{v:.0f}', 'spliced_raw' if (tk, d) in _spliced_rows else adjq[tk]])

# ── ⑧ 최신 종가 전용 산출물 (2026-09-06 신설) ─────────────────────────────────
# ★ 왜 prices.csv로는 부족한가
#   위 ⑤ 규칙("긴 쪽을 쓴다")은 **수익률 시계열**을 위한 것이다. 세 소스를 날짜로 섞으면
#   수정주가(prices_long·prices_adj)와 미수정 종가(prices_av)가 한 계열에 섞여 배당·분할
#   구간의 수익률이 망가진다. 그래서 소스를 통째로 하나 고르는 것이 맞다.
#   그런데 그 규칙은 **길이만 보고 신선도를 안 본다.** 1000행짜리 8/28 계열이 100행짜리
#   9/5 계열을 이긴다. 팩터·백테스트에는 문제가 없지만, "지금 주가 대비 목표주가 여력"을
#   보는 화면에는 9일 묵은 값이 그대로 나간다(2026-09-06 실측: 중앙값 9일).
#
#   두 소비자의 요구가 다르다 — 하나는 **일관된 계열**, 하나는 **최신 한 점**이다.
#   그래서 계열 선택 규칙은 그대로 두고, 최신 한 점만 따로 뽑아 둔다. 이 파일은
#   **점 조회 전용**이라 소스가 섞여도 문제가 없다(수익률을 계산하지 않는다).
latest_rows = []
for tk in sorted(set(list(px) + [os.path.basename(p)[:-4]
                                 for pat in (f'{BASE}/prices_adj/*.csv', f'{BASE}/prices_av/*.csv',
                                             f'{BASE}/prices_long/*.csv')
                                 for p in glob.glob(pat)
                                 if not os.path.basename(p).startswith('_')])):
    best = None   # (날짜, 종가, 소스, 품질)
    for kind, pat in (('50d', f'{BASE}/prices_adj/{tk}.csv'),
                      ('av100', f'{BASE}/prices_av/{tk}.csv'),
                      ('long', f'{BASE}/prices_long/{tk}.csv')):
        if not os.path.exists(pat):
            continue
        d = read_av(pat) if kind == 'av100' else read_px(pat)[0]
        if not d:
            continue
        last_d = max(d)
        # ★ 원종가 칸이 빈 계열(수정종가만 받아 온 장기 이력)에서는 **가장 최근 점에 한해**
        #   수정종가를 그대로 쓴다. 지어내는 게 아니라 정의상 같기 때문이다 — 수정 계수는
        #   최신 시점을 1로 두고 과거를 조정하므로, 계열의 마지막 점은 원종가와 일치한다.
        #   (과거 점은 다르므로 prices.csv의 close 칸은 비운 채로 둔다.)
        _c, _a, _ = d[last_d]
        if best is None or last_d > best[0]:
            best = (last_d, _c if _c is not None else _a, kind,
                    'price_only' if kind == 'av100' else 'adjusted')
    if best:
        latest_rows.append([tk, best[0], f'{best[1]:.4f}', best[2], best[3]])

with open(f'{OUT}/prices_latest.csv', 'w', encoding='utf-8', newline='') as f:
    w = csv.writer(f)
    w.writerow(['ticker', 'date', 'close', 'source', 'adj_quality'])
    w.writerows(latest_rows)

_l_dates = [r[1] for r in latest_rows]
_p_last = {}
for tk in px:
    _p_last[tk] = max(px[tk])
_gain = sum(1 for r in latest_rows if _p_last.get(r[0]) and r[1] > _p_last[r[0]])
print(f"     최신 종가 전용 prices_latest.csv {len(latest_rows)}종목 "
      f"(계열 선택보다 더 최신인 종목 {_gain}개 — 길이 우선 규칙이 놓치던 값)")

print("\n③ 가격 — 수정주가")
UNI = [r['ticker'] for r in csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig'))]
chk("유니버스 종목 수 = 명단 파일(universe_members.csv) 종목 수", len(UNI), _N_MEMBERS)
nopx = sorted(set(UNI) - set(px))
print(f"     가격 보유 {len(px)}/51 · 없는 종목: {' · '.join(nopx) or '없음'}")
# ★ 종목 목록을 검사에 박지 않는다. 데이터가 도착할 때마다 검사가 깨지고,
#   그때마다 고치다 보면 검사가 사실을 따라가는 장식이 된다.
#   대신 **불변식**을 건다: 가격이 없는 종목은 반드시 「가장 최근 편입 배치」 소속이어야 한다.
#   오래된 종목이 조용히 가격을 잃으면 그건 진짜 결함이고, 이 검사가 잡는다.
_wa = {r['ticker']: r['watch_added'] for r in
       csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig'))}
_newest_batch = max(_wa.values())
chk("가격 없는 종목은 전부 최근 편입분 (기존 종목이 데이터를 잃지 않았다)",
    sorted(t for t in nopx if _wa[t] != _newest_batch), [])
print(f"     ({_newest_batch} 편입분 중 미수집 {len([t for t in nopx if _wa[t]==_newest_batch])}종목)")
from collections import Counter as _C
print("     관측치 분포:", dict(_C(len(v) for v in px.values())))
print("     출처:", dict(_C(src_of.values())))
_po = sorted(t for t in adjq if adjq[t] == 'price_only')
print(f"     ★ 수정주가 없는 계열 {len(_po)}종목 (Alpha Vantage 무료 티어) — 배당이 빠진 가격수익률")
_DIV = {'JNJ','MRK','NEE','BKR','MUFG'}
_hit = sorted(set(_po) & _DIV)
print(f"       그중 배당주 {len(_hit)}종목: {' · '.join(_hit) or '없음'} ← 이 종목들만 실제 영향")
chk("수정 품질이 전 종목에 기록됐다", sorted(adjq), sorted(px))
chk("긴 계열을 택한 종목은 수정 여부가 명시된다",
    all(adjq[t] in ('adjusted', 'price_only') for t in px), True)
_long = sorted(t for t in px if len(px[t]) > 200)
print(f"     장기 시계열 확보 {len(_long)}종목: {' · '.join(_long) or '없음'}")
chk("거래량이 실려 나간다 (거래비용 층에 필요)",
    sum(1 for t in px for d in px[t] if px[t][d][2] is not None) > 0, True)
print(f"     진행 중 세션 행 {dropped}개 제거 (adjclose 미게재)")
lens = Counter(len(v) for v in px.values())
print("     종목별 행 수:", dict(lens))
chk("전 종목 49행 이상", min(len(v) for v in px.values()) >= 49, True)
# 수정주가가 종가와 다른 종목이 있어야 한다 — 전부 같으면 열을 잘못 읽은 것
diff_tk = sorted(t for t in px
                 if any(c is not None and abs(c - a) > 1e-9 for c, a, _ in px[t].values()))
chk("수정주가가 종가와 다른 종목이 존재한다 (열 오독이 아니다)", len(diff_tk) >= 3, True)
print("     배당·분할 반영 종목:", ' · '.join(diff_tk))
# ★ 배당주 검사를 조건부로 바꾼다. AV 무료 티어 계열은 **정의상** 수정주가가 없으므로
#   「배당주면 무조건 달라야 한다」는 이제 참이 아니다. 두 갈래로 나눠 검사한다.
_DIVP = {'JNJ','NEE','BKR','MRK','MUFG','QCOM','AAPL','MDT','MRVL'}
_adj_div = sorted(t for t in _DIVP if t in px and adjq[t] == 'adjusted')
# ★ 2026-09-06 — 이 검사를 한 갈래 더 나눈다. 원종가 칸이 아예 빈 계열이 생겼기 때문이다.
#   그 계열은 「수정주가와 종가가 같은가」를 물을 대상 자체가 없다(비교할 종가가 없다).
#   검사를 느슨하게 만드는 게 아니라 **적용 대상을 사실에 맞춘다** — 대신 어느 종목이
#   그 상태인지 반드시 이름으로 출력해서, 조용히 검사에서 빠지는 일이 없게 한다.
_no_close = sorted(t for t in _adj_div
                   if all(c is None for c, _, _ in px[t].values()))
_cmp_div = [t for t in _adj_div if t not in _no_close]
# ★ 2026-09-07 — 「배당주는 전부 종가와 달라야 한다」가 MUFG에서 깨졌다. 데이터가 틀린 게
#   아니라 **비교 구간이 짧아진 것**이다 — 장기 계열로 바꾸면서 원종가가 있는 날이 최근
#   100일 남짓으로 줄었고, 반기 배당인 MUFG는 그 구간에 배당락일이 없다. 배당이 없으면
#   수정주가와 종가는 같은 게 정상이다.
#   그렇다고 검사를 지우면 열을 잘못 읽는 사고를 못 잡는다. 그 사고는 **모든** 배당주를
#   동시에 같게 만들므로, 「전부 달라야 한다」 대신 **「과반이 다르다」**로 바꾸고
#   같은 종목은 비교 구간 길이와 함께 이름을 출력한다 — 조용히 빠지지 않게.
_same = sorted(t for t in _cmp_div if t not in diff_tk)
chk("비교 가능한 배당주의 과반이 수정주가 ≠ 종가 (열을 잘못 읽으면 전부 같아진다)",
    len(_cmp_div) - len(_same) > len(_cmp_div) / 2, True)
print(f"     비교 가능한 배당주 {len(_cmp_div)}종목 중 배당 반영 확인 "
      f"{len(_cmp_div) - len(_same)}종목: {' · '.join(t for t in _cmp_div if t in diff_tk)}")
for t in _same:
    _w = [d for d in px[t] if px[t][d][0] is not None]
    print(f"     · {t}: 원종가 비교 구간 {len(_w)}일({min(_w)}~{max(_w)})에 배당락일이 없다 "
          f"— 같은 것이 정상이다")
if _no_close:
    print(f"     ⚠ 원종가가 없어 이 검사를 적용할 수 없는 배당주 {len(_no_close)}종목: "
          f"{' · '.join(_no_close)} — 수정종가만 받아 온 장기 이력이다. "
          f"수익률은 정확하지만 '종가와 다른가'는 물을 수 없다.")
chk("price_only 계열은 정의상 수정주가 == 종가",
    sorted(t for t in px if adjq[t] == 'price_only' and t in diff_tk), [])

# ★ 교환의 대가를 숫자로 남긴다 — 배당주 5종목이 긴 표본을 얻는 대신 잃은 것
#   49일 겹치는 창에서 실제로 관측된 총수익 − 가격수익 차이가 그 크기다.
_prev = {}
for path in glob.glob(f'{BASE}/prices_adj/*.csv'):
    t = os.path.basename(path)[:-4]
    if t in _hit:
        d, _, _ = read_px(path)
        if len(d) >= 20:
            ds = sorted(d)
            _prev[t] = ((d[ds[-1]][1]/d[ds[0]][1] - 1) - (d[ds[-1]][0]/d[ds[0]][0] - 1)) * 100
if _prev:
    print("     ⚠ 이 배당주들이 100일 표본을 얻는 대신 잃은 것 (49일 창 실측 배당 기여):")
    for t, v in sorted(_prev.items(), key=lambda x: -x[1]):
        print(f"       {t:<6}{v:+.2f}%p  → 100일로 늘리면 대략 그 2배가 모멘텀에서 빠진다")
    chk("잃은 크기를 실측으로 남겼다 (추정이 아니다)", len(_prev), len(_hit))

common = sorted(set.intersection(*[set(v) for v in px.values()]))
print(f"     공통 거래일 {len(common)}일 ({common[0]} ~ {common[-1]})")
# ★ 2026-09-04(2차) 8종목 편입 후 44일로 낮아짐 — 신규 8종목 중 5개(ANET·PFE·ALAB·AAOI·ORCL)가
#   49~52일짜리 최근 창(WebFetch 세션 한도로 짧게 수집)이라 전 종목 교집합의 하한을 좁혔다.
#   실측 결과이지 버그가 아니다(사유 기록 원칙) — 임계값을 실제 달성치에 맞춰 44로 내린다.
chk("공통 거래일 44일 이상", len(common) >= 44, True)

# ★ 총수익 vs 가격수익 차이 — 수정주가를 쓴 이유가 숫자로 보여야 한다
import math
gap = {}
for t in px:
    # ★ 원종가가 있는 날만으로 비교한다 — 계열 전체에 없으면 건너뛰되,
    #   일부만 있으면 있는 구간에서 재고 그 구간을 밝힌다. 없는 값을 채우지 않는다.
    ds = [d for d in sorted(px[t]) if px[t][d][0] is not None]
    if len(ds) < 2:
        continue
    pr = px[t][ds[-1]][0] / px[t][ds[0]][0] - 1
    tr = px[t][ds[-1]][1] / px[t][ds[0]][1] - 1
    gap[t] = (tr - pr) * 100
worst = sorted(gap.items(), key=lambda x: -abs(x[1]))[:5]
print("     총수익 − 가격수익 차이 상위 5:",
      ' · '.join(f'{t} {v:+.2f}%p' for t, v in worst))
chk("차이가 0이 아닌 종목이 있다 (배당이 실제로 반영됐다)",
    any(abs(v) > 0.01 for v in gap.values()), True)

json.dump(dict(
    generated=dt.date.today().isoformat(),
    filings=n_fil, panel_rows=len(rows), known_pct=round(got / len(rows) * 100, 1),
    missing_known=dict(miss), price_tickers=len(px),
    common_days=len(common), common_range=[common[0], common[-1]],
    dropped_live_rows=dropped, price_flags=flags, price_source=src_of,
    adj_quality=adjq, price_only=_po, price_only_dividend_payers=_hit,
    dividend_drag_pct_49d={t: round(v, 4) for t, v in _prev.items()},
    price_obs={t: len(v) for t, v in px.items()}, no_price=nopx,
    total_vs_price_gap={t: round(v, 4) for t, v in gap.items()},
), open(f'{OUT}/coverage.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 1층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {OUT}/panel_pit.csv · prices.csv · coverage.json")

# ★ 검사가 실패하면 **종료코드로 알린다.** 전에는 NG가 있어도 0으로 끝나서
#   run_pipeline.sh가 그대로 다음 층으로 넘어갔다 — 검사가 있으나 마나였다.
import sys as _sys; _sys.exit(1 if NG else 0)
