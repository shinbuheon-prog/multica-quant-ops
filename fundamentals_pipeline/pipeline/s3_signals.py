# -*- coding: utf-8 -*-
"""3층 — 시그널. 2층 z를 그룹별로 묶고(합성 팩터), 각 종목의 **자료 상태**를 따로 적는다.

★ 2026-09-18 복원본 — 원본은 컨테이너 초기화로 유실됐다

━━ 되찾은 것 (근거가 값으로 남아 있다) ━━
  · 그룹 5개와 이름 → 살아남은 통합 대시보드의 표 툴팁이 글자 그대로 적어 뒀다:
    "밸류 … · 퀄리티 … · 성장 … · 모멘텀 … · 저변동 …". 종목 배열에는 그 다섯이
    `fv·fq·fg·fm·fl`로, 그 평균이 `fs`로 박혀 있다.
  · 합성 = **원시 z의 그룹 내 평균**(zn이 아니다) → 화면값으로 검산했다.
      ALAB: (−1.811 + 0.370 + 3.179 + 0.143 − 0.896) ÷ 5 = 0.197 = 화면 fs 0.197
      AAPL: fv −1.205 ← (z_ps + z_pb) ÷ 2 (P/E 결측). 지금 데이터로 다시 계산하면 −1.203.
  · 그룹 구성 → AAPL의 `fq`가 화면에서 null인데, AAPL은 영업·순·영업현금흐름마진이
    셋 다 결측이다(0/3). 밸류 3 + 퀄리티 3 + 성장 1 + 모멘텀 2 + 저변동 1 = 2층 팩터 10종과
    정확히 맞아떨어진다.
  · comp_cov가 "가용/총" 문자열이라는 것 → `verify_pipeline.py` ⑥이 **모든** (티커,그룹)
    자리에서 "가용 0개면 comp가 반드시 None, 1개 이상이면 반드시 None이 아님"을 대조한다.
    결측을 0으로 채우면 그 검사가 깨진다 — 이 층의 정직성은 거기서 지켜진다.
  · queue의 `dev`(이격도) → verify ⑤가 화면의 `mo:` 값과 대조한다. 값의 크기(AAPL 28.2 ·
    ALAB 97.0)로 보아 **50일선이 아니라 보유 기간 전체 평균 대비 괴리**다(같은 회차 시트의
    「50일선괴리」는 AAPL +1.6%로 전혀 다른 수다 — 온톨로지의 「헷갈리는 짝」 그대로).

━━ 되찾지 못한 것 — 지어내지 않는다 ━━
  「신뢰도」는 **구조만** 남아 있다: 네 축(팩터커버리지·가격표본·재무신선도·데이터품질)의
  **기하평균**이고, 점수에 곱하지 않는다(뮤테이션 `conf_multiplied`가 그 금지를 지킨다).
  그런데 각 축을 0~1로 만드는 **환산 곡선**은 어디에도 없다. 살아남은 표는 상·하위
  6종목씩뿐이라 평평한 구간 밖의 점이 사실상 하나다(PATH: 재무경과 99일 → 0.97).
  그 한 점은 여러 식이 똑같이 지난다. 가격표본 축도 500→1.00, 0→0.00 두 점뿐이라
  분모가 250인지 500인지 가르지 못한다.
  그래서 **원자료만 담고 점수는 비운다.** 사용자 결정(2026-09-18): 「공란으로 남긴다」.
  곡선이 정해지면 `conf_rules`를 채우고 아래 conf_axes를 계산으로 바꾸면 된다 —
  그때까지 이 자리는 빈칸이고, 빈칸인 이유가 산출물에 적혀 있다.
"""
import csv, json, os, statistics, sys
import datetime as dt
from collections import defaultdict

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'

# 2층 팩터 10종을 다섯 그룹으로 묶는다. 이름과 구성 둘 다 화면에서 되찾은 것이다.
GROUPS = {
    '밸류':   ['ps', 'pb', 'pe'],
    '퀄리티': ['op_margin', 'net_margin', 'ocf_margin'],
    '성장':   ['rev_yoy'],
    '모멘텀': ['mom_1m', 'mom_2m'],
    '저변동': ['vol'],
}
CONF_AXES = ['팩터커버리지', '가격표본', '재무신선도', '데이터품질']
CONF_WHY = ('★ 유실 — 네 축의 0~1 환산 곡선이 남아 있지 않다. 구조(네 축의 기하평균, '
            '점수에 곱하지 않음)만 되찾았고 곡선은 살아남은 표 한 점으로 특정되지 않는다. '
            '지어내지 않고 비운다 — 원자료(n_px · fin_age_days · adj · 팩터 가용 수 · '
            '출처 구성)는 전부 담아 두었으므로 곡선이 정해지면 바로 채울 수 있다.')

