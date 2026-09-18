# -*- coding: utf-8 -*-
"""9ah층 — 심층분석 「종목별 그래프」 집계: deep_chart_data/{티커}.json을 화면이 될 모양으로 모은다.

★ 왜 만들었나 (2026-09-08 밤)
  9af층(심층분석 색인)은 전 종목을 가로지르는 커버리지·신선도·두 점수 대조만 그린다. 사용자가
  종목 하나하나의 그래프(추세·적정주가 비교·ROIC-WACC 등)를 요청해 아지노모토(2802) 리포트에
  만들었는데, 그 다음 "MUFG 것도 만들고 대시보드에 연계하자"는 요청을 받았다. 매번 종목별로
  전용 HTML을 새로 짜면 리소스가 쌓이지 않으므로, 이 시스템이 이미 두 번 쓴 모양(원본 파일 →
  파이프라인 층 → 화면)을 세 번째로 반복한다: **deep_chart_data/*.json(스킬이 분석 때 저장) →
  이 층(유효성만 확인) → build_deep_card.py(deep_chart_render.py로 그림)**.

★ 하는 일 / 하지 않는 일
  · 한다: deep_analysis_index.csv의 **티커별 최신 행**(9af와 같은 규칙)과 짝이 맞는
    deep_chart_data/*.json만 통과시킨다. 패널 스키마(trend/bar_compare/bar_grouped)가 알려진
    유형인지, 값이 최소 1개는 있는지만 확인한다.
  · 하지 않는다: 그래프 안의 숫자를 계산하거나 반올림하지 않는다(스킬이 리포트 작성 시 이미
    검증 도구로 뽑은 값을 그대로 옮긴 파일이다). 색인에 없는 티커의 그래프는 통과시키지 않는다
    (리포트 승인 전에는 색인에 없으므로 화면에도 안 뜬다 — 승인 게이트가 그림에도 그대로 적용).
"""
import json
import os
import sys

import human_csv as _hc

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'
DATA_DIR = f'{BASE}/deep_chart_data'
SRC_INDEX = f'{BASE}/deep_analysis_index.csv'
DST = f'{OUT}/deep_chart_latest.json'

KNOWN_TYPES = {'trend', 'bar_compare', 'bar_grouped'}

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g
    NG += (not g)


def _panel_has_value(p):
    t = p.get('type')
    if t == 'trend':
        return bool(p.get('x')) and any(
            v is not None for ln in (p.get('lines') or []) for v in ln.get('values', []))
    if t == 'bar_compare':
        return any(it.get('value') is not None for it in (p.get('items') or []))
    if t == 'bar_grouped':
        return any(it.get('a') is not None for it in (p.get('items') or []))
    return False


def main():
    rows, enc = _hc.read_rows(SRC_INDEX)
    latest = {}
    for r in rows:
        t = (r.get('ticker') or '').strip()
        if not t:
            continue
        key = t.upper()
        if (r.get('analyzed_on') or '') >= (latest.get(key, {}).get('_analyzed_on') or ''):
            latest[key] = {'ticker': t, '_analyzed_on': (r.get('analyzed_on') or '').strip()}
    indexed_tickers = set(latest)  # 색인에 실제로 있는 티커(대문자 키)

    avail_files = sorted(f[:-5] for f in os.listdir(DATA_DIR)) if os.path.isdir(DATA_DIR) else []

    charts, malformed, orphan = {}, [], []
    for fname in avail_files:
        path = f'{DATA_DIR}/{fname}.json'
        try:
            doc = json.load(open(path, encoding='utf-8'))
        except (json.JSONDecodeError, OSError):
            malformed.append(fname)
            continue
        key = fname.upper()
        if key not in indexed_tickers:
            orphan.append(fname)   # 승인·색인 전 -- 화면에 내보내지 않는다
            continue
        panels = [p for p in (doc.get('panels') or [])
                  if p.get('type') in KNOWN_TYPES and _panel_has_value(p)]
        if not panels:
            malformed.append(fname)
            continue
        doc = dict(doc)
        doc['panels'] = panels
        doc.setdefault('ticker', latest[key]['ticker'])
        charts[latest[key]['ticker']] = doc

    out = {
        '있음': bool(charts), '생성일_원본': SRC_INDEX, '데이터_디렉터리': 'deep_chart_data',
        '색인_티커수': len(indexed_tickers), '그래프_있는_티커수': len(charts),
        '오형식_파일': malformed, '색인_밖_파일(승인_전)': orphan,
        '차트': charts,
    }
    json.dump(out, open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print(f"① deep_chart_data {len(avail_files)}개 파일 · 색인 매칭 {len(charts)}개 · "
          f"오형식 {len(malformed)}개 · 색인 밖(승인 전) {len(orphan)}개")
    for t in sorted(charts):
        print(f"     {t:<8} 패널 {len(charts[t]['panels'])}개")
    if orphan:
        print(f"     (색인 밖: {', '.join(orphan)} — deep_analysis_index.csv에 아직 행이 없다, 리포트 승인 대기 추정)")

    print("\n② 자기 검사")
    chk("차트가 있는 티커는 전부 색인(9af와 같은 최신행 규칙)에도 있다",
        sorted(charts), sorted(t for t in charts if t.upper() in indexed_tickers))
    chk("패널 유형은 전부 알려진 3종 중 하나다",
        all(p['type'] in KNOWN_TYPES for d in charts.values() for p in d['panels']), True)
    chk("모든 패널이 값을 최소 1개 이상 갖는다 (빈 축을 내보내지 않는다)",
        all(_panel_has_value(p) for d in charts.values() for p in d['panels']), True)
    chk("색인 밖 파일(승인 전 리포트)은 출력에 안 들어갔다",
        set(charts) & {f for f in orphan}, set())
    chk("이 층은 CSV/JSON에 이미 있는 값만 옮긴다 -- 새 숫자 필드를 만들지 않았다(패널 keys는 원본 그대로)",
        all(set(p.keys()) <= {'type', 'title', 'unit', 'x', 'lines', 'background_bar', 'items', 'a_label', 'b_label'}
            for d in charts.values() for p in d['panels']), True)

    print(f"\n→ {DST}")
    print(f"  OK {OK} · NG {NG}")
    return NG


if __name__ == '__main__':
    sys.exit(1 if main() else 0)


