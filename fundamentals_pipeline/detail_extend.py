# -*- coding: utf-8 -*-
"""종목별 상세 카드 확장 — usstock.today 식 「요약 줄 · 가격 위치 · 기간별 성과 · 섹터 비교」 (1단계)

★ 왜 이 모양인가 (2026-09-23)
  usstock.today/ticker/OII 를 보고 우리 카드에 없던 네 가지를 골랐다. 그중 **새 API 호출이 0인 것만** 1단계로 넣는다.
    ① 요약 줄     이미 시트에 있는 값(판정·점수·건전성·여력·괴리·코어)을 한 줄로 다시 놓은 것. 새 숫자 아님.
    ② 가격 위치   기준종가가 50일선의 어디에 있는지. 시트의 50일선·50일선괴리를 막대로 보여 줄 뿐이다.
    ③ 기간별 성과 1주~3년 7구간 + 비교 기준 대비. **가격 이력이 있어야 계산된다.**
                  비교 기준은 --bench를 주면 그것(SPY 등), 안 주면 **유니버스 중앙값**이다.
                  중앙값은 새 호출이 0이고 6b층 동일가중 기준선과 같은 성질이라, 「시장 대비」가 아니라
                  「내 69종목 안에서 잘했나」를 뜻한다 — 화면에도 그 이름으로 적는다.
    ④ 섹터 비교   같은 섹터 안에서 이 종목이 몇 번째인가. 시트 점수의 순서일 뿐, 점수를 다시 매기지 않는다.

★ 지어내지 않는다
  ①②④는 시트(sheet_export.csv)만으로 된다 — 이 사본에서 바로 나온다.
  ③과 52주 위치는 **가격 이력(prices.csv)** 이 있어야 한다. 바탕화면 사본에는 그 파일이 없다(파이프라인 실행 폴더에만 있다).
  없으면 빈칸으로 두고 「무엇이 없어서 못 냈는지」를 화면에 적는다. 나중에 --prices 를 주고 다시 돌리면 그 칸이 채워진다.
  순위·중앙값은 시트 점수의 **순서**를 읽은 것이지 새 점수가 아니다 — 화면에도 「69종목 중 n위」처럼 셀 수 있게 적는다.

★ 화면에 넣는 방식
  화면을 다시 굽지 않는다. research_refresh·loop_health와 같다 —
  표식(DETAIL_EXT)으로 감싼 자료+렌더러를 한 번 끼워 넣고, 카드 만드는 줄에 갈고리 두 개를 건다(두 번 돌려도 그대로).

사용:
  python3 detail_extend.py --build [--prices prices.csv] [--bench spy.csv] [--asof YYYY-MM-DD]
  python3 detail_extend.py --inject <src.html> <out.html>
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, '..', '06_데이터·대장')
SHEET = os.path.join(DATA, 'sheet_export.csv')
OUTJS = os.path.join(DATA, 'ticker_extend.json')

PERIODS = [('1주', 7), ('1개월', 30), ('3개월', 91), ('6개월', 182),
           ('YTD', None), ('1년', 365), ('3년', 1095)]

OK = NG = 0


def chk(name, a, b=True, note=''):
    global OK, NG
    g = (a == b)
    print(('  OK ' if g else '  NG ') + name + (f' — {note}' if note else '' if g else f'  ({a!r} vs {b!r})'))
    OK += g
    NG += (not g)


# ────────────────────────────── 읽기 ──────────────────────────────
def rows(path):
    with open(path, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def num(x):
    if x is None:
        return None
    x = str(x).replace(',', '').replace('%', '').replace('$', '').strip()
    if not x:
        return None
    try:
        return float(x)
    except ValueError:
        return None


def lead_pct(s):
    """'-28.0% (09-17 $98.06 대비)' → -28.0 ; 없으면 None"""
    m = re.match(r'\s*([+-]?\d+(?:\.\d+)?)%', s or '')
    return float(m.group(1)) if m else None


def load_prices(path):
    """long(ticker,date,close/adjclose) · wide(date,TICKER,…) 둘 다 받는다.

    수익률은 **수정주가**로 계산한다 — 분할·배당을 반영하지 않으면 3년 수익률이 거짓말이 된다.
    원종가는 따로 들고 있다가 시트 기준종가와 맞는지 대조하는 데만 쓴다.
    돌려주는 것: (수정주가, 원종가, 어느 열을 썼는지)
    """
    if not path or not os.path.exists(path):
        return {}, {}, None
    rs = rows(path)
    if not rs:
        return {}, {}, None
    cols = {c.lower().replace('_', ''): c for c in rs[0]}
    adj, raw = {}, {}
    if 'ticker' in cols and ('date' in cols or 'timestamp' in cols):
        dc = cols.get('date') or cols.get('timestamp')
        ac = cols.get('adjclose') or cols.get('adjustedclose') or cols.get('close')
        rc = cols.get('close') or ac
        for r in rs:
            t, d = r[cols['ticker']].strip().upper(), r[dc][:10]
            v, w = num(r.get(ac)), num(r.get(rc))
            if v is not None:
                adj.setdefault(t, {})[d] = v
            if w is not None:
                raw.setdefault(t, {})[d] = w
        return adj, raw, ac
    if 'date' in cols:
        for r in rs:
            d = r[cols['date']][:10]
            for c, v in r.items():
                if c == cols['date']:
                    continue
                f = num(v)
                if f is not None:
                    adj.setdefault(c.strip().upper(), {})[d] = f
        return adj, adj, '(wide)'
    return {}, {}, None


def at_or_before(series, day):
    """그 날 또는 그 이전의 마지막 종가 (없으면 None)"""
    ds = [d for d in series if d <= day]
    return series[max(ds)] if ds else None


def perf(series, asof):
    """7구간 수익률 — 계산에 쓴 기준일을 함께 돌려준다(검증 가능하게)."""
    last_day = max(series)
    last = series[last_day]
    out = []
    for name, days in PERIODS:
        if days is None:
            base_day = f'{int(last_day[:4]) - 1}-12-31'
        else:
            base_day = (dt.date.fromisoformat(last_day) - dt.timedelta(days=days)).isoformat()
        base = at_or_before(series, base_day)
        first = min(series)
        if base is None or base <= 0 or base_day < first:
            out.append({'k': name, 'v': None, 'why': '이력 부족'})
        else:
            out.append({'k': name, 'v': round((last / base - 1) * 100, 1), 'from': base_day})
    return out, last_day, last


# ────────────────────────────── 만들기 ──────────────────────────────
def build(a):
    sh = rows(SHEET)
    asof = a.asof or dt.date.today().isoformat()
    prices, prices_raw, pcol = load_prices(a.prices)
    bench = (load_prices(a.bench)[0].get(a.bench_ticker, {}) if a.bench else {})

    scored = [r for r in sh if num(r['투자점수']) is not None]
    order = sorted(scored, key=lambda r: -num(r['투자점수']))
    rank = {}
    for i, r in enumerate(order):
        s = num(r['투자점수'])
        rank[r['티커']] = 1 + sum(1 for x in order if num(x['투자점수']) > s)
    n_scored = len(scored)

    sectors = {}
    for r in scored:
        sectors.setdefault(r['섹터'] or '미지정', []).append(r)

    tickers, gaps, mismatch = {}, {}, []
    for r in sh:
        t = r['티커']
        sc = num(r['투자점수'])
        px, ma = num(r['기준종가']), num(r['50일선'])
        gap = lead_pct(r['50일선괴리'])

        # ① 요약 줄 — 전부 시트에 있는 값의 재배치
        bits = []
        if r['판정']:
            bits.append(r['판정'])
        if sc is not None:
            rk = rank[t]
            q = rk / n_scored
            band = '상위 25%' if q <= .25 else ('중상' if q <= .5 else ('중하' if q <= .75 else '하위 25%'))
            bits.append(f'투자점수 {r["투자점수"]} · {n_scored}종목 중 {rk}위({band})')
        elif r['건전성공란사유'] or r['코어게이트']:
            bits.append('채점 보류')
        if r['건전성등급']:
            bits.append(f'건전성 {r["건전성등급"]}' + (f' {r["건전성점수"]}점' if r['건전성점수'] else ''))
        up = lead_pct(r['현재가여력'])
        if up is not None:
            bits.append(f'목표가 여력 {up:+.1f}%')
        if gap is not None:
            bits.append(f'50일선 {gap:+.1f}%')
        g = r['코어게이트'] or ''
        if r['코어상태']:
            bits.append(f'코어 {r["코어상태"]}')
        elif g.startswith('미달'):
            bits.append('코어 미달')
        elif '관찰' in g:
            bits.append('관찰(투기)')
        elif g:
            bits.append('코어 ' + g.split()[0])

        # ② 가격 위치
        pos = {'price': px, 'price_date': r['가격일'] or None, 'ma50': ma, 'ma50_gap': gap}
        ser = prices.get(t.upper(), {})
        if ser:
            y = (dt.date.fromisoformat(max(ser)) - dt.timedelta(days=365)).isoformat()
            win = {d: v for d, v in ser.items() if d >= y}
            if len(win) >= 60:
                lo, hi = min(win.values()), max(win.values())
                cur = ser[max(ser)]
                pos.update({'w52_low': round(lo, 2), 'w52_high': round(hi, 2),
                            'w52_pos': round((cur - lo) / (hi - lo) * 100, 1) if hi > lo else None,
                            'w52_n': len(win)})
            else:
                pos['w52_why'] = f'1년치 종가가 {len(win)}개뿐'
        else:
            pos['w52_why'] = '가격 이력 없음'
            gaps.setdefault('가격 이력(prices.csv)', []).append(t)

        # ③ 기간별 성과
        pf = None
        if ser:
            ps, last_day, _ = perf(ser, asof)
            if bench:
                bs, _, _ = perf(bench, asof)
                bm = {x['k']: x['v'] for x in bs}
                for x in ps:
                    b = bm.get(x['k'])
                    x['ex'] = round(x['v'] - b, 1) if (x['v'] is not None and b is not None) else None
            pf = {'asof': last_day, 'rows': ps, 'bench': a.bench_ticker if bench else None}

        # ④ 같은 섹터 비교
        peer = None
        if sc is not None:
            grp = sectors.get(r['섹터'] or '미지정', [])
            vals = sorted((num(x['투자점수']) for x in grp), reverse=True)
            mid = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
            peer = {
                'sector': r['섹터'] or '미지정', 'n': len(grp),
                'rank': 1 + sum(1 for v in vals if v > sc),
                'median': round(mid, 1), 'score': sc,
                'top': [[x['티커'], num(x['투자점수'])]
                        for x in sorted(grp, key=lambda x: -num(x['투자점수']))[:3]],
            }

        tickers[t] = {'sum': ' · '.join(bits), 'pos': pos, 'perf': pf, 'peer': peer}

        # 대조 — 가격 이력의 마지막 원종가가 시트 기준종가와 같은가(티커 엇갈림·조정 어긋남을 여기서 잡는다)
        rw = prices_raw.get(t.upper(), {})
        if rw and px:
            last = rw[max(rw)]
            if abs(last - px) / px > 0.005:
                mismatch.append(f'{t} 시트 {px} vs 이력 {last}({max(rw)})')

    # 비교 기준 — 외부 벤치(SPY 등)를 주지 않았으면 **유니버스 중앙값**을 쓴다.
    #  · 새 호출이 0이고, 이 시스템이 이미 쓰는 기준선(6b층 동일가중)과 같은 성질이다.
    #  · 「시장 대비」가 아니라 「내 69종목 안에서 잘했나」라는 뜻이므로 화면에도 그렇게 적는다.
    bench_label = a.bench_ticker if bench else None
    if prices and not bench:
        pool = [v['perf'] for v in tickers.values() if v['perf']]
        if pool:
            bench_label = '유니버스 중앙값'
            for name, _ in PERIODS:
                vals = sorted(x['v'] for pf in pool for x in pf['rows'] if x['k'] == name and x['v'] is not None)
                if not vals:
                    continue
                m = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
                for pf in pool:
                    for x in pf['rows']:
                        if x['k'] == name and x['v'] is not None:
                            x['ex'] = round(x['v'] - m, 1)
            for pf in pool:
                pf['bench'] = bench_label

    doc = {
        'built_on': dt.date.today().isoformat(),
        'asof': asof,
        'basis': '섹터는 「내 판단 섹터」(대시보드 기본 묶음과 동일) · 순위는 시트 투자점수의 순서일 뿐 새 채점이 아니다',
        'universe': {'scored': len(sh), 'ranked': n_scored,
                     'sectors': {k: len(v) for k, v in sorted(sectors.items())}},
        'sources': {'sheet': 'sheet_export.csv', 'prices': a.prices or None, 'price_col': pcol,
                    'bench': a.bench or None, 'bench_basis': bench_label,
                    'note': '수익률·52주 위치는 수정주가 종가 기준 · 기준종가·50일선은 시트 값 그대로'},
        'crosscheck': {'기준종가 대조': '일치' if not mismatch else mismatch},
        'gaps': [{'missing': k, 'n': len(v),
                  'why': '이 사본에는 가격 이력 파일이 없다(파이프라인 실행 폴더에만 있다)',
                  'fix': 'python3 detail_extend.py --build --prices <prices.csv> --bench <spy.csv> 로 다시 돌리면 채워진다',
                  'blocks': ['52주 위치', '기간별 성과', 'SPY 대비']} for k, v in gaps.items()],
        'tickers': tickers,
    }
    # 안전장치 — 가격 이력 없이 돌려서 이미 채워 둔 기간 성과를 지우는 사고를 막는다.
    if os.path.exists(OUTJS) and not prices:
        old = json.load(open(OUTJS, encoding='utf-8'))
        had = sum(1 for v in old.get('tickers', {}).values() if v.get('perf'))
        if had and not a.force:
            print(f'\n✖ 멈췄다 — 지금 파일에는 기간 성과가 {had}종목 들어 있는데 이번 실행에는 가격 이력이 없다.')
            print('  그대로 쓰면 이미 있는 숫자를 지운다. --prices <prices.csv> 를 주거나, 정말 지울 거면 --force.')
            return 1

    with open(OUTJS, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    filled = sum(1 for v in tickers.values() if v['perf'])
    print(f'\n→ {OUTJS}')
    chk('시트 69종목이 모두 들어갔다', len(tickers), len(sh))
    chk('요약 줄이 빈 종목이 없다', sum(1 for v in tickers.values() if not v['sum']), 0)
    chk('순위 1위가 한 종목뿐이다', sum(1 for t in rank if rank[t] == 1), 1,
        note=f'{order[0]["티커"]} {order[0]["투자점수"]}점')
    chk('섹터 합이 채점 종목 수와 같다', sum(len(v) for v in sectors.values()), n_scored)
    chk('가격 이력 필요 블록의 상태가 기록됐다',
        bool(doc['gaps']) or filled == len(tickers), True,
        note=('가격 이력 없음 → 52주·기간성과 비움' if not filled else f'기간성과 {filled}종목 채움'))
    if prices:
        chk('이력 마지막 종가가 시트 기준종가와 같다', mismatch, [],
            note=f'69종목 중 어긋남 {len(mismatch)}건')
        chk('비교 기준이 붙었다', bool(bench_label), True,
            note=(f'{a.bench_ticker} {len(bench)}일' if bench else '외부 벤치 없음 → 유니버스 중앙값으로 비교'))
        chk('중앙값 대비가 위아래로 갈린다',
            0 < sum(1 for v in tickers.values() if v['perf']
                    for x in v['perf']['rows'] if x.get('ex') is not None and x['ex'] > 0) < 69 * 7, True)
    print(f'  OK {OK} · NG {NG}')
    return NG


# ────────────────────────────── 화면에 끼우기 ──────────────────────────────
HOOK_OLD = "+'<div class=\"dnm\">'+dEsc(name)+'</div>'+body+'</div>';"
HOOK_NEW = ("+'<div class=\"dnm\">'+dEsc(name)+'</div>'"
            "+(typeof dExtTop==='function'?dExtTop(t):'')+body"
            "+(typeof dExtBody==='function'?dExtBody(t):'')+'</div>';")

JS = r"""
  /* DETAIL_EXT:BEGIN — 종목별 상세 확장 (detail_extend.py) */
  var DETAIL_EXT = __DATA__;
  function dxPct(v, dec){ return (v>0?'+':'')+v.toFixed(dec==null?1:dec)+'%'; }
  function dxCol(v){ return v>0 ? '--good' : (v<0 ? '--critical' : '--text-muted'); }
  function dExtTop(t){
    var x = DETAIL_EXT.tickers[t]; if(!x || !x.sum) return '';
    return '<div class="dxsum">'+dEsc(x.sum)+'</div>';
  }
  function dExtBody(t){
    var x = DETAIL_EXT.tickers[t]; if(!x) return '';
    var h = '';

    /* ② 가격 위치 — 50일선 대비 막대 (±25%를 폭 전체로 본다) */
    var p = x.pos || {};
    if(p.ma50 != null && p.ma50_gap != null){
      var g = Math.max(-25, Math.min(25, p.ma50_gap)), left = (g/25*50+50);
      h += '<div class="dxh">가격 위치</div>'
        +  '<div class="dxbar"><i class="dxmid"></i>'
        +  '<i class="dxdot" style="left:'+left.toFixed(1)+'%;background:var('+dxCol(p.ma50_gap)+')"></i></div>'
        +  '<div class="dxscale"><span>-25%</span><span>50일선</span><span>+25%</span></div>'
        +  '<div class="drow"><span>50일선 대비</span><b style="color:var('+dxCol(p.ma50_gap)+')">'
        +  dxPct(p.ma50_gap)+'</b></div>'
        +  '<div class="drow"><span>기준종가 · 50일선</span><b>'+dFmtNum(p.price,2)+' · '+dFmtNum(p.ma50,2)
        +  '</b></div>';
      if(p.w52_pos != null){
        h += '<div class="dxbar dxn" title="수정주가 종가 기준 · 최근 1년"><i class="dxdot" style="left:'
          +  p.w52_pos.toFixed(1)+'%;background:var(--s1)"></i></div>'
          +  '<div class="dxscale"><span>저 '+dFmtNum(p.w52_low,2)+'</span><span>52주 위치 '
          +  p.w52_pos.toFixed(0)+'%</span><span>고 '+dFmtNum(p.w52_high,2)+'</span></div>';
      } else if(p.w52_why){
        h += '<div class="drow"><span>52주 위치</span><span class="dbadge">미수집 · '+dEsc(p.w52_why)+'</span></div>';
      }
    }

    /* ③ 기간별 성과 */
    if(x.perf && x.perf.rows){
      h += '<div class="dxh">기간별 성과'+(x.perf.bench?' · '+x.perf.bench+' 대비':'')+'</div><div class="dxgrid">';
      x.perf.rows.forEach(function(r){
        var v = (r.v==null) ? '<span style="color:var(--text-muted)">—</span>'
                            : '<b style="color:var('+dxCol(r.v)+')">'+dxPct(r.v)+'</b>';
        var e = (r.ex!=null) ? '<u style="color:var('+dxCol(r.ex)+')">'+dxPct(r.ex)+'p</u>'
              : (r.why ? '<u style="color:var(--text-muted)">'+dEsc(r.why)+'</u>' : '');
        h += '<div><span>'+dEsc(r.k)+'</span>'+v+e+'</div>';
      });
      h += '</div>';
    } else {
      h += '<div class="drow"><span>기간별 성과</span><span class="dbadge">미수집 · 가격 이력 없음</span></div>';
    }

    /* ④ 같은 섹터 비교 */
    var q = x.peer;
    if(q){
      var diff = q.score - q.median;
      h += '<div class="dxh">같은 섹터 안에서 — '+dEsc(q.sector)+' '+q.n+'종목</div>'
        +  '<div class="drow"><span>이 섹터 안 순위</span><b>'+q.rank+'위 / '+q.n+'종목</b></div>'
        +  '<div class="drow"><span>섹터 중앙값 대비</span><b style="color:var('+dxCol(diff)+')">'
        +  (diff>0?'+':'')+diff.toFixed(1)+'점</b> <span style="color:var(--text-muted)">(중앙값 '
        +  q.median.toFixed(1)+')</span></div>'
        +  '<div class="dnote">섹터 상위 — '+q.top.map(function(a){
             return dEsc(a[0])+' '+a[1].toFixed(1); }).join(' · ')+'</div>';
    }
    return h ? '<div class="dxwrap">'+h+'</div>' : '';
  }
  /* DETAIL_EXT:END */
