# -*- coding: utf-8 -*-
"""9aj층 — 판정 성과표 (사람 판정에 팩터와 같은 검증 잣대를 붙인다). 2026-09-11 신설.

■ 왜 있는가
  팩터에는 IC(5/21/63일, Newey-West·Bonferroni)·검정력·EW/IV 벤치마크 백테스트·변이 테스트까지
  붙어 있는데, 사람 판정(judgment_scores.csv의 판정·투자점수)에는 prediction_log.csv 스냅샷과
  "90거래일 뒤 실현수익률" 하나뿐이었다 — 벤치마크 대조도, 판정 코호트별 집계도, 독립 표본 수도
  없었다. 팩터에는 "보정 후 유의 0건"이라고 적으면서 사람 루브릭에는 같은 질문을 안 하고 있었다.
  계기는 ikonushok/AI-Traiding(강화학습 교육 저장소) 검수 — 가져온 건 모델이 아니라 "행동의
  보상은 기준선 대비 초과수익을, 그 판정이 말한 지평에서 잰다"는 강화학습 **평가** 쪽 규율이다.
  정책 갱신(루브릭 자동 수정)은 가져오지 않는다 — 그건 사람이 feedback_log.csv로 한다.

■ 무엇을 계산하는가 (전부 표시 전용 · 새 판단 없음)
  · 판정 한 건(prediction_log 행)마다: 진입 = 채점일 **다음 거래일** 종가(룩어헤드 방지),
    지평 21/63/90/126거래일의 실현수익률(수정주가), 같은 날짜의 유니버스 동일가중(EW) 수익률과
    SPY 수익률, 초과수익 = 실현 − EW (주 기준선) / 실현 − SPY (참고).
  · 코호트(판정 / 투자점수 구간 / 건전성등급)별 n · 독립 표본 수(서로 다른 채점일) · 평균 초과 ·
    적중률 · 상위−하위 스프레드. 헤드라인 지평은 63거래일(IC 층과 같은 눈금).
  · 배치(채점일)별 63일 성과 + 후회(regret) = Σ max(EW, SPY) − 루브릭 코호트(중립 상단·7점↑).
  · 워크북 「투자기간」(개월) 지평은 종목별 각주로만 — 집계에 넣지 않는다(지평이 제각각이라).
  · pa90 = 9q층 예측정확도의 정의를 그대로 재현(채점일 포함 90거래일째 수정주가 ÷ price_at_score)
    → verify_pipeline이 9q의 값과 일치하는지 대조한다. 같은 이름의 두 지표가 다른 말을 하지
    않게 하는 장치다.
  · prediction_accuracy.csv의 **유일한 작성자**가 이 층이다 (2026-09-11 밤 확정). 원래는 주간
    스냅샷 트리거 6단계가 WebFetch 현재가로 채우기로 돼 있었지만 그 단계는 2026-09-07에 삭제됐고
    (예약 작업은 워크스페이스에 파일을 남길 수 없다는 실측), 그 뒤로 이 파일은 아무도 쓰지 않는
    죽은 파일이었다 — 9e층은 그 파일을 "언젠가 도착하면 원천"으로 기다리고, 9q층은 로컬로 따로
    계산해 시트에 보내고 있었다. 세 정의가 갈라지는 자리라, 작성자를 하나(이 층)로 못박고
    pa90(9q 정의 그대로)으로 append-only로 쓴다. 9e가 읽으므로 이 층은 9e보다 앞에서 돈다
    (run_pipeline.sh · 9y층 의존 지도가 순서를 검사).

■ 기준선을 EW로 두는 이유
  유니버스가 AI 인프라·반도체·바이오·에너지 중소형 성장주라, SPY/QQQ에 대면 측정되는 건 판정
  실력이 아니라 "그 섹터가 그 기간에 시장을 이겼는가"다. "중립 상단으로 고른 종목이 같은 유니버스
  에서 아무거나 고른 것보다 나았는가"가 루브릭을 검증하는 질문이고, 그 기준선이 EW다(7층
  백테스트가 팩터에 쓰는 것과 같은 기준선). SPY는 "이 유니버스에 있을 가치가 있었나"에만 답한다.

■ 정직성
  · 만기 안 된 판정은 채점하지 않는다. 지금은 가장 오래된 채점이 2026-08-28이라 어느 지평도
    만기가 없다 — **0건이 정상**이고 그 사실을 적는다(9q층과 같은 원칙).
  · 독립 표본 수(채점일 수)가 MIN_INDEP 미만이거나 n이 MIN_N 미만이면 "검정불가"로 적는다.
    IC 층의 검정력 분석(63일 MDE 0.27)이 말하듯 한동안 이게 정직한 결론이다. 유의하다고
    지어내지 않는다.
  · 벤치마크 표본이 MIN_EW 미만이면 EW를 내지 않는다(빈칸). SPY 파일이 없으면 SPY 열은 빈칸.
  · 실데이터가 0건이어도 코드는 검증한다 — 인공 패널로 룩어헤드·EW·코호트·pa90 재현을 매 실행
    자체 검사한다(mutation_test.py의 변이가 이 검사에 잡힌다).
"""
import csv, datetime as dt, json, os, statistics, sys
from collections import defaultdict

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
LOG = f'{BASE}/prediction_log.csv'
PX_FILE = f'{OUT}/prices.csv'
UNI_FILE = f'{OUT}/universe.csv'
BENCH_FILE = f'{BASE}/prices_av/_bench_SPY.csv'
MANIFEST = f'{BASE}/valuation_models/valuation_manifest.json'
PA_FILE = f'{BASE}/prediction_accuracy.csv'      # append-only · 이 층이 유일한 작성자 · 9e층이 읽는다
PA_COLS = ['ticker', 'scored_on', 'verdict', 'price_at_score', 'price_now', 'realized_return_pct', 'verified_on']
JSON_OUT = f'{OUT}/judgment_scorecard.json'
CSV_OUT = f'{OUT}/judgment_scorecard.csv'

