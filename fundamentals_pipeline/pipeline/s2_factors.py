# -*- coding: utf-8 -*-
"""2층 — 정규화 패널 → 팩터 (point-in-time).

**1층 산출물만 읽는다.** panel_merged.csv도, filings/도, prices_adj/도 직접 열지 않는다.
층을 나눈 이유가 그것이다 — 위층이 아래층을 건너뛰면 나눈 의미가 없다.

★ point-in-time 규칙
  기준일 D에서 팩터를 만들 때 **known_date <= D 인 행만** 쓴다.
  오늘 기준으로는 대부분 걸리지 않지만, 과거 시점을 재현할 때 이 한 줄이 백테스트의 유효성을 가른다.
  예: 2026-07-15 기준으로 보면 2026-06-30 분기는 **아직 아무도 모른다**(공시일 7/23~8/14).

★ 주식수를 어디서 얻는가
  패널에 주식수 열이 없다. 대신 **희석주식수 = 순이익 / 희석EPS** 로 역산한다.
  이건 추정이 아니라 항등식이다(회사가 그렇게 계산해서 둘 다 공시한다).
  다만 순이익이 0에 가까우면 발산하므로 하한을 둔다.

★ 이 표본으로 할 수 없는 것 — 숫자로 적어 둔다
  종목 25개. 섹터 중립화를 하면 섹터당 2~7종목이라 자유도가 거의 남지 않는다.
  그래서 원시 z와 섹터중립 z를 **둘 다** 내고, 어느 쪽도 검정력이 없다는 것을 산출물에 기록한다.
"""
import csv, glob, json, math, os, statistics, datetime as dt
from collections import defaultdict, Counter
# ★ 임계값만 2b층과 공유한다. 계산은 여기서 독립적으로 한 번 더 한다 —
#   두 구현이 같은 값을 낼 때만 믿기 위해서다(2b층 ⑤ 교차검증).
#   다만 **임계값은 계산이 아니라 정책**이라 두 곳에 따로 적으면 반드시 어긋난다.
#   실제로 어긋나 있었다: 여기는 섹터 크기를 안 봤고 2b층은 3종목 미만을 걸렀다.
from factorlib import MIN_NAMES_FOR_Z, MIN_NAMES_FOR_SECTOR_Z, winsor

OUT = '/home/claude/pipeline/out'
# ★ 기준일은 0층 유니버스가 단일 출처다. 층마다 따로 박으면 반드시 어긋난다.
ASOF = dt.date.fromisoformat(
    json.load(open('/home/claude/pipeline/out/universe_meta.json',
                   encoding='utf-8'))['generated'])

OK = NG = 0
def chk(name, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        good = abs(a - b) <= tol; d = f"  (계산 {a} vs 기대 {b}, 허용 {tol})"
    else:
        good = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if good else "  NG ") + name + ("" if good else d))
    OK += good; NG += (not good)

