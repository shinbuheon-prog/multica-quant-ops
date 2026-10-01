# -*- coding: utf-8 -*-
"""9ad층 — 매크로 국면 표시: macro_series.csv(AV 경제지표 사본)에서 「지금 어디쯤인가」를 계산만 한다.

★ 왜 만들었나 (2026-09-08, LEI v1)
  사용자가 LEI(경기선행지수) 주요 항목 — ISM 신규주문·주간 실업수당 청구·S&P500·소비자 기대·
  신규주택허가 — 의 자동화를 물었다. 무료로 받을 수 있는 것과 없는 것이 갈린다(macro_collect.py 참고).
  이 층은 **받을 수 있는 것만** 읽어 방향·기울기·역전 여부를 표로 만든다. 못 받는 항목은 「미수집 · 출처」로
  자리만 잡는다 — 빈 값이 지어낸 값보다 낫다.

★ 이 층이 하는 일 / 하지 않는 일
  · 한다: 시리즈별 최신값·전월비·3개월 전 대비·12개월 전 대비, 10y-3m 스프레드(역전 여부), CPI 전년비,
    실질 연방기금금리(= 연방기금금리 - CPI 전년비), 실업률 3개월 평균의 12개월 저점 대비 상승폭
    (Sahm 규칙의 입력값 — 규칙의 0.5%p 문턱은 원저자의 것이고 이 시스템의 판단이 아니다).
  · 하지 않는다: 종합 점수·국면 판정(「경기 침체」 같은 라벨)·종목 점수 조정·비중 조정. 표시만 한다,
    새 판단은 안 만든다. 사람이 이 표를 보고 판단하며, 판단은 core_watch.csv memo나 golden_questions에 적는다.

★ 신선도 (sla.json)
  · MACRO_FETCH_STALE_DAYS — fetched_on(세션이 MCP로 받은 날)로부터 45일. 넘기면 「⚠갱신 필요」.
  · MACRO_OBS_STALE_DAYS  — 시리즈별 최신 관측월로부터 93일. 넘기면 그 행에 「⚠낡음」.
  파일이 없으면 죽지 않고 빈 결과(있음=false)를 낸다 — 대시보드는 「미수집」으로 그린다.
"""
import csv
import datetime as dt
import json
import os
import sys
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'
SRC = f'{BASE}/macro_series.csv'
DST = f'{OUT}/macro_latest.json'
MACRO_FETCH_STALE_DAYS = 45
MACRO_OBS_STALE_DAYS = 93

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g
    NG += (not g)


def _month_add(d, k):
    y, m = d.year, d.month + k
    while m > 12:
        y, m = y + 1, m - 12
    while m < 1:
        y, m = y - 1, m + 12
    return dt.date(y, m, 1)


def _at(series, d):
    """해당 월의 값. 결측('')이면 None — 다른 달로 대신하지 않는다."""
    v = series.get(d)
    return None if v in (None, '') else float(v)


def _pct(a, b):
    return None if a is None or b in (None, 0) else round((a / b - 1) * 100, 2)


def _diff(a, b):
    return None if a is None or b is None else round(a - b, 2)


def _arrow(x, flat=0.0):
    if x is None:
        return '·'
    return '↑' if x > flat else ('↓' if x < -flat else '→')


def _latest_or_none(ser):
    """ser({날짜: 값}) 안에서 값이 있는 가장 최근 날짜. 하나도 없으면 None (지어내지 않는다).

    ★ 2026-09-09 코덱스 코드감사 warning 수정 — 옛 코드는 이 자리마다 max(...)를 직접
      불러서, 시리즈 전체가 결측이거나(값이 전부 '.') 파일이 헤더뿐이면 ValueError로
      9ad층 전체가 죽었다(재현됨: test_macro_empty_file_crashes). 결측은 이 프로젝트에서
      정상 상태다(원칙 2·4) — 크래시가 아니라 '미수집'으로 표시해야 한다.
    """
    vals = [d for d, v in ser.items() if v != '']
    return max(vals) if vals else None