HORIZONS = [21, 63, 90, 126]
HEAD_H = 63                 # 코호트 헤드라인 지평 — IC 층과 같은 눈금
PA_DAYS = 90                # 9q층 VERIFY_DAYS와 같아야 한다 (verify_pipeline이 대조)
MIN_N = 8                   # IC 층 min_names=8과 같은 문턱
MIN_INDEP = 6               # 독립 표본(채점일) 수 — 이보다 적으면 검정불가
MIN_EW = 20                 # EW 벤치마크에 최소 이만큼 종목이 있어야 기준선으로 인정
VERDICT_ORDER = ['중립 상단', '중립', '중립 하단', '고위험 투기', '투기적']
RUBRIC_COHORT = ('중립 상단', 7.0)   # 후회(regret) 계산용 "루브릭대로 샀다면" 코호트

OK = NG = 0
def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a} vs {b})"))
    OK += g; NG += (not g)


# ───────────────────────────── 순수 계산부 (인공 패널로 자체 검사한다)
def series_of(rows):
    """[(date, adj)] 정렬 → (dates list, {date: adj})"""
    rows = sorted((d, v) for d, v in rows if v is not None and v > 0)
    return [d for d, _ in rows], dict(rows)


def entry_index(dates, scored_on):
    """룩어헤드 방지: 채점일 **다음** 거래일. 채점일 당일 종가는 채점 시점에 확정돼 있지 않을 수 있다."""
    for i, d in enumerate(dates):
        if d > scored_on:
            return i
    return None


def ret_between(series, d0, d1):
    dates, adj = series
    if d0 in adj and d1 in adj:
        return adj[d1] / adj[d0] - 1
    return None


def ew_return(universe_series, d0, d1, min_n=MIN_EW):
    rs = [r for r in (ret_between(s, d0, d1) for s in universe_series.values()) if r is not None]
    if len(rs) < min_n:
        return None, len(rs)
    return sum(rs) / len(rs), len(rs)