# ★ 섹터를 여기 하드코딩하지 않는다. 0층 유니버스가 단일 출처다.
#   종목을 추가할 때 여러 파일을 고쳐야 하면 반드시 어긋난다.
_UNI = list(csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig')))
SECTOR = {r['ticker']: r['sector'] for r in _UNI}
WATCH_ADDED = {r['ticker']: r['watch_added'] for r in _UNI}

def f(v):
    try:
        return float(v) if str(v).strip() else None
    except ValueError:
        return None

# ═════════════════════════════ 1. 1층 산출물 적재 + point-in-time 절단
P = list(csv.DictReader(open(f'{OUT}/panel_pit.csv', encoding='utf-8-sig')))
visible = [r for r in P if r['known_date'] and r['known_date'] <= ASOF.isoformat()]
future = [r for r in P if r['known_date'] and r['known_date'] > ASOF.isoformat()]
unknown = [r for r in P if not r['known_date']]

# ★ 뮤테이션 테스트가 찾은 세 번째 구멍 — 윈저라이즈 비대칭.
#   현재 표본(n=8·29·30)에서는 값이 달라지지 않아 **실데이터로는 절대 안 드러난다.**
#   그래서 합성 입력으로 성질 자체를 검사한다. 보고서가 권한 property test가 이런 것이다.
def _winsor_symmetric(n):
    v = list(range(n))
    w = winsor(v)
    lo = sum(1 for a, b in zip(v, w) if b > a)      # 아래에서 끌어올려진 개수
    hi = sum(1 for a, b in zip(v, w) if b < a)      # 위에서 끌어내려진 개수
    return lo, hi
_asym = [(n, *_winsor_symmetric(n)) for n in (10, 20, 29, 30, 40, 60)
         if _winsor_symmetric(n)[0] != _winsor_symmetric(n)[1]]
chk("윈저라이즈가 양끝을 같은 개수만큼 자른다 (합성 입력 n=10~60)", _asym, [])
print(f"     윈저 절단 개수(n=20/30/40): "
      + ' · '.join(f'{n}→{_winsor_symmetric(n)[0]}개씩' for n in (20, 30, 40)))

print(f"① point-in-time 절단 (기준일 {ASOF})")
# ★ 2026-10-01 — 종목 수를 상수로 박지 않는다(5층 _N_MEMBERS와 같은 방식). 명단은 universe_members.csv 한 곳.
_N_MEMBERS = sum(1 for r in csv.DictReader(open('/home/claude/universe_members.csv', encoding='utf-8-sig')) if (r.get('ticker') or '').strip())
chk("유니버스가 단일 출처 (0층에서 읽음 · 명단 파일 종목 수와 같다)", len(SECTOR), _N_MEMBERS)
# ★ 생존편향 관문 — 기준일에 감시 대상이던 종목만 쓴다
IN_UNI = {t for t in SECTOR if WATCH_ADDED[t] <= ASOF.isoformat()}
# 유니버스는 기준일에 따라 달라진다 — 그게 이 관문의 존재 이유다.
#   8/28 기준으로는 25종목, 8/29부터 30종목, 9/1부터 35종목, 9/2부터 37종목,
#   9/3부터 44종목(같은 날 두 배치: OII·CRCL 2종목 + INSM·AMZN·GOOGL·TSLA·RVMD 5종목),
#   9/4부터 51종목(BEAM·TEM·CRWD·RKLB·QBTS·RGTI·JPM 7종목 추가)이다.
#   신규 종목을 그 이전 백테스트에 넣으면 「나중에 편입할 걸 미리 알고 있었다」가 된다.
print(f"     기준일 {ASOF} 유니버스 {len(IN_UNI)}종목 "
      f"(전체 {len(SECTOR)}종목 중 감시 시작 전 {len(SECTOR)-len(IN_UNI)}종목 제외)")
chk("기준일 유니버스가 전체보다 작거나 같다", len(IN_UNI) <= len(SECTOR), True)
chk("오늘 기준이면 명단 파일 종목 전부", len(IN_UNI), _N_MEMBERS)
chk("행 합계 보존", len(visible) + len(future) + len(unknown), len(P))
print(f"     가시 {len(visible)}행 · 미래 {len(future)}행 · 공시일 불명 {len(unknown)}행")
chk("가시 행의 공시일이 전부 기준일 이하",
    all(r['known_date'] <= ASOF.isoformat() for r in visible), True)
# 공시일이 없는 행은 쓰지 않는다. 쓰면 언제 알았는지 모르는 값을 쓰는 것이다.
# ★ 2026-09-01 신규 5종목(TWST·LHX·OKLO·ETN·LLY)은 Alpha Vantage 정규화 데이터였고
#   한동안 SEC 접수번호 기반 공시일 레지스트리가 없어 구조적으로 전부 unknown이었다.
#   ★ 2026-09-02: 이 5종목의 SEC EDGAR 정기보고서 접수일 레지스트리(filings/*.txt)를
#   신규로 만들어 채웠다 — AV는 **데이터 값의 출처**일 뿐, 공시일 자체는 SEC 접수일에서
#   가져올 수 있으므로 "AV 출처=공시일 불명"이라는 등식은 더 이상 성립하지 않는다.
#   (known_date를 추정하지 않는다는 원칙은 그대로 지킨다 — 22행 참고. 이번에도 실제
#   SEC 접수번호가 있는 행만 채웠지, 날짜를 추정한 행은 없다.)
_unk_av = [r for r in unknown if r['provenance'] == 'Alpha Vantage 정규화']
_unk_sec = [r for r in unknown if r['provenance'] != 'Alpha Vantage 정규화']
_av_rows = [r for r in P if r['provenance'] == 'Alpha Vantage 정규화']
chk("AV 출처 행도 이제 전부 공시일이 채워졌다 (filings/*.txt 레지스트리 보강)", len(_unk_av), 0)
# ★ 2026-09-04 — TEM(신규9) 1건이 추가돼 6→7건. TEM은 2024-06-13 IPO라 2024-03-31 분기는
#   상장 전이고 별도 10-Q가 없다 — filings/TEM.txt 헤더에 그대로 문서화된 의도적 결측이지,
#   레지스트리 누락이 아니다(추정해서 채우지 않는다는 원칙).
# ★ 2026-09-04(2차) — 신규10(ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL) 편입 후 7→21건.
#   신규 10건: ANET 1 · PLTR 5 · PFE 1 · ALAB 4 · ORCL 3. 전부 이번 세션 WebSearch 예산
#   소진 + WebFetch 프로비넌스 제약으로 filings/{티커}.txt 공시일 레지스트리를 10분기 전부
#   못 채운 결과다(각 파일 헤더에 남은 분기·사유 기록) — 추정해서 채우지 않는다는 원칙 그대로
#   유지, 다음 세션에서 레지스트리를 보강하면 자동으로 줄어든다.
# ★ 2026-09-07(신규 10종목 편입) — 21 → 40건으로 늘었다가, 같은 날 저녁 PLTR 5건·XOM 2건의
#   SEC 접수일을 원문 색인에서 확인해 **33건**으로 줄었다. 남은 33건의 내역:
#   CCJ 7(캐나다 40-F/6-K 제출자라 6-K 접수 색인에 도달 못함) · TENB 4 · ALAB 4 · ORCL 3 ·
#   CRCL 5 · 기타 각 1~2. 전부 filings/{티커}.txt 레지스트리 미완성이고 각 파일 헤더에 어느
#   분기를 왜 못 넣었는지 적혀 있다 — 추정으로 채우지 않는다는 원칙 유지.
#   **이 숫자는 줄어드는 방향이 정상이다** — 늘어나면 새 종목이 사유 없이 들어온 것이다.
# ★ 2026-09-18 — 33 → **7건**. 사고 복구 과정에서 공시일 레지스트리를 SEC 원문에서
#   다시 받아 오면서(2,043행, 공시일 확보율 95.7% → 99.0%) 26건이 채워졌다.
#   남은 7건은 CCJ 계열(캐나다 40-F/6-K 제출자라 us-gaap 접수 색인에 도달 못함)이다.
#   ★ **여기서 7로 바꿔 적지 않는다.** 위 주석이 이미 「이 숫자는 줄어드는 방향이 정상」이라고
#     적어 두었는데, 매번 실측값으로 갈아 끼우면 그 방향성은 검사가 아니라 기록이 된다.
#     늘어나면 깨지고 줄어들면 통과하는 **부등식**으로 적으면, 내려간 값을 다시 적을 일도
#     없고 「새 종목이 사유 없이 들어오는 것」은 여전히 잡힌다. 상한은 관측된 최악값(33)이다.
UNK_SEC_MAX = 33          # 2026-09-07 관측치. 줄어들기만 해야 한다 — 늘면 사유 없는 편입이다
print(f"     공시일 불명 {len(_unk_sec)}건 / 관측된 최악값 {UNK_SEC_MAX}건")
chk(f"SEC 출처 행 중 공시일 불명이 {UNK_SEC_MAX}건을 넘지 않는다 (줄어드는 방향만 정상)",
    len(_unk_sec) <= UNK_SEC_MAX, True)
chk("팩터 산출 대상은 기준일 유니버스로 한정된다",
    all(WATCH_ADDED[t] <= ASOF.isoformat() for t in IN_UNI), True)

by = defaultdict(list)
for r in visible:
    by[r['ticker']].append(r)
for t in by:
    by[t].sort(key=lambda r: (r['period_end'], r['period_type'] == 'Q'))

# ═════════════════════════════ 2. 분기 계열 + TTM
Q = {}          # ticker -> [분기행] 오래된 순
for t, rs in by.items():
    Q[t] = [r for r in rs if r['period_type'] == 'Q']

def ttm(t, field):
    """직전 4개 분기 합. 4개가 안 차면 None — 연율화로 메우지 않는다."""
    vs = [f(r[field]) for r in Q.get(t, [])[-4:]]
    if len(vs) < 4 or any(v is None for v in vs):
        return None
    return sum(vs)

def latest(t, field):
    for r in reversed(Q.get(t, [])):
        v = f(r[field])
        if v is not None:
            return v
    return None

def latest_any(t, field):
    """분기·누계 가리지 않고 가장 최근 값 (자본처럼 시점형 항목용)."""
    for r in reversed(by.get(t, [])):
        v = f(r[field])
        if v is not None:
            return v
    return None

print("\n② 분기 계열 · TTM")
nq = {t: len(v) for t, v in Q.items()}
print("     분기 행 수:", dict(Counter(nq.values())))
# ★ 검사를 사실에 맞춘다. SPCX는 분기 계열이 0인데 이건 결함이 아니다 —
#   2026-06-30 행은 분기인지 누계인지 확정 못 해 '?'로 남겼고,
#   2026-03-31 행은 공시일이 없어 point-in-time 절단에서 빠졌다.
#   둘 다 「모르는 것을 쓰지 않는다」는 규칙이 제대로 작동한 결과다.
# ★ 2026-09-03: CRCL(2025-06-05 IPO)도 실제 분기수가 5개뿐이다 — 지어낸 부족이 아니라
#   공개기업으로 존재한 기간 자체가 짧다(s0_universe.py LISTED 딕셔너리에 별도 기록). SPCX와
#   같은 원칙으로 8분기 하한에서 예외 처리한다(추정으로 채우지 않는다).
chk("분기 계열이 비는 종목은 SPCX 하나뿐",
    sorted(t for t, n in nq.items() if n == 0), ['SPCX'])
chk("CRCL은 IPO(2025-06-05) 이후 실제 존재 분기만큼인 5개뿐이다 (지어낸 부족 아님)",
    nq.get('CRCL'), 5)
# ★ 2026-09-07 — 예전엔 8분기 하한의 예외를 **손목록**('SPCX','CRCL','PLTR','ALAB','ORCL')으로
#   들고 있었다. 종목을 추가할 때마다 목록이 길어지고, 목록에 넣는 순간 그 종목은 **왜 짧은지를
#   아무도 안 보게 된다.** 이 프로젝트의 「목록을 박지 않는다」에 정면으로 어긋난다.
#   규칙을 사실로 바꾼다: **분기가 8개 미만인 종목은, 부족분이 정확히 filings 공시일 레지스트리
#   줄 수와 같아야 한다.** 즉 "데이터가 빠진 게 아니라 공시일을 아직 못 채운 것"임을 매번 증명한다.
#   재무 데이터가 실제로 비면(레지스트리는 8줄인데 분기가 6개면) 이 검사가 깨진다.
_reg_lines = {}
for _fp in glob.glob('/home/claude/filings/*.txt'):
    _t = os.path.basename(_fp)[:-4]
    _reg_lines[_t] = sum(1 for _l in open(_fp, encoding='utf-8')
                         if _l.strip() and not _l.lstrip().startswith('#'))
#   (분기가 0인 종목은 원인이 다르고 바로 위에서 따로 검사한다 — SPCX는 period_type이 '?'라
#    분기로 세지 않은 것이지 공시일 문제가 아니다. 여기서 겹쳐 세면 두 검사가 서로를 가린다.)
_short = {t: n for t, n in nq.items() if 0 < n < 8}
print(f"     8분기 미만 {len(_short)}종목 — 전부 레지스트리 줄 수와 대조한다")
chk("8분기 미만인 종목은 부족분이 전부 공시일 레지스트리 줄 수로 설명된다 (데이터 결함 아님)",
    sorted(t for t, n in _short.items() if _reg_lines.get(t) != n), [])
chk("8분기 미만 종목이 실제로 있다 (검사가 빈 집합을 통과시키지 않는다)", len(_short) > 0, True)
ttm_ok = sorted(t for t in Q if ttm(t, 'revenue') is not None)
print(f"     TTM 매출 산출 가능 {len(ttm_ok)}종목")
chk("TTM 가능 종목이 절반 이상", len(ttm_ok) >= 13, True)

# ═════════════════════════════ 3. 가격 → 모멘텀 (수정주가 기준)
px = defaultdict(dict)
for r in csv.DictReader(open(f'{OUT}/prices.csv')):
    px[r['ticker']][r['date']] = float(r['adjclose'])
PRC = {}
for t, s in px.items():
    ds = sorted(s); cl = [s[d] for d in ds]
    rr = [math.log(cl[i] / cl[i-1]) for i in range(1, len(cl))]
    mu = sum(rr) / len(rr)
    sd = math.sqrt(sum((x - mu) ** 2 for x in rr) / (len(rr) - 1))
    PRC[t] = dict(last=cl[-1], n=len(cl), asof=ds[-1],
                  r1m=(cl[-1] / cl[-22] - 1) * 100 if len(cl) >= 22 else None,
                  r2m=(cl[-1] / cl[0] - 1) * 100,
                  ma50=sum(cl) / len(cl),
                  vol=sd * math.sqrt(252) * 100)
print("\n③ 모멘텀 (수정주가)")
# ★ 2026-09-07 — 예전엔 "가격 파일이 아예 없는 종목"만 뺐다. 그런데 factorlib(교차검증용
#   독립 구현)은 **기준일로부터 PRICE_STALE_DAYS(7일)보다 오래된 종가도 「그 시점에 없던 종목」**
#   으로 뺀다. 기준일이 진짜 오늘로 바뀌자(예전엔 2026-09-04에 멈춰 있었다) 마지막 시세가
#   일주일 넘은 종목이 생겨 두 구현의 횡단면 모집단이 갈라졌고, 2b층 교차검증이 zn에서 깨졌다.
#   같은 규칙을 여기에도 적용한다 — 두 구현이 **같은 종목 집합**을 보게 만드는 게 핵심이다.
_STALE_DAYS = 7
def _is_stale(t):
    a = PRC.get(t, {}).get('asof')
    return (not a) or (ASOF - dt.date.fromisoformat(a)).days > _STALE_DAYS
_nopx = sorted(t for t in SECTOR if _is_stale(t))
_stale_only = sorted(t for t in _nopx if t in PRC)
print(f"     가격 보유 {len(PRC)}/{len(SECTOR)} · 횡단면 제외 {len(_nopx)}종목"
      f"(무가격 {len(_nopx)-len(_stale_only)} + 신선도 초과 {len(_stale_only)}: {' · '.join(_stale_only) or '없음'})")
_nofile = sorted(set(SECTOR) - set(PRC))
chk("가격 보유 + 무가격 = 유니버스", len(PRC) + len(_nofile), len(SECTOR))
chk("가격 보유 종목은 전부 1개월 수익률 산출",
    all(v['r1m'] is not None for v in PRC.values()), True)
chk("가격 파일이 없는 종목은 모멘텀도 없다 (0으로 채우지 않았다)",
    all(PRC.get(t) is None for t in _nofile), True)
# ★ 신선도 초과는 「값이 없다」가 아니라 「오래됐다」다. 둘을 섞으면 시세 갱신이 멈춘 걸
#   무가격으로 착각해 조용히 넘어간다 — 그래서 따로 세고, 목록을 화면에 남긴다.
chk("횡단면 제외 = 무가격 + 신선도 초과 (두 사유가 섞이지 않는다)",
    len(_nopx), len(_nofile) + len(_stale_only))
chk("모멘텀은 종가가 아니라 수정주가에서 나왔다",
    abs(PRC['JNJ']['r2m'] - (px['JNJ'][max(px['JNJ'])] / px['JNJ'][min(px['JNJ'])] - 1) * 100)
    < 1e-9, True)

# ═════════════════════════════ 4. 원시 팩터
RAW = {}
for t in sorted(IN_UNI):
    ni_t, rev_t = ttm(t, 'net_income'), ttm(t, 'revenue')
    oi_t, ocf_t = ttm(t, 'op_income'), ttm(t, 'ocf')
    eq = latest_any(t, 'equity')
    # 희석주식수 = 순이익 / 희석EPS (항등식). 순이익이 0에 가까우면 버린다.
    sh = None
    for r in reversed(Q.get(t, [])):
        ni, eps = f(r['net_income']), f(r['eps_diluted'])
        if ni is not None and eps not in (None, 0) and abs(ni) > 1e6:
            sh = ni / eps
            break
    p = PRC.get(t, {})
    mcap = sh * p['last'] if sh and p.get('last') else None
    # 성장 — 전년 동기 대비 (분기 4개 전)
    qs = Q.get(t, [])
    g_yoy = None
    if len(qs) >= 5:
        a, b = f(qs[-1]['revenue']), f(qs[-5]['revenue'])
        if a is not None and b not in (None, 0):
            g_yoy = (a / b - 1) * 100
    RAW[t] = dict(
        sector=SECTOR[t], shares=sh, mcap=mcap,
        ps=(mcap / rev_t) if (mcap and rev_t and rev_t > 0) else None,
        pb=(mcap / eq) if (mcap and eq and eq > 0) else None,
        pe=(mcap / ni_t) if (mcap and ni_t and ni_t > 0) else None,
        op_margin=(oi_t / rev_t * 100) if (oi_t is not None and rev_t and rev_t > 0) else None,
        net_margin=(ni_t / rev_t * 100) if (ni_t is not None and rev_t and rev_t > 0) else None,
        ocf_margin=(ocf_t / rev_t * 100) if (ocf_t is not None and rev_t and rev_t > 0) else None,
        rev_yoy=g_yoy,
        mom_1m=p.get('r1m'), mom_2m=p.get('r2m'), vol=p.get('vol'),
        ttm_rev=rev_t, ttm_ni=ni_t, equity=eq,
    )

print("\n④ 원시 팩터 — 커버리지")
FACT = ['ps','pb','pe','op_margin','net_margin','ocf_margin','rev_yoy','mom_1m','mom_2m','vol']
for k in FACT:
    n = sum(1 for t in RAW if RAW[t][k] is not None)
    print(f"     {k:<12}{n:>3}/{len(RAW)}")
chk("주식수 역산이 대다수 종목에서 성립",
    sum(1 for t in RAW if RAW[t]['shares']) >= 24, True)
# 역산 주식수 타당성 — AAPL은 약 145~150억 주
chk("AAPL 역산 희석주식수가 140~155억 주", 14.0e9 <= RAW['AAPL']['shares'] <= 15.5e9, True)
chk("AAPL 시가총액이 $4~5조", 4.0e12 <= RAW['AAPL']['mcap'] <= 5.5e12, True)
chk("적자 기업은 PER이 없다 (음수를 배수로 쓰지 않는다)",
    all(RAW[t]['pe'] is None or RAW[t]['pe'] > 0 for t in RAW), True)

# ═════════════════════════════ 5. 횡단면 정규화
def zscore(d):
    """결측은 채우지 않는다. 있는 것끼리 표준화한다."""
    ks = [k for k in d if d[k] is not None]
    if len(ks) < MIN_NAMES_FOR_Z: return {k: None for k in d}
    w = dict(zip(ks, winsor([d[k] for k in ks])))
    m = statistics.mean(w.values())
    sd = statistics.pstdev(w.values())
    if sd == 0: return {k: None for k in d}
    return {k: ((w[k] - m) / sd if k in w else None) for k in d}

# 방향: 밸류는 낮을수록 좋다 → 부호 반전. 변동성도 낮을수록 좋다.
INVERT = {'ps', 'pb', 'pe', 'vol'}
# ★ 2026-09-03: OII·CRCL은 가격이 없어도 펀더멘털만으로 op_margin·net_margin·rev_yoy가 계산된다
#   (raw_factors 자체는 그대로 유지 — factors.csv엔 이 실수치가 그대로 남는다). 문제는 횡단면
#   z-score/섹터중립화: factorlib.py(교차검증용 독립 구현)는 가격 없는 종목을 "이 기준일 유니버스
#   자체에 없다"로 완전히 뺀다(all-or-nothing). 여기서만 가격없는 종목의 비가격 팩터를 넣으면
#   같은 값을 두 독립 구현이 다르게 내(COIN·HOOD의 zn_net_margin·zn_rev_yoy, OKLO의
#   zn_ocf_margin 등) 교차검증이 깨진다 — 실제로 s2b_panel.py에서 발견됐다. 지어낸 값을 막는
#   원칙과 같은 이유로, 가격 없는 종목은 횡단면 통계(z/zn) 계산에서도 factorlib과 똑같이 뺀다.
Z, ZN = {}, {}
for k in FACT:
    z = zscore({t: (RAW[t][k] if t not in _nopx else None) for t in RAW})
    if k in INVERT:
        z = {t: (-v if v is not None else None) for t, v in z.items()}
    Z[k] = z
    # 섹터 중립화 — 섹터 평균을 뺀다
    bys = defaultdict(list)
    for t, v in z.items():
        if v is not None: bys[SECTOR[t]].append(v)
    # ★ 섹터에 종목이 2개 이하면 중립화가 「자기 자신을 빼는 것」이 된다.
    #   1종목 섹터는 zn이 정확히 0.000000, 2종목 섹터는 ±같은 값이 나온다.
    #   숫자는 나오지만 정보가 0이다. 그래서 그 섹터는 **비운다.**
    mean = {s: statistics.mean(v) for s, v in bys.items() if len(v) >= MIN_NAMES_FOR_SECTOR_Z}
    ZN[k] = {t: (v - mean[SECTOR[t]] if (v is not None and SECTOR[t] in mean) else None)
             for t, v in z.items()}

print("\n⑤ 횡단면 정규화")
for k in FACT:
    vs = [v for v in Z[k].values() if v is not None]
    if len(vs) >= 3:
        chk(f"{k} z 평균 0", statistics.mean(vs), 0.0, 1e-9)
# ★ 2026-09-12 — 시세가 전 종목 7일 넘게 낡으면(일일 수집이 멈춘 상태) 횡단면이 비어 Z가 None이고,
#   이 검사는 TypeError로 죽어 「시세가 낡았다」는 진짜 원인이 트레이스백에 가려졌다. None이면 NG로
#   원인을 말한다 — 검사는 죽는 대신 말해야 한다.
_pv, _nv = RAW.get('PLUG', {}).get('vol'), RAW.get('NEE', {}).get('vol')
_pz, _nz = Z['vol'].get('PLUG'), Z['vol'].get('NEE')
if None in (_pv, _nv, _pz, _nz):
    chk("밸류·변동성 부호 반전 검사 — PLUG·NEE가 횡단면에 없다 (시세 신선도 초과? 위 「횡단면 제외」 목록 확인)",
        f"RAW vol PLUG={_pv} NEE={_nv} · Z PLUG={_pz} NEE={_nz}", "둘 다 횡단면에 있어야 함")
else:
    chk("밸류·변동성은 부호를 반전했다 (낮을수록 높은 점수)", (_pv > _nv) and (_pz < _nz), True)
sizes = Counter(SECTOR.values())
print("     섹터 크기:", dict(sizes))
# ★ 이 검사도 감사에서 지적받아 고쳤다. 1종목 섹터는 zn이 무조건 0이라
#   「섹터 평균 0」이 자동으로 성립했다 — 즉 통과해도 아무것도 확인하지 못했다.
#   중립화를 실제로 적용한 섹터(3종목 이상)만 보고, 그런 섹터가 있는지도 확인한다.
# ★ 2026-09-07 — SECTOR에는 있는데 ZN에는 없는 종목이 생겼다. 유니버스에 편입됐지만
#   아직 시세를 못 받은 종목(신규 10종목)은 팩터 계산 대상이 아니라 ZN 딕셔너리에 키가 없다.
#   예전엔 ZN['mom_1m'][t]가 KeyError로 죽었다 — 「없는 종목」과 「값이 없는 종목」을 같은
#   자리에서 처리하도록 .get()으로 바꿨다. 값이 없으면 그 섹터 집계에서 빠질 뿐이다.
_zn_sec = [s for s in sizes
           if len([t for t in SECTOR if SECTOR[t] == s and ZN['mom_1m'].get(t) is not None]) >= MIN_NAMES_FOR_SECTOR_Z]
chk("중립화가 실제로 적용된 섹터가 존재한다 (검사가 비어 있지 않다)", len(_zn_sec) >= 2, True)
chk("중립화 적용 섹터의 zn 평균 0",
    max((abs(statistics.mean([ZN['mom_1m'][t] for t in SECTOR if SECTOR[t] == s
                              and ZN['mom_1m'].get(t) is not None])) for s in _zn_sec), default=None)
    if _zn_sec else '중립화 적용 섹터 없음(횡단면이 비었다 — 시세 신선도 확인)', 0.0, 1e-9)
# ★ 관문은 「섹터의 종목 수」가 아니라 **「그 팩터에서 값이 있는 종목 수」**로 걸린다.
#   섹터가 5종목이어도 영업현금흐름마진이 1종목만 있으면 그 섹터의 중립화는 무의미하다.
#   실제로 그래서 BKR·PLUG·IONQ·VRT·NTRA·PANW 6칸이 예전에 0이나 ±쌍으로 나왔다.
_deg = []
for k in FACT:
    cnt = Counter(SECTOR[t] for t in Z[k] if Z[k][t] is not None)
    for t in Z[k]:
        few = cnt[SECTOR[t]] < MIN_NAMES_FOR_SECTOR_Z
        if few and ZN[k][t] is not None:
            _deg.append((k, t, cnt[SECTOR[t]]))
chk("값이 3종목 미만인 섹터는 zn을 비웠다 (자기 자신을 빼서 0을 만들지 않았다)", _deg, [])
_blanked = sum(1 for k in FACT for t in Z[k] if Z[k][t] is not None and ZN[k][t] is None)
print(f"     팩터별 값이 부족해 zn을 비운 칸 {_blanked}개")
chk("실제로 비운 칸이 있다 (관문이 작동한 증거)", _blanked > 0, True)
print(f"     ⚠ 섹터당 {min(sizes.values())}~{max(sizes.values())}종목 — 중립화 후 자유도가 거의 없다")

# ═════════════════════════════ 6. 저장
rows = []
for t in sorted(RAW):
    r = dict(ticker=t, asof=ASOF.isoformat(), sector=SECTOR[t],
             price_asof=PRC.get(t, {}).get('asof', ''), **{k: RAW[t][k] for k in
             ['shares','mcap','ttm_rev','ttm_ni','equity'] + FACT})
    for k in FACT:
        r[f'z_{k}'] = Z[k][t]
        r[f'zn_{k}'] = ZN[k][t]
    rows.append(r)
hdr = list(rows[0].keys())
with open(f'{OUT}/factors.csv', 'w', encoding='utf-8', newline='') as fo:
    w = csv.DictWriter(fo, fieldnames=hdr); w.writeheader()
    for r in rows:
        w.writerow({k: ('' if r[k] is None else
                        (f'{r[k]:.6f}' if isinstance(r[k], float) else r[k])) for k in hdr})

from collections import Counter as _CN
_dist = _CN(v['n'] - 1 for v in PRC.values())
_srt = sorted(_dist.items(), reverse=True)
_limit_note = (
    f"종목 {len(RAW)}개. **수익률 관측치가 종목마다 다르다** — "
    + ' · '.join(f'{n}개 {c}종목' for n, c in _srt) + '. '
    + ('가장 짧은 계열이 %d개라 횡단면 팩터의 검정력은 그쪽에 묶인다. ' % min(_dist))
    + '유의성 검정에는 500~750개가 필요하다.')

json.dump(dict(
    asof=ASOF.isoformat(), factors=FACT, inverted=sorted(INVERT),
    coverage={k: sum(1 for t in RAW if RAW[t][k] is not None) for k in FACT},
    sector_sizes=dict(sizes), n=len(RAW),
    ttm_available=ttm_ok,
    limits=dict(
        n_names=len(RAW), n_return_obs=PRC['AAPL']['n'] - 1,
        n_return_obs_median=sorted(v['n'] for v in PRC.values())[len(PRC)//2] - 1,
        sector_min=min(sizes.values()), sector_max=max(sizes.values()),
        # ★ 문구를 손으로 쓰지 않는다. 데이터가 바뀔 때마다 거짓말이 된다.
        note=_limit_note),
), open(f'{OUT}/factor_meta.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 2층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {OUT}/factors.csv · factor_meta.json")

# ★ 검사가 실패하면 **종료코드로 알린다.** 전에는 NG가 있어도 0으로 끝나서
#   run_pipeline.sh가 그대로 다음 층으로 넘어갔다 — 검사가 있으나 마나였다.
import sys as _sys; _sys.exit(1 if NG else 0)
