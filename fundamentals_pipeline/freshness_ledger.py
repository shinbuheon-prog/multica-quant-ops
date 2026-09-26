# -*- coding: utf-8 -*-
"""원천별 기준일을 한곳에 모은다 — 「이 화면이 보증하는 시점은 언제까지인가」에 답하는 층.

★ 왜 이 모양인가 (2026-09-23, 2단계)
  기준일이 카드마다 흩어져 있었다. 화면 상단 asof에는 종가·공시 둘뿐이고, 심층분석 90일·ARK 30일·
  NBIM 90일·매크로 45/93일·워크북 90/180일·리서치 7/30/90일은 각자 자기 카드 안에서만 만료를 셌다.
  sla.json에 허용일이 모여 있는데 **「지금 몇 개가 기한을 넘겼는가」를 한 줄로 답하는 자리**가 없었다.

★ 규칙
  · 기준일은 **파일에서 계산한다**. 손으로 적지 않는다(적으면 낡는다 — routines.json과 같은 원칙).
  · 허용일은 sla.json을 그대로 읽는다. 여기서 새로 만들지 않는다(정책값은 한 곳).
  · 계산할 수 없는 원천은 값을 지어내지 않고 「미수집」으로 둔다.
  · data_asof = 핵심 원천들의 기준일 중 **가장 오래된 것**. 화면은 보수적으로 말한다.

산출: 06_데이터·대장/freshness_ledger.json
사용: python3 freshness_ledger.py [--inject <화면.html>] [--asof YYYY-MM-DD]
"""
import argparse
import csv
import datetime as dt
import glob
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
L = f'{ROOT}/06_데이터·대장'
OUT = f'{L}/freshness_ledger.json'
OK = NG = 0


def chk(name, a, b=True, note=''):
    """a와 b가 같은지 본다 — 다르면 양쪽 값을 찍는다(옮겨 적다 틀린 것을 여기서 잡는다)."""
    global OK, NG
    g = (a == b)
    print(('  OK ' if g else '  NG ') + name + (f' — {note}' if note else '' if g else f' ({a!r} vs {b!r})'))
    OK += int(g)
    NG += int(not g)


def sla_days():
    try:
        return {x['id']: x['허용일'] for x in json.load(open(f'{L}/sla.json', encoding='utf-8'))['항목']}
    except Exception:
        return {}


def col_max(path, col):
    """CSV 한 열의 최대 날짜 — 값이 날짜가 아니면 건너뛴다(⚠만료 같은 꼬리표가 붙어 있을 수 있다)."""
    best = ''
    try:
        for r in csv.DictReader(open(path, encoding='utf-8-sig')):
            v = (r.get(col) or '').strip()[:10]
            if re.fullmatch(r'\d{4}-\d\d-\d\d', v) and v > best:
                best = v
    except Exception:
        return ''
    return best


def col_min_of_max(path, key, datecol):
    """계열별 최신 관측일 중 가장 오래된 것 — 한 계열만 낡아도 그 시점까지만 말할 수 있다."""
    last = {}
    try:
        for r in csv.DictReader(open(path, encoding='utf-8-sig')):
            k, v = r.get(key), (r.get(datecol) or '')[:10]
            if k and re.fullmatch(r'\d{4}-\d\d-\d\d', v):
                last[k] = max(last.get(k, ''), v)
    except Exception:
        return ''
    return min(last.values()) if last else ''


def file_date(pattern):
    """파일명에 박힌 날짜(YYYYMMDD) 중 가장 최근 것 — ARK·NBIM 스냅샷처럼 파일이 곧 기준일인 경우."""
    ds = []
    for p in glob.glob(pattern):
        m = re.search(r'(20\d{6})', os.path.basename(p))
        if m:
            ds.append(f'{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:]}')
    return max(ds) if ds else ''


def mtime(path):
    return dt.date.fromtimestamp(os.path.getmtime(path)).isoformat() if os.path.exists(path) else ''


def json_field(path, *keys):
    try:
        d = json.load(open(path, encoding='utf-8'))
        for k in keys:
            d = d[k]
        return str(d)[:10]
    except Exception:
        return ''