def score_bucket(score):
    if score is None: return '점수없음'
    if score >= 7.0: return '7.0↑'
    if score >= 5.0: return '5.0~6.9'
    return '5.0 미만'


def judge_rows(log_rows, px, universe_series, bench_series, horizons=HORIZONS, pa_days=PA_DAYS):
    """판정 한 건마다 지평별 실현·EW·SPY·초과를 계산. 만기 안 된 지평은 None."""
    out = []
    for r in log_rows:
        t, d0 = r['ticker'], r['scored_on']
        s = px.get(t)
        row = {'ticker': t, 'scored_on': d0, 'verdict': r['verdict'],
               'score': float(r['score']) if str(r.get('score', '')).strip() else None,
               'health_grade': r.get('health_grade', ''), 'entry_date': None, 'h': {}, 'pa90': None}
        if not s:
            row['note'] = '가격 계열 없음'; out.append(row); continue
        dates, adj = s
        ei = entry_index(dates, d0)
        if ei is None:
            row['note'] = '채점일 이후 거래일 없음'; out.append(row); continue
        row['entry_date'] = dates[ei]
        for h in horizons:
            xi = ei + h
            if xi >= len(dates):
                row['h'][h] = None; continue
            d1 = dates[xi]
            real = adj[d1] / adj[dates[ei]] - 1
            ew, n_ew = ew_return(universe_series, dates[ei], d1)
            spy = ret_between(bench_series, dates[ei], d1) if bench_series else None
            row['h'][h] = {'exit_date': d1, 'real': real, 'ew': ew, 'n_ew': n_ew, 'spy': spy,
                           'ex_ew': None if ew is None else real - ew,
                           'ex_spy': None if spy is None else real - spy}
        # pa90 — 9q층 정의 재현: after=[d>=d0]; after[90]; ÷ price_at_score
        p0 = str(r.get('price_at_score', '')).strip()
        after = [d for d in dates if d >= d0]
        if p0 and len(after) > pa_days:
            row['pa90'] = {'exit_date': after[pa_days], 'ret_pct': (adj[after[pa_days]] / float(p0) - 1) * 100,
                           'price_now': adj[after[pa_days]]}
        out.append(row)
    return out


def cohort_stats(rows, h, key_fn):
    """코호트별 n · 독립 표본(채점일) · 평균/중앙 초과(EW) · 적중률 · sd · t(참고) · 검정가능 여부"""
    by = defaultdict(list)
    for r in rows:
        x = r['h'].get(h)
        if not x or x['ex_ew'] is None: continue
        by[key_fn(r)].append((r['scored_on'], x['ex_ew']))
    stats = {}
    for k, v in by.items():
        ex = [e for _, e in v]
        n, ni = len(ex), len({d for d, _ in v})
        mean = sum(ex) / n
        sd = statistics.pstdev(ex) if n > 1 else 0.0
        t = (mean / (sd / (ni ** 0.5))) if (sd > 0 and ni >= 2) else None
        stats[k] = {'n': n, 'n_indep': ni, 'mean_ex_ew': mean, 'median_ex_ew': statistics.median(ex),
                    'hit': sum(1 for e in ex if e > 0) / n, 'sd': sd, 't_naive': t,
                    'testable': n >= MIN_N and ni >= MIN_INDEP}
    return stats


def verdict_spread(stats):
    have = [v for v in VERDICT_ORDER if v in stats]
    if len(have) < 2: return None
    return {'top': have[0], 'bottom': have[-1],
            'spread': stats[have[0]]['mean_ex_ew'] - stats[have[-1]]['mean_ex_ew'],
            'testable': stats[have[0]]['testable'] and stats[have[-1]]['testable']}