"""

CSS = """
    .dxsum { margin:6px 0 2px; padding:7px 9px; border-radius:7px; background:var(--surface-2,rgba(127,127,127,.08));
             font-size:11.5px; line-height:1.5; color:var(--text-secondary); font-weight:600; }
    .dxwrap { margin-top:10px; padding-top:9px; border-top:1px dashed var(--border); }
    .dxh { font-size:11px; font-weight:700; color:var(--text-muted); letter-spacing:.02em; margin:9px 0 5px; }
    .dxwrap .dxh:first-child { margin-top:0; }
    .dxbar { position:relative; height:7px; border-radius:4px; margin:6px 0 3px;
             background:linear-gradient(90deg,var(--critical),var(--border) 50%,var(--good)); opacity:.55; }
    .dxbar.dxn { background:linear-gradient(90deg,var(--border),var(--text-muted)); opacity:.45; }
    .dxbar .dxmid { position:absolute; left:50%; top:-3px; width:1px; height:13px; background:var(--text-muted); }
    .dxbar .dxdot { position:absolute; top:-3px; width:11px; height:11px; border-radius:50%; margin-left:-5.5px;
                    border:2px solid var(--surface-1); }
    .dxscale { display:flex; justify-content:space-between; font-size:10px; color:var(--text-muted); margin-bottom:6px; }
    .dxgrid { display:grid; grid-template-columns:repeat(auto-fit,minmax(66px,1fr)); gap:4px; }
    .dxgrid > div { display:flex; flex-direction:column; gap:1px; padding:5px 6px; border-radius:6px;
                    background:var(--surface-2,rgba(127,127,127,.06)); font-size:11.5px;
                    font-variant-numeric:tabular-nums; }
    .dxgrid span { font-size:10px; color:var(--text-muted); }
    .dxgrid u { text-decoration:none; font-size:10px; }
