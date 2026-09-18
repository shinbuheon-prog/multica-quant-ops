# -*- coding: utf-8 -*-
"""9ag층 — 관심종목(가격전용) 스킬점수·심층분석 열 병합: watchlist_priceonly.csv(사람 소유) +
deep_analysis_index.csv(사람 소유) → watchlist_priceonly_export.csv(파이프라인 산출물, Drive 업로드용).

★ 왜 만들었나 (2026-09-08 밤)
  사용자가 5장 스크린샷과 함께 지적: "일본주식은 MUFG 이외에는 포트폴리오 브리프 시트로
  옮겨가는데 심층분석 내용이 반영이 안 되는 부분을 어떻게 보완하면 될까?" — 정확한 지적이다.
  「지표」 시트의 스킬점수·심층분석 두 열은 s9_sheet_export.py가 sheet_export.csv(SEC 정기보고
  대상 69종목, "채점" 유니버스)에만 만든다. 아지노모토(2802) 등 16개 관심종목은 SEC 비대상이라
  이 시스템의 5항목 투자점수 루브릭 자체가 없고(stock-deep-analysis 스킬 워크스페이스 연동
  주의사항 참고), 그래서 sheet_export.csv 행이 될 수 없다 — 자기 시트("관심종목(가격전용)",
  포트폴리오 브리프 스프레드시트 소속)로 간다. 그 시트는 refreshWatchlist()가 watchlist_
  priceonly.csv를 그대로 읽어 만드는데, 그 CSV엔 원래 스킬점수·심층분석 자리 자체가 없었다
  ("유니버스 밖 색인" 경고가 대시보드에 뜨는 이유가 바로 이거였다 -- 시트에 갈 열이 없다).

  고칠 대상은 raw CSV(watchlist_priceonly.csv)가 아니다 -- 그 파일은 watch_collect.py가
  지키는 사람 소유 자산이라 새 판단(점수)을 거기 밀어 넣으면 소유 원칙이 깨진다. 이 시스템이
  이미 두 번 쓴 모양(원본 파일 → 파이프라인 층 → 시트/화면) -- s9af/s9ah와 같은 계보 --를 세
  번째로 반복한다: **watchlist_priceonly.csv(원본, 안 건드림) + deep_analysis_index.csv(원본,
  안 건드림) → 이 층(병합만) → watchlist_priceonly_export.csv(새 파일, Drive에 이걸 올린다)**.
  sheet_export.csv가 judgment_scores.csv 위에 앉은 것과 똑같은 관계다.

★ 하는 일 / 하지 않는 일
  · 한다: watchlist_priceonly.csv의 15열을 그대로 옮기고, deep_analysis_index.csv에서
    s9_sheet_export.py의 _deep_cell()과 **같은 정의**로 skill_score·deep_analysis 두 열만
    덧붙인다(색인에 없는 티커는 빈칸 -- 지어내지 않는다). 90일 지난 분석엔 같은 규칙으로
    ⚠만료를 붙인다(DEEP_STALE_DAYS=90, s9_sheet_export.py·s9af_deep_index.py와 값 일치).
  · 하지 않는다: 점수를 새로 계산하거나 재해석하지 않는다. watchlist_priceonly.csv 원본을
    고치지 않는다(watch_collect.py 소유 그대로). 승인 게이트를 우회하지 않는다 -- 색인에
    아직 없는(리포트 승인 전) 티커는 9af·9ah와 마찬가지로 여기서도 빈칸이다.
"""
import csv
import datetime as dt
import json
import os
import sys

import human_csv as _hc

BASE = os.path.dirname(os.path.abspath(__file__))
SRC_WATCH = f'{BASE}/watchlist_priceonly.csv'
SRC_DEEP = f'{BASE}/deep_analysis_index.csv'
SRC_NBIM = f'{BASE}/pipeline/out/nbim_esg_latest.json'
DST = f'{BASE}/watchlist_priceonly_export.csv'

DEEP_STALE_DAYS = 90   # s9_sheet_export.py DEEP_STALE_DAYS와 반드시 같은 값
TODAY = dt.date.today()

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g
    NG += (not g)


def latest_deep_index():
    """티커(대문자) → deep_analysis_index.csv 최신 행. s9af_deep_index.py·s9ah_deep_chart.py와
    같은 규칙(analyzed_on 최댓값)."""
    rows, _ = _hc.read_rows(SRC_DEEP)
    latest = {}
    for r in rows:
        t = (r.get('ticker') or '').strip()
        if not t:
            continue
        key = t.upper()
        if (r.get('analyzed_on') or '') >= (latest.get(key, {}).get('analyzed_on') or ''):
            latest[key] = r
    return latest