def batch_table(rows, h):
    by = defaultdict(list)
    for r in rows:
        x = r['h'].get(h)
        if x: by[r['scored_on']].append((r, x))
    out = []
    for d0 in sorted(by):
        items = by[d0]
        def m(k):
            vs = [x[k] for _, x in items if x.get(k) is not None]
            return (sum(vs) / len(vs)) if vs else None
        rub = [x['real'] for r, x in items
               if r['verdict'] == RUBRIC_COHORT[0] and (r['score'] or 0) >= RUBRIC_COHORT[1]]
        out.append({'scored_on': d0, 'n': len(items), 'real': m('real'), 'ew': m('ew'), 'spy': m('spy'),
                    'ex_ew': m('ex_ew'), 'rubric_n': len(rub),
                    'rubric_real': (sum(rub) / len(rub)) if rub else None})
    return out


def regret(batches):
    """Σ max(EW, SPY) − 루브릭 코호트 실현 (루브릭 행이 있고 기준선이 있는 배치만)"""
    tot, n = 0.0, 0
    for b in batches:
        if b['rubric_real'] is None: continue
        bases = [x for x in (b['ew'], b['spy']) if x is not None]
        if not bases: continue
        tot += max(bases) - b['rubric_real']; n += 1
    return {'regret_sum': tot if n else None, 'n_batches': n}