def build(today):
    S = sla_days()
    src = [
        ('prices', '시세', col_max(f'{L}/sheet_export.csv', '가격일'), 'sheet_export.csv(가격일 최대)', 'price_stale', True),
        ('filings', '공시', col_max(f'{L}/sheet_export.csv', '최근공시일'), 'sheet_export.csv(최근공시일 최대)', None, True),
        ('sheet', '지표 시트', mtime(f'{L}/sheet_export.csv'), 'sheet_export.csv 파일시각', None, True),
        ('judgment', '채점', col_max(f'{L}/judgment_scores.csv', 'scored_on') or col_max(f'{L}/sheet_export.csv', '채점일'),
         'judgment_scores.csv(scored_on 최대)', 'judgment_review', False),   # 핵심 아님 — 허용 100일짜리라 성격이 다르다(개별 종목 채점의 신선도는 카드가 따로 본다)
        ('deep', '심층분석 색인', col_max(f'{L}/deep_analysis_index.csv', 'analyzed_on'), 'deep_analysis_index.csv', 'deep_analysis', False),
        ('ark', 'ARK 보유', file_date(f'{L}/ark_holdings_*.json'), '스냅샷 파일명 날짜', 'ark_holdings', False),
        ('nbim', 'NBIM 제외목록', file_date(f'{L}/nbim_exclusion_snapshot_*.json'), '스냅샷 파일명 날짜', 'nbim_exclusion', False),
        ('macro_fetch', '매크로 조회', col_max(f'{L}/macro_series.csv', 'fetched_on'), 'macro_series.csv(fetched_on 최대)', 'macro_fetch', False),
        ('macro_obs', '매크로 관측', col_min_of_max(f'{L}/macro_series.csv', 'series', 'date'), '계열별 최신 관측월의 최소', 'macro_obs', False),
        ('research', '외부 리서치', col_max(f'{L}/research_index.csv', 'pub_date'), 'research_index.csv(pub_date 최대)', None, False),
        ('house_view', 'KB House View', col_max(f'{L}/kb_house_view.csv', 'pub_date'), 'kb_house_view.csv(pub_date 최대)', None, False),
        ('external_runs', '예약작업 계기판', json_field(f'{L}/external_runs.json', '조회일'), 'external_runs.json(조회일)', None, False),
        ('drive', 'Drive 사본 확인', min([v.get('confirmed_on', '') for v in
                                      (json.load(open(f'{L}/drive_sync_state.json', encoding='utf-8')).get('files', {}) or {}).values()] or ['']),
         'drive_sync_state.json(confirmed_on 최소)', None, False),
    ]
    # SLA가 없는 원천에 이 대장에서 처음 정하는 허용일 (근거를 남긴다)
    OWN = {'filings': (21, '분기 공시 주기 + 지연을 감안한 관찰값 — 넘으면 공시 신호가 조용한 것인지 안 들어온 것인지 구분이 안 된다'),
           'sheet': (10, '주간 파이프라인 1회 + 여유 3일'),
           'research': (35, '주간 자료가 한 번 빠지면 바로 드러나도록'),
           'house_view': (95, '월간 자료 한 호 + 여유'),
           'external_runs': (7, '주간 점검에서 조회하므로 한 주를 넘기면 계기판이 낡은 것'),
           'drive': (30, '시트 업로드 주기(월 1회 이상)에 맞춘다')}
    rows, over, missing = [], [], []
    for sid, name, asof, how, sla_id, core in src:
        allow = S.get(sla_id) if sla_id else (OWN.get(sid) or (None, ''))[0]
        why = '' if sla_id else (OWN.get(sid) or (None, ''))[1]
        if not asof:
            missing.append(sid)
            rows.append({'id': sid, '이름': name, 'asof': None, '계산': how, 'sla': sla_id, '허용일': allow,
                         '자체허용일_근거': why, '핵심': core, '경과일': None, '상태': '미수집'})
            continue
        age = (today - dt.date.fromisoformat(asof)).days
        state = '정상' if (allow is None or age <= allow) else '기한초과'
        if state == '기한초과':
            over.append(sid)
        rows.append({'id': sid, '이름': name, 'asof': asof, '계산': how, 'sla': sla_id, '허용일': allow,
                     '자체허용일_근거': why, '핵심': core, '경과일': age, '상태': state})

    core_dates = [r['asof'] for r in rows if r['핵심'] and r['asof']]
    data_asof = min(core_dates) if core_dates else None
    core_over = [r['id'] for r in rows if r['핵심'] and r['상태'] == '기한초과']
    gauge_stale = any(r['id'] == 'external_runs' and r['상태'] != '정상' for r in rows)
    signal = '밀림' if (core_over or gauge_stale) else ('주의' if over else '정상')
    d = {'_설명': '원천별 기준일과 허용일을 한곳에 모은 대장. 값은 파일에서 계산하고, 허용일은 sla.json을 읽는다.',
         '_읽는_법': 'data_asof는 핵심 원천 중 가장 오래된 기준일이다 — 이 화면이 보증하는 시점을 보수적으로 말한다.',
         'generated': today.isoformat(), 'data_asof': data_asof, 'signal': signal,
         'over': len(over), 'over_ids': over, 'core_over': core_over, 'missing': missing, 'sources': rows}
    json.dump(d, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

    chk('핵심으로 선언한 원천이 모두 계산됐다',
        len([r for r in rows if r['핵심'] and r['asof']]), len([r for r in rows if r['핵심']]))
    chk('허용일이 sla.json에서 온 항목은 그 값과 같다',
        all(r['허용일'] == S.get(r['sla']) for r in rows if r['sla']), True)
    chk('data_asof가 핵심 원천 중 최소다', data_asof, min(core_dates) if core_dates else None)
    chk('미수집 원천은 값을 지어내지 않았다', all(r['asof'] is None for r in rows if r['상태'] == '미수집'), True)
    print(f"\n→ {OUT}\n  데이터 기준 {data_asof} · 신호 {signal} · 기한초과 {len(over)}건 {over or ''} · 미수집 {missing or '없음'}")
    for r in rows:
        age = '-' if r['경과일'] is None else r['경과일']
        print(f"    {r['이름']:<14} {str(r['asof'] or '—'):<12} {str(age):>4}일  허용 {str(r['허용일'] or '—'):>5}  {r['상태']}")
    return d


def inject(html_path, d):
    """상단 줄에 데이터 기준·신선도·게시본 상태를 한 칸씩 더한다 (표식으로 한 번만)."""
    s = open(html_path, encoding='utf-8').read()
    m = re.search(r'(var DASH_STATUS = )(\{.*?\})(;)', s, re.S)
    if not m:
        raise SystemExit('✖ DASH_STATUS를 못 찾았다')
    st = json.loads(m.group(2))
    pub = ''
    try:
        p = json.load(open(f'{L}/published_state.json', encoding='utf-8'))
        import hashlib
        cur = sorted(glob.glob(f'{ROOT}/03_대시보드/portfolio-dashboard_*.html'))[-1]
        same = hashlib.sha256(open(cur, 'rb').read()).hexdigest() == p.get('sha256')
        days = (dt.date.today() - dt.date.fromisoformat(p['published_on'])).days
        pub = '일치' if same else f'게시 대기 {days}일'
    except Exception:
        pub = ''
    st['freshness'] = {'data_asof': d['data_asof'], 'signal': d['signal'], 'over': d['over'],
                       'publish': pub, 'generated': d['generated'],
                       'detail': ' · '.join(f"{r['이름']} {r['asof'] or '미수집'}"
                                            + ('' if r['상태'] == '정상' else f"({r['상태']})") for r in d['sources'])}
    s = s[:m.start()] + m.group(1) + json.dumps(st, ensure_ascii=False) + m.group(3) + s[m.end():]

    if 'S.freshness' not in s:
        anchor = ("    Object.keys(S.asof).forEach(function(k){\n"
                  "      var x = el('span'); x.appendChild(document.createTextNode(k + ' 기준 '));\n"
                  "      x.appendChild(el('b', null, S.asof[k])); r.appendChild(x); });")
        if anchor not in s:
            print('  NG 상단 줄 렌더러를 못 찾았다 — 값은 넣었지만 화면 문구는 그대로다')
        else:
            add = anchor + ("\n    if (S.freshness){\n"
                            "      var fa = el('span'); fa.appendChild(document.createTextNode('데이터 기준 '));\n"
                            "      fa.appendChild(el('b', null, S.freshness.data_asof)); fa.title = S.freshness.detail;\n"
                            "      r.appendChild(fa);\n"
                            "      var fs = el('span'); fs.appendChild(document.createTextNode('신선도 '));\n"
                            "      fs.appendChild(el('b', null, S.freshness.signal + (S.freshness.over ? ' · 기한초과 ' + S.freshness.over + '건' : '')));\n"
                            "      fs.title = S.freshness.detail; r.appendChild(fs);\n"
                            "      if (S.freshness.publish){ var fp = el('span');\n"
                            "        fp.appendChild(document.createTextNode('게시본 '));\n"
                            "        fp.appendChild(el('b', null, S.freshness.publish)); r.appendChild(fp); }\n"
                            "    }")
            s = s.replace(anchor, add, 1)
    open(html_path, 'w', encoding='utf-8').write(s)
    back = json.loads(re.search(r'var DASH_STATUS = (\{.*?\});', s, re.S).group(1))

    # 화면을 바꿨으면 날짜를 찍는다 (2026-09-23 규칙 — dash_stamp)
    try:
        sys.path.insert(0, BASE)
        from dash_stamp import stamp_file
        stamp_file(html_path, by='freshness_ledger', what='신선도 대장 반영')
    except Exception as ex:
        print(f'  NG 날짜 찍기 실패 ({ex})')
    chk('화면에 신선도 값이 들어갔다', back.get('freshness', {}).get('data_asof'), d['data_asof'])
    chk('상단 줄이 신선도를 읽는다', 'S.freshness' in s, True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--inject')
    ap.add_argument('--asof', default=dt.date.today().isoformat())
    a = ap.parse_args()
    d = build(dt.date.fromisoformat(a.asof))
    if a.inject:
        inject(a.inject, d)
    print(f'  OK {OK} · NG {NG}')
    return NG


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