def main():
    today = dt.date.today()
    if not os.path.exists(SRC):
        json.dump({'있음': False, '이유': 'macro_series.csv 없음 — python3 macro_collect.py'},
                  open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print("  (macro_series.csv 없음 — 빈 결과를 남기고 정상 종료)")
        return 0
    rows = list(csv.DictReader(open(SRC, encoding='utf-8-sig')))
    if not rows:
        # ★ 헤더만 있고 데이터 행이 0개인 경우(macro_collect.py가 뭔가를 쓰긴 했지만
        #   전부 실패한 경우) — rows[0] 접근이 IndexError였다. 파일 자체가 없는 경우와
        #   똑같이 "미수집"으로 정상 종료한다.
        json.dump({'있음': False, '이유': 'macro_series.csv에 데이터 행이 없다(헤더만 있음) — macro_collect.py 재실행'},
                  open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print("  (macro_series.csv에 데이터 행이 없음 — 빈 결과를 남기고 정상 종료)")
        return 0
    S = defaultdict(dict)
    META = {}
    for r in rows:
        S[r['series']][dt.date.fromisoformat(r['date'])] = r['value']
        META[r['series']] = r
    fetched_on = dt.date.fromisoformat(rows[0]['fetched_on'])
    fetch_age = (today - fetched_on).days

    print("① 시리즈별 최신값·변화 (값은 원본 그대로 · 변화는 %, 금리는 %p)")
    out = {'있음': True, '기준일': fetched_on.isoformat(), '조회_경과일': fetch_age,
           '갱신_필요': fetch_age > MACRO_FETCH_STALE_DAYS, '시리즈': {}, '파생': {}, '미수집': []}
    _all_missing = []   # 값이 하나도 없는 시리즈 — 크래시 대신 미수집에 적는다
    for sid, ser in S.items():
        latest = _latest_or_none(ser)
        if latest is None:
            _all_missing.append(sid)
            continue
        v0 = _at(ser, latest)
        v1 = _at(ser, _month_add(latest, -1))
        v3 = _at(ser, _month_add(latest, -3))
        v12 = _at(ser, _month_add(latest, -12))
        is_rate = META[sid]['unit'] == '%'
        f = _diff if is_rate else _pct
        rec = {'이름': META[sid]['name'], '단위': META[sid]['unit'], '출처': META[sid]['source'], '최신월': latest.isoformat(), '값': v0,
               '전월비': f(v0, v1), '3개월전비': f(v0, v3), '12개월전비': f(v0, v12),
               '변화단위': '%p' if is_rate else '%', 'LEI역할': META[sid]['lei_role'],
               '관측_경과일': (today - latest).days, '낡음': (today - latest).days > MACRO_OBS_STALE_DAYS}
        rec['방향'] = _arrow(rec['3개월전비'])
        out['시리즈'][sid] = rec
        print(f"     {rec['이름']:<14} {latest} {v0:>10}  전월 {rec['전월비']!s:>6}  3M {rec['3개월전비']!s:>6}  "
              f"12M {rec['12개월전비']!s:>6} {rec['변화단위']}  {rec['방향']}")

    print("\n② 파생 — 둘을 빼거나 나눈 것뿐 (문턱은 원저자의 것, 판정은 사람)")
    # ★ 2026-09-09 — 아래 네 m/cm/ffm/um도 원래 max(...)를 직접 불러 같은 이유로 크래시할 수
    #   있었다. 이 파생 지표들에 필요한 원시 시리즈가 결측이면 계산하지 않고 미수집으로 남긴다.
    t10, t3, ff, cpi, un = S['t10y'], S['t3m'], S['fedfunds'], S['cpi'], S['unemp']
    _m_cands = [d for d in t10 if d in t3 and t10[d] != '' and t3[d] != '']
    m = max(_m_cands) if _m_cands else None
    if m is not None:
        spread = _diff(_at(t10, m), _at(t3, m))
        out['파생']['spread_10y_3m'] = {'이름': '10년-3개월 스프레드', '월': m.isoformat(), '값': spread, '단위': '%p',
                                         '역전': spread is not None and spread < 0,
                                         '설명': '음수면 역전. NY연준 침체확률 모형의 입력값이며 여기서 확률을 내지는 않는다.'}
        # 12개월 연속 스프레드 — 역전이 언제 풀렸는지 사람이 보게
        hist = []
        for k in range(11, -1, -1):
            d = _month_add(m, -k)
            hist.append({'월': d.isoformat()[:7], '값': _diff(_at(t10, d), _at(t3, d))})
        out['파생']['spread_10y_3m']['최근12개월'] = hist
    else:
        spread = None
        _all_missing += ['t10y_or_t3m(스프레드 계산용 겹치는 달 없음)']

    cm = _latest_or_none(cpi)
    cpi_yoy = _pct(_at(cpi, cm), _at(cpi, _month_add(cm, -12))) if cm is not None else None
    if cm is not None:
        out['파생']['cpi_yoy'] = {'이름': 'CPI 전년비', '월': cm.isoformat(), '값': cpi_yoy, '단위': '%'}
    ffm = _latest_or_none(ff)
    if ffm is not None and cm is not None:
        ffv = _at(ff, ffm)
        out['파생']['real_fedfunds'] = {'이름': '실질 연방기금금리(단순)', '월': f"{ffm.isoformat()} 금리 − {cm.isoformat()} CPI전년비",
                                        '값': _diff(ffv, cpi_yoy), '단위': '%p',
                                        '설명': '명목 연방기금금리 − CPI 전년비. 기대인플레가 아니라 실현 CPI를 뺀 단순 근사.'}
    # Sahm 입력값: 실업률 3개월 평균 − 직전 12개월의 3개월평균 최저
    um = _latest_or_none(un)
    if um is None:
        _all_missing.append('unemp(sahm 계산용)')
    else:
        def _avg3(d):
            vals = [_at(un, _month_add(d, -k)) for k in range(3)]
            return None if any(v is None for v in vals) else sum(vals) / 3
        cur3 = _avg3(um)
        prior = [_avg3(_month_add(um, -k)) for k in range(1, 13)]
        prior = [p for p in prior if p is not None]
        sahm = None if cur3 is None or not prior else round(cur3 - min(prior), 2)
        out['파생']['sahm_input'] = {'이름': '실업률 3개월평균 − 12개월 저점', '월': um.isoformat(), '값': sahm, '단위': '%p',
                                     '결측_영향': '2025-10 실업률이 결측이라 그 달을 낀 3개월평균은 건너뛴다',
                                     '설명': 'Sahm 규칙의 입력값. 원저자 문턱 0.5%p — 이 시스템은 문턱을 적용해 판정하지 않는다.'}
    for k, v in out['파생'].items():
        print(f"     {v['이름']:<28} {v['값']!s:>7} {v['단위']}  ({v['월']})")

    # 못 받는 것 — 자리만. SERIES_UNAVAILABLE(원천에 아예 없는 시리즈)과 _all_missing
    # (원천엔 있지만 이번 회차에 값이 하나도 없었던 시리즈·파생)을 함께 적는다.
    from macro_collect import SERIES_UNAVAILABLE
    out['미수집'] = ([{'id': a, '이름': b, '출처': c} for a, b, c in SERIES_UNAVAILABLE]
                    + [{'id': sid, '이름': sid, '출처': '값 결측(원천에 존재하나 이번 회차 데이터 없음)'}
                       for sid in _all_missing])

    print("\n③ 자기 검사")
    if m is not None:
        chk("스프레드 = 같은 달 10년 − 3개월 (다른 달을 섞지 않는다)",
            spread, round(_at(t10, m) - _at(t3, m), 2))
    else:
        print("  --  t10y·t3m 겹치는 달이 없어 스프레드를 계산하지 않았다 (정상, NG 아님)")
    chk("12개월전비는 정확히 12개월 떨어진 달을 집는다 (결측 달을 건너뛰어 11개월비가 되지 않는다)",
        all(_month_add(dt.date.fromisoformat(r['최신월']), -12) in S[s] for s, r in out['시리즈'].items()), True)
    chk("결측 달('.')이 0으로 계산되지 않았다 (2025-10 CPI·실업률)",
        _at(cpi, dt.date(2025, 10, 1)) is None and _at(un, dt.date(2025, 10, 1)) is None, True)
    chk("종합 점수·국면 라벨을 만들지 않았다 (표시만 한다)",
        [k for k in out if k in ('국면', '점수', 'regime', 'score')], [])
    chk("미수집 항목이 값 없이 출처만 갖는다 (지어내지 않는다)",
        all('값' not in x for x in out['미수집'])
        and len(out['미수집']) == len(SERIES_UNAVAILABLE) + len(_all_missing), True)
    from macro_collect import SERIES as _SER
    # macro_series.csv의 lei_role이 「LEI 아님」으로 시작하는 시리즈(wti·usdkrw)는 리서치 대조용으로
    # 기기·사람이 대장에 얹은 것이라 macro_collect.SERIES에 없는 것이 정상이다 — 비교에서 뺀다.
    _non_lei = sorted(s for s, r in META.items() if r.get('lei_role', '').startswith('LEI 아님'))
    if _non_lei:
        print(f"  --  비교에서 제외한 시리즈(lei_role「LEI 아님」): {' · '.join(_non_lei)}")
    chk(f"{len(_SER)}개 시리즈 전부 최신값이 있다 (macro_collect.SERIES와 같은 집합 · LEI 아님 제외)",
        sorted(s for s in out['시리즈'] if s not in _non_lei), sorted(_SER))
    chk("신선도 상수가 sla.json과 같다 (정책은 한 곳)",
        {i['id']: i['허용일'] for i in json.load(open(f'{BASE}/sla.json', encoding='utf-8'))['항목']
         if i['id'] in ('macro_fetch', 'macro_obs')},
        {'macro_fetch': MACRO_FETCH_STALE_DAYS, 'macro_obs': MACRO_OBS_STALE_DAYS})
    json.dump(out, open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"\n→ {DST}  (기준일 {fetched_on} · {fetch_age}일 경과{' · ⚠갱신 필요' if out['갱신_필요'] else ''})")
    print(f"  OK {OK} · NG {NG}")
    return NG


if __name__ == '__main__':
    sys.exit(1 if main() else 0)