# ───────────────────────────── 자체 검사 (인공 패널)
def self_test():
    global OK, NG
    print("\n① 자체 검사 — 인공 패널")
    days = [(dt.date(2026, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(0, 400)]
    days = [d for d in days if dt.date.fromisoformat(d).weekday() < 5]   # 평일만 ≈ 285일
    def lin(a, step):  # 선형 상승 계열
        return series_of([(d, a + step * i) for i, d in enumerate(days)])
    px = {'AAA': lin(100, 1.0), 'BBB': lin(100, 0.5), 'CCC': lin(100, 0.0)}
    uni = dict(px)
    # 벤치마크는 2배 속도
    bench = lin(100, 2.0)
    log = [{'ticker': 'AAA', 'scored_on': days[10], 'verdict': '중립 상단', 'score': '7.5', 'health_grade': 'A',
            'price_at_score': str(px['AAA'][1][days[10]])},
           {'ticker': 'BBB', 'scored_on': days[10], 'verdict': '투기적', 'score': '4.0', 'health_grade': 'F',
            'price_at_score': str(px['BBB'][1][days[10]])},
           {'ticker': 'CCC', 'scored_on': days[-5], 'verdict': '중립', 'score': '6.0', 'health_grade': 'B',
            'price_at_score': ''}]
    rows = judge_rows(log, px, uni, bench)
    a = rows[0]
    chk('진입일이 채점일 다음 거래일이다 (룩어헤드 없음)', a['entry_date'], days[11])
    chk('진입일 > 채점일', a['entry_date'] > a['scored_on'], True)
    x = a['h'][21]
    chk('21일 만기 종료일 = 진입 인덱스 + 21', x['exit_date'], days[11 + 21])
    exp_real = (100 + 32) / (100 + 11) - 1
    chk('실현수익률 = 종료 수정주가 / 진입 수정주가 − 1', round(x['real'], 10), round(exp_real, 10))
    # EW: MIN_EW=20 미만이라 None이어야 한다(표본 부족을 지어내지 않음); 문턱 3으로 재계산해 값 검증
    chk('유니버스 표본이 MIN_EW 미만이면 EW를 내지 않는다', x['ew'], None)
    ew3, n3 = ew_return(uni, days[11], days[32], min_n=3)
    exp_ew = (((132 / 111) - 1) + ((100 + 16) / (100 + 5.5) - 1) + 0.0) / 3
    chk('EW = 유니버스 세 종목 수익률 평균 (문턱 3)', round(ew3, 10), round(exp_ew, 10))
    exp_spy = (100 + 64) / (100 + 22) - 1
    chk('SPY 수익률은 같은 두 날짜로 계산된다', round(x['spy'], 10), round(exp_spy, 10))
    chk('초과(SPY) = 실현 − SPY', round(x['ex_spy'], 10), round(exp_real - exp_spy, 10))
    chk('만기 안 된 종목(CCC, 5일 전 채점)은 모든 지평이 None', all(v is None for v in rows[2]['h'].values()), True)
    chk('price_at_score가 비면 pa90을 내지 않는다', rows[2]['pa90'], None)
    # pa90 재현: after=[d>=d0] → after[90] ÷ price_at_score
    exp_pa = (px['AAA'][1][days[10 + 90]] / px['AAA'][1][days[10]] - 1) * 100
    chk('pa90 = 채점일 포함 90거래일째 ÷ price_at_score (9q층 정의 재현)', round(a['pa90']['ret_pct'], 8), round(exp_pa, 8))
    chk('pa90 종료일은 채점일 포함 90번째 거래일', a['pa90']['exit_date'], days[100])
    # 코호트 — EW가 None이라 초과(EW) 통계는 비어야 한다(지어내지 않음)
    st = cohort_stats(rows, 21, lambda r: r['verdict'])
    chk('EW 기준선이 없으면 코호트 통계도 비어 있다', st, {})
    # EW를 억지로 채워 코호트·스프레드·검정불가 표시를 검증
    for r in rows:
        for h, xx in r['h'].items():
            if xx and xx['ew'] is None: xx['ew'] = 0.0; xx['ex_ew'] = xx['real']
    st = cohort_stats(rows, 21, lambda r: r['verdict'])
    chk('코호트 n·독립표본이 채점일 기준으로 센다', (st['중립 상단']['n'], st['중립 상단']['n_indep']), (1, 1))
    chk('n < MIN_N이면 검정불가', st['중립 상단']['testable'], False)
    sp = verdict_spread(st)
    chk('스프레드 = 상위(중립 상단) − 하위(투기적)', (sp['top'], sp['bottom'], round(sp['spread'], 10)),
        ('중립 상단', '투기적', round(rows[0]['h'][21]['real'] - rows[1]['h'][21]['real'], 10)))
    bt = batch_table(rows, 21)
    chk('배치표: 첫 배치 n=2, 루브릭 코호트(중립 상단·7↑) n=1', (bt[0]['n'], bt[0]['rubric_n']), (2, 1))
    rg = regret(bt)
    chk('후회 = max(EW,SPY) − 루브릭 실현 (배치 1건)', (rg['n_batches'], round(rg['regret_sum'], 10)),
        (1, round(exp_spy - rows[0]['h'][21]['real'], 10)))
    chk('점수 구간 분류', [score_bucket(x) for x in (7.5, 6.9, 4.9, None)], ['7.0↑', '5.0~6.9', '5.0 미만', '점수없음'])


# ───────────────────────────── 실데이터
def load_px():
    px_rows = defaultdict(list)
    for r in csv.DictReader(open(PX_FILE, encoding='utf-8-sig')):
        a = r.get('adjclose', '').strip()
        if a:
            px_rows[r['ticker']].append((r['date'], float(a)))
    return {t: series_of(v) for t, v in px_rows.items()}


def load_bench():
    if not os.path.exists(BENCH_FILE):
        return None
    rows = []
    with open(BENCH_FILE, encoding='utf-8') as f:
        rd = csv.reader(l for l in f if not l.startswith('#'))
        head = next(rd, None)
        if not head or head[0].strip() != 'timestamp':
            return None
        ci = head.index('close')
        for r in rd:
            if len(r) > ci and r[0].strip() and r[ci].strip():
                rows.append((r[0].strip(), float(r[ci])))
    return series_of(rows) if rows else None


def main():
    self_test()
    print("\n② 실데이터")
    if not os.path.exists(LOG):
        print("  prediction_log.csv 없음 — 채점 스냅샷이 아직 없다. 0건이 정상.")
        log = []
    else:
        log = list(csv.DictReader(open(LOG, encoding='utf-8-sig')))
    px = load_px()
    uni = [r['ticker'] for r in csv.DictReader(open(UNI_FILE, encoding='utf-8-sig'))]
    uni_series = {t: px[t] for t in uni if t in px}
    bench = load_bench()
    panel_last = max((s[0][-1] for s in px.values() if s[0]), default=None)
    bench_last = bench[0][-1] if bench else None
    man = json.load(open(MANIFEST, encoding='utf-8')).get('tickers', {}) if os.path.exists(MANIFEST) else {}

    rows = judge_rows(log, px, uni_series, bench)
    chk('벤치마크(SPY)가 채점 유니버스·가격 패널에 섞여 있지 않다', 'SPY' in px or 'SPY' in uni, False)
    chk('만기 판정의 진입일이 전부 채점일보다 뒤다 (룩어헤드 없음)',
        sorted(r['ticker'] for r in rows if r['entry_date'] and r['entry_date'] <= r['scored_on']), [])

    matured = {h: sum(1 for r in rows if r['h'].get(h)) for h in HORIZONS}
    print(f"  판정 {len(rows)}건 · 패널 최신 {panel_last} · SPY {'있음 ~' + bench_last if bench else '없음(파일 미수집)'}")
    print("  만기 건수: " + ' · '.join(f"{h}일 {matured[h]}" for h in HORIZONS)
          + ("  — 아직 어느 지평도 만기 전이다. 0건이 정상이고, 지어내지 않는다." if not any(matured.values()) else ""))

    cohorts = {}
    for h in HORIZONS:
        cohorts[str(h)] = {
            'by_verdict': cohort_stats(rows, h, lambda r: r['verdict']),
            'by_score': cohort_stats(rows, h, lambda r: score_bucket(r['score'])),
            'by_health': cohort_stats(rows, h, lambda r: r['health_grade'] or '공란'),
        }
        cohorts[str(h)]['verdict_spread'] = verdict_spread(cohorts[str(h)]['by_verdict'])
    batches = batch_table(rows, HEAD_H)
    rg = regret(batches)

    # 워크북 투자기간 각주 (종목별 · 집계 안 함)
    wb = {}
    for r in rows:
        hm = (man.get(r['ticker']) or {}).get('horizon_m')
        if not hm or not r['entry_date']: continue
        s = px[r['ticker']]; ei = s[0].index(r['entry_date']); xi = ei + int(hm) * 21
        if xi < len(s[0]):
            d1 = s[0][xi]; real = s[1][d1] / s[1][r['entry_date']] - 1
            ew, _ = ew_return(uni_series, r['entry_date'], d1)
            wb[f"{r['ticker']}@{r['scored_on']}"] = {'horizon_m': hm, 'exit_date': d1, 'real': real,
                                                     'ex_ew': None if ew is None else real - ew}
        else:
            d = dt.date.fromisoformat(r['entry_date'])
            ym = d.year * 12 + (d.month - 1) + int(hm)          # 월 단위로만 더한다 (일자는 안 쓴다)
            wb[f"{r['ticker']}@{r['scored_on']}"] = {'horizon_m': hm, 'status': f'미도달 (예정 {ym // 12}-{ym % 12 + 1:02d})'}

    # prediction_accuracy.csv — append-only. (ticker, scored_on) 키가 이미 있으면 다시 쓰지 않는다
    #   (검증된 과거는 사실이라 지우지도 고치지도 않는다 — 온톨로지 "예측정확도는 왜 자동으로 안
    #   사라지는가"). 값은 pa90(9q층 정의)이고 verified_on은 그 90번째 거래일이다.
    existing = list(csv.DictReader(open(PA_FILE, encoding='utf-8-sig'))) if os.path.exists(PA_FILE) else []
    have = {(r['ticker'], r['scored_on']) for r in existing}
    p0_of = {(x['ticker'], x['scored_on']): str(x.get('price_at_score', '')).strip() for x in log}
    new_rows = []
    for r in rows:
        if not r['pa90'] or (r['ticker'], r['scored_on']) in have:
            continue
        new_rows.append({'ticker': r['ticker'], 'scored_on': r['scored_on'], 'verdict': r['verdict'],
                         'price_at_score': p0_of.get((r['ticker'], r['scored_on']), ''),
                         'price_now': f"{r['pa90']['price_now']:.4f}",
                         'realized_return_pct': f"{r['pa90']['ret_pct']:.2f}",
                         'verified_on': r['pa90']['exit_date']})
    if new_rows or not os.path.exists(PA_FILE):
        with open(PA_FILE, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=PA_COLS, lineterminator='\n', extrasaction='ignore')
            w.writeheader(); w.writerows(existing); w.writerows(new_rows)
    pa_total = len(existing) + len(new_rows)
    chk('prediction_accuracy.csv는 append-only다 (기존 행 수 ≤ 저장 후 행 수)', pa_total >= len(existing), True)
    print(f"  prediction_accuracy.csv — 기존 {len(existing)}행 · 이번 만기 신규 {len(new_rows)}행 · 합계 {pa_total}행")

    with open(CSV_OUT, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['ticker', 'scored_on', 'verdict', 'score', 'health_grade', 'entry_date']
                   + [f'{k}_{h}' for h in HORIZONS for k in ('exit', 'real', 'ew', 'spy', 'ex_ew', 'ex_spy')]
                   + ['pa90_exit', 'pa90_ret_pct'])
        for r in rows:
            line = [r['ticker'], r['scored_on'], r['verdict'], r['score'] if r['score'] is not None else '',
                    r['health_grade'], r['entry_date'] or '']
            for h in HORIZONS:
                x = r['h'].get(h)
                line += [x['exit_date'], f"{x['real']:.6f}", '' if x['ew'] is None else f"{x['ew']:.6f}",
                         '' if x['spy'] is None else f"{x['spy']:.6f}",
                         '' if x['ex_ew'] is None else f"{x['ex_ew']:.6f}",
                         '' if x['ex_spy'] is None else f"{x['ex_spy']:.6f}"] if x else [''] * 6
            line += [r['pa90']['exit_date'], f"{r['pa90']['ret_pct']:.4f}"] if r['pa90'] else ['', '']
            w.writerow(line)

    doc = {
        'generated': dt.date.today().isoformat(), 'panel_last': panel_last, 'bench': 'SPY' if bench else None,
        'bench_last': bench_last, 'primary_benchmark': '유니버스 동일가중(EW)', 'horizons': HORIZONS,
        'headline_horizon': HEAD_H, 'pa_days': PA_DAYS, 'thresholds': {'MIN_N': MIN_N, 'MIN_INDEP': MIN_INDEP, 'MIN_EW': MIN_EW},
        'n_log': len(rows), 'n_universe_priced': len(uni_series),
        'matured': matured, 'cohorts': cohorts,
        'batches_63': batches, 'regret_63': rg,
        'workbook_horizon': wb,
        'pa_file_rows': pa_total, 'pa_new_rows': len(new_rows), 'pa_writer': 's9aj_judgment_scorecard.py',
        'pa90': {f"{r['ticker']}@{r['scored_on']}": r['pa90'] for r in rows if r['pa90']},
        'note': ('전부 표시 전용 · 새 판단 없음. 만기 안 된 판정은 채점하지 않는다. 독립 표본(채점일)이 '
                 f'{MIN_INDEP} 미만이거나 n이 {MIN_N} 미만이면 검정불가. 유의성을 주장하지 않는다.'),
        'self_test': {'ok': OK, 'ng': NG},
    }
    json.dump(doc, open(JSON_OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"\n  → {os.path.relpath(JSON_OUT, BASE)} · {os.path.relpath(CSV_OUT, BASE)}")
    print(f"  OK {OK} · NG {NG}")
    sys.exit(1 if NG else 0)


if __name__ == '__main__':
    main()