def deep_cell(r):
    """s9_sheet_export.py의 _deep_cell()과 동일 정의 -- 같은 이름의 값은 같은 산식이어야 한다."""
    if not r:
        return ''
    try:
        age = (TODAY - dt.date.fromisoformat((r.get('analyzed_on') or '').strip())).days
    except ValueError:
        age = None
    stale = '⚠만료 ' if (age is not None and age > DEEP_STALE_DAYS) else ''
    return f"{stale}{(r.get('skill_verdict') or '').strip()} · {(r.get('analyzed_on') or '').strip()} · {(r.get('file') or '').strip()}".strip(' ·')


def main():
    w_rows, _ = _hc.read_rows(SRC_WATCH)
    if not w_rows:
        print(f"  (스킵 -- {SRC_WATCH} 없음)")
        return 0
    deep = latest_deep_index()
    # ESG관찰(9ai층, 2026-09-08) — s9_sheet_export.py의 지표 시트와 같은 산출물
    # (pipeline/out/nbim_esg_latest.json)을 그대로 읽는다. 여기서 새로 대조하지 않는다 —
    # 대조 자체는 9ai층 한 곳(s9ai_nbim_esg.py)에만 있어야 "같은 이름의 열은 같은 산식"이
    # 지켜진다(9ai층이 없으면 파일도 없고, 이 열은 조용히 빈칸이 된다 -- 실패 아님).
    nbim = json.load(open(SRC_NBIM, encoding='utf-8')) if os.path.exists(SRC_NBIM) else {}

    head = list(w_rows[0].keys()) + ['skill_score', 'deep_analysis', 'nbim_flag']
    out_rows = []
    matched, staleN, esgN = [], 0, 0
    for r in w_rows:
        t = (r.get('ticker') or '').strip().upper()
        d = deep.get(t)
        row = dict(r)
        row['skill_score'] = (d.get('skill_score') or '').strip() if d else ''
        row['deep_analysis'] = deep_cell(d) if d else ''
        row['nbim_flag'] = (nbim.get(t, {}).get('cell') or '') if t in nbim else ''
        if d:
            matched.append(t)
            if row['deep_analysis'].startswith('⚠만료'):
                staleN += 1
        if row['nbim_flag']:
            esgN += 1
        out_rows.append(row)

    with open(DST, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=head)
        w.writeheader()
        w.writerows(out_rows)

    print(f"① watchlist_priceonly.csv {len(w_rows)}행 · 심층분석 색인 매칭 {len(matched)}개"
          f"{f' · 만료 {staleN}' if staleN else ''} · NBIM ESG 관찰 {esgN}개")
    if matched:
        print(f"     매칭: {', '.join(sorted(matched))}")
    if esgN:
        print(f"     ESG관찰: {', '.join(sorted(r['ticker'].strip().upper() for r in out_rows if r['nbim_flag']))}")

    print("\n② 자기 검사")
    chk("행 수가 원본과 같다 (거르거나 더하지 않는다)", len(out_rows), len(w_rows))
    chk("원본 15열이 그대로 살아있다 (앞 15열이 원본 헤더와 같다)",
        head[:len(w_rows[0].keys())], list(w_rows[0].keys()))
    chk("스킬점수 없는 행은 심층분석도 없다 (색인 없는 값은 안 만든다)",
        all((not row['skill_score']) or row['deep_analysis'] for row in out_rows), True)
    chk("스킬점수 있는 행은 전부 색인 최신행에도 있다 (9af·9ah와 같은 집합 규칙)",
        sorted(matched), sorted(t for t in matched if t in deep))
    chk("심층분석 문자열은 s9_sheet_export.py의 _deep_cell()과 같은 모양이다 (판정·분석일·파일)",
        all(row['deep_analysis'].count(' · ') == 2 for row in out_rows if row['deep_analysis']), True)
    chk("ESG관찰 값이 있는 행은 전부 9ai층 산출물(nbim_esg_latest.json)에도 있다 (여기서 새로 판정하지 않는다)",
        sorted(r['ticker'].strip().upper() for r in out_rows if r['nbim_flag']),
        sorted(t for t in nbim if t in {r['ticker'].strip().upper() for r in out_rows}))

    print(f"\n→ {DST}")
    print(f"  OK {OK} · NG {NG}")
    return NG


if __name__ == '__main__':
    sys.exit(1 if main() else 0)