OK = NG = 0
def chk(name, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        good = abs(a - b) <= tol; d = f"  (계산 {a} vs 기대 {b}, 허용 {tol})"
    else:
        good = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if good else "  NG ") + name + ("" if good else d))
    OK += good; NG += (not good)

def fl_(v):
    try:
        return float(v) if str(v).strip() else None
    except ValueError:
        return None


# ═════════════════════════════ 1. 적재 — 아래층 산출물만 읽는다
UNI = list(csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig')))
SECTOR = {r['ticker']: r['sector'] for r in UNI}
UMETA = json.load(open(f'{OUT}/universe_meta.json', encoding='utf-8'))
ASOF = UMETA['generated']
D0 = dt.date.fromisoformat(ASOF)
FMETA = json.load(open(f'{OUT}/factor_meta.json', encoding='utf-8'))
COV = json.load(open(f'{OUT}/coverage.json', encoding='utf-8'))
FAC = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/factors.csv', encoding='utf-8-sig'))}

print(f"① 적재 (기준일 {ASOF}) — 유니버스 {len(SECTOR)}종목 · 2층 팩터행 {len(FAC)}")
_all = [f for g in GROUPS.values() for f in g]
chk("그룹 구성이 2층 팩터 목록과 정확히 같다 (빠뜨리거나 더한 팩터가 없다)",
    sorted(_all), sorted(FMETA['factors']))
chk("그룹이 5개다 (화면 툴팁의 밸류·퀄리티·성장·모멘텀·저변동)", len(GROUPS), 5)
chk("한 팩터가 두 그룹에 들어가지 않는다", len(_all), len(set(_all)))
chk("2층 팩터행이 유니버스를 덮는다", sorted(FAC), sorted(SECTOR))

# 가격 — 관측치 수, 마지막 종가, 전체평균, 수정주가 여부
px = defaultdict(list)
adjq = {}
for r in csv.DictReader(open(f'{OUT}/prices.csv', encoding='utf-8-sig')):
    v = fl_(r['adjclose'])
    if v is not None:
        px[r['ticker']].append((r['date'], v))
        adjq[r['ticker']] = r['adj_quality']
PRC = {}
for t, rows in px.items():
    rows.sort()
    cl = [v for _, v in rows]
    mean = statistics.mean(cl)
    PRC[t] = dict(n=len(cl), date=rows[-1][0], last=cl[-1], mean=mean,
                  dev=(cl[-1] / mean - 1) * 100 if mean else None,
                  adj=adjq.get(t, ''))
print(f"     가격 보유 {len(PRC)}/{len(SECTOR)}종목")

# 재무 — 기준일까지 공시된 마지막 분기와 마지막 공시일
PIT = defaultdict(list)
for r in csv.DictReader(open(f'{OUT}/panel_pit.csv', encoding='utf-8-sig')):
    if r['known_date'] and r['known_date'] <= ASOF:
        PIT[r['ticker']].append(r)
FIN = {}
for t, rows in PIT.items():
    # ★ 「가장 최근 재무」는 **유형을 가리지 않는다.** 분기 행만 보면 최신이 누계(9M·반기)인
    #   종목에서 한 분기 낡은 날짜를 최신이라고 말하게 된다 — AAPL이 실제로 그랬다
    #   (최신 행 2026-06-27이 9M이라 2026-03-28을 최신으로 집었고, 공시 지연이 34일 대신
    #    125일로 나왔다). 지연은 그 행 자신의 lag_days를 쓴다. 다른 두 행에서 하나씩
    #   가져와 빼면 「어느 공시가 얼마나 늦었나」가 아니라 아무 뜻도 없는 수가 된다.
    last_row = max(rows, key=lambda r: (r['period_end'], r['known_date']))
    last_end = last_row['period_end']
    FIN[t] = dict(
        last_known=max(r['known_date'] for r in rows),
        last_period_end=last_end,
        last_period_type=last_row['period_type'],
        last_period_known=last_row['known_date'],
        last_lag_days=(int(last_row['lag_days']) if str(last_row.get('lag_days') or '').strip().lstrip('-').isdigit() else None),
        age_days=((D0 - dt.date.fromisoformat(last_end)).days if last_end else None),
        # ★ 「자동/비자동」만 센다. 대시보드의 「데이터품질 0.85 · 수기 판독 포함」이 어느
        #   출처까지 수기로 셌는지는 남아 있지 않다 — 그래서 원자료를 그대로 두고
        #   사람이 나중에 가를 수 있게만 한다(지어낸 분류를 끼워 넣지 않는다).
        n_auto=sum(1 for r in rows if r['provenance'].startswith('SEC XBRL')),
        n_rows=len(rows))
print(f"     공시일 있는 재무행 보유 {len(FIN)}종목 · 공시일 확보율 {COV['known_pct']}%")


# ═════════════════════════════ 2. 합성 팩터 — 그룹 내 z의 평균
print("\n② 합성 팩터 (밸류·퀄리티·성장·모멘텀·저변동)")
SIG = {}
for t in sorted(SECTOR):
    row = FAC.get(t, {})
    comp, cov = {}, {}
    for g, fs in GROUPS.items():
        vs = [fl_(row.get(f'z_{f}', '')) for f in fs]
        have = [v for v in vs if v is not None]
        cov[g] = f'{len(have)}/{len(fs)}'
        # ★ 없는 것을 0으로 채우지 않는다. 채우면 「평균이 0인 종목」과 「값이 없는 종목」이
        #   같은 수가 되어 구분이 사라진다 — verify ⑥이 모든 자리에서 이걸 대조한다.
        comp[g] = (statistics.mean(have) if have else None)
    avail = [v for v in comp.values() if v is not None]
    overall = statistics.mean(avail) if avail else None
    p = PRC.get(t)
    f = FIN.get(t)
    SIG[t] = dict(
        sector=SECTOR[t],
        comp=comp, comp_cov=cov, comp_overall=overall,
        conf={
            # ★ 점수 네 축은 비어 있다 — 위 머리말과 conf_rules 참고.
            'overall': None,
            **{a: None for a in CONF_AXES},
            # 원자료는 전부 담는다. 곡선이 정해지면 여기서 바로 계산된다.
            'n_px': (p['n'] if p else 0),
            'fin_age_days': (f['age_days'] if f else None),
            'adj': (p['adj'] if p else ''),
            'n_factors': sum(1 for g in GROUPS for _f in GROUPS[g]
                             if fl_(row.get(f'z_{_f}', '')) is not None),
            'n_factors_total': len(_all),
            'n_auto_rows': (f['n_auto'] if f else 0),
            'n_fin_rows': (f['n_rows'] if f else 0),
        },
        status={
            'last_known': (f['last_known'] if f else None),
            'last_period_end': (f['last_period_end'] if f else None),
            'last_period_type': (f['last_period_type'] if f else None),
            'last_period_known': (f['last_period_known'] if f else None),
            'last_lag_days': (f['last_lag_days'] if f else None),
            'px_date': (p['date'] if p else None),
            'px_flags': COV.get('price_flags', {}).get(t, []),
            'px_source': COV.get('price_source', {}).get(t, ''),
        },
    )

_n_comp = sum(1 for t in SIG if SIG[t]['comp_overall'] is not None)
print(f"     합성 산출 {_n_comp}/{len(SIG)}종목")
for g in GROUPS:
    print(f"     {g:<7} 값 있는 종목 {sum(1 for t in SIG if SIG[t]['comp'][g] is not None):>3}")

# 정직성 — verify ⑥과 같은 대조를 여기서 먼저 한다
_bad = []
for t in SIG:
    for g in GROUPS:
        n_avail = int(SIG[t]['comp_cov'][g].split('/')[0])
        v = SIG[t]['comp'][g]
        if (n_avail == 0) != (v is None):
            _bad.append(f'{t}/{g} cov={SIG[t]["comp_cov"][g]} comp={v}')
chk("팩터 결측을 0으로 채우지 않았다 (모든 티커·그룹 자리에서 cov와 comp의 결측이 일치)",
    sorted(_bad), [])
# 합성이 정말 「그룹 z의 평균」인지 한 종목을 손으로 다시 계산한다
_t = next((t for t in sorted(SIG) if SIG[t]['comp']['밸류'] is not None), None)
if _t:
    _vs = [fl_(FAC[_t][f'z_{f}']) for f in GROUPS['밸류']]
    _vs = [v for v in _vs if v is not None]
    chk(f"밸류 합성 재계산 ({_t})", SIG[_t]['comp']['밸류'], sum(_vs) / len(_vs), 1e-12)
    _av = [v for v in SIG[_t]['comp'].values() if v is not None]
    chk(f"종합 = 값이 있는 그룹 합성의 평균 ({_t})",
        SIG[_t]['comp_overall'], sum(_av) / len(_av), 1e-12)
else:
    chk("밸류 합성이 있는 종목이 하나는 있다 (위 재계산이 빈 검사가 아니다)", False, True)
chk("신뢰도 점수를 지어내지 않았다 (네 축과 overall이 전부 비어 있다)",
    sorted({str(SIG[t]['conf'][k]) for t in SIG for k in ['overall'] + CONF_AXES}), ['None'])


# ═════════════════════════════ 3. 이격도 대기열
print("\n③ 이격도 — 보유 기간 전체 평균 대비")
QUEUE = [dict(t=t, dev=round(PRC[t]['dev'], 4), price=round(PRC[t]['last'], 4),
              mean_price=round(PRC[t]['mean'], 4), n_px=PRC[t]['n'],
              px_date=PRC[t]['date'])
         for t in sorted(PRC) if PRC[t]['dev'] is not None]
QUEUE.sort(key=lambda q: -q['dev'])
print(f"     {len(QUEUE)}종목 · 최고 {QUEUE[0]['t']} {QUEUE[0]['dev']:+.1f}% "
      f"· 최저 {QUEUE[-1]['t']} {QUEUE[-1]['dev']:+.1f}%")
chk("이격도가 가격 보유 종목 수와 같다", len(QUEUE), len(PRC))
_q = QUEUE[0]
chk("이격도 재계산 (최상위 1종목)", _q['dev'],
    (PRC[_q['t']]['last'] / PRC[_q['t']]['mean'] - 1) * 100, 1e-4)
chk("가격이 없는 종목은 대기열에 없다 (0으로 채우지 않았다)",
    sorted(t for t in SECTOR if t not in PRC and any(q['t'] == t for q in QUEUE)), [])


# ═════════════════════════════ 4. 저장
_npx = sorted(v['n'] for v in PRC.values())
LIMITS = dict(
    n_names=len(SECTOR), n_priced=len(PRC),
    px_obs_min=(_npx[0] if _npx else 0), px_obs_median=(_npx[len(_npx) // 2] if _npx else 0),
    px_obs_max=(_npx[-1] if _npx else 0),
    known_pct=COV['known_pct'],
    note=(f'종목 {len(SECTOR)}개 중 가격 보유 {len(PRC)}개. 가격 관측치는 '
          f'{_npx[0] if _npx else 0}~{_npx[-1] if _npx else 0}개(중앙값 '
          f'{_npx[len(_npx)//2] if _npx else 0})로 종목마다 다르고, 합성 팩터는 그 차이를 '
          f'담지 못한다 — 같은 z라도 근거의 두께가 다르다. 그 두께를 재는 자리가 '
          f'「신뢰도」인데 **이번 회차는 비어 있다**(환산 곡선 유실, conf_rules 참고). '
          f'공시일 확보율 {COV["known_pct"]}%.'))

json.dump(dict(
    generated=ASOF,
    groups=list(GROUPS),
    group_factors={g: fs for g, fs in GROUPS.items()},
    inverted=FMETA['inverted'],
    conf_axes=CONF_AXES,
    conf_rules=CONF_WHY,
    signals=SIG,
    queue=QUEUE,
    limits=LIMITS,
), open(f'{OUT}/signals.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

chk("표본 한계가 산출물에 기록돼 있다", 'note' in LIMITS, True)
chk("신뢰도를 왜 비웠는지가 산출물에 적혀 있다", '유실' in CONF_WHY, True)
chk("모든 유니버스 종목이 signals에 있다 (9층 시트가 전 종목을 요구한다)",
    sorted(SIG), sorted(SECTOR))

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 3층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {OUT}/signals.json")
print("  ⚠ 「신뢰도」는 이번 회차 비어 있습니다 — 환산 곡선이 유실됐고 지어내지 않았습니다.")
sys.exit(1 if NG else 0)