"""


def inject(a):
    s = open(a.src, encoding='utf-8').read()
    doc = json.load(open(OUTJS, encoding='utf-8'))
    js = JS.replace('__DATA__', json.dumps(doc, ensure_ascii=False, separators=(',', ':')))
    if '</script>' in js.lower():
        raise SystemExit('✖ 자료 안에 </script>가 들어 있다 — 그대로 넣으면 화면이 깨진다')

    n0 = len(s)
    if 'DETAIL_EXT:BEGIN' in s:
        s = re.sub(r'\n?  /\* DETAIL_EXT:BEGIN.*?DETAIL_EXT:END \*/\n?', js, s, flags=re.S)
        where = '기존 확장 교체'
    else:
        i = s.find('  var DETAIL = {')
        if i < 0:
            raise SystemExit('✖ var DETAIL을 못 찾았다 — 화면 구조가 바뀌었다')
        s = s[:i] + js + '\n' + s[i:]
        where = '새로 넣음'

    if HOOK_NEW not in s:
        if HOOK_OLD not in s:
            raise SystemExit('✖ 카드 만드는 줄을 못 찾았다 — 갈고리를 걸 수 없다')
        s = s.replace(HOOK_OLD, HOOK_NEW, 1)

    if '.dxsum {' not in s:
        j = s.rfind('</style>')
        s = s[:j] + CSS + s[j:]

    open(a.out, 'w', encoding='utf-8').write(s)

    sys.path.insert(0, BASE)
    from dash_stamp import stamp_file
    stamp_file(a.out, by='detail_extend', what='종목별 상세 확장(요약 줄·가격 위치·기간 성과·섹터 비교)')

    s2 = open(a.out, encoding='utf-8').read()
    chk('확장 블록이 한 벌만 있다', s2.count('/* DETAIL_EXT:BEGIN'), 1)
    chk('카드 갈고리가 걸렸다', s2.count("typeof dExtTop==='function'"), 1)
    chk('본문 갈고리도 걸렸다', s2.count("typeof dExtBody==='function'"), 1)
    chk('옛 줄이 남아 있지 않다', HOOK_OLD in s2, False)
    chk('스타일이 한 벌만 있다', s2.count('.dxsum {'), 1)
    chk('확장이 var DETAIL보다 먼저 온다', s2.find('DETAIL_EXT:BEGIN') < s2.find('var DETAIL = {'), True)
    chk('종목 수가 시트와 같다', len(doc['tickers']), doc['universe']['scored'])
    chk('화면이 줄지 않았다', len(s2) > n0, True, note=f'{len(s2) - n0:+,}바이트')
    print(f'\n→ {a.out} ({where})')
    print(f'  OK {OK} · NG {NG}')
    return NG


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', action='store_true')
    ap.add_argument('--inject', action='store_true')
    ap.add_argument('src', nargs='?')
    ap.add_argument('out', nargs='?')
    ap.add_argument('--prices', default='')
    ap.add_argument('--bench', default='')
    ap.add_argument('--bench-ticker', default='SPY', dest='bench_ticker')
    ap.add_argument('--asof', default='')
    ap.add_argument('--force', action='store_true', help='이미 채워진 기간 성과를 지우고 다시 만든다')
    a = ap.parse_args()
    if a.build:
        return build(a)
    if a.inject:
        if not (a.src and a.out):
            raise SystemExit('사용: --inject <src.html> <out.html>')
        return inject(a)
    raise SystemExit('--build 또는 --inject 중 하나를 고르십시오')


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
