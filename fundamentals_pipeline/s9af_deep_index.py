# -*- coding: utf-8 -*-
"""9af층 — 심층분석 색인 집계: deep_analysis_index.csv(사람이 쌓는 원장)를 그림이 될 수 있는 모양으로 센다.

★ 왜 만들었나 (2026-09-08 밤)
  사용자: 「deep_analysis_index는 하단의 수치는 누적하되 별도 시트에는 데이터를 그래프나 인포그래픽으로
  투트랙 운영하는 게 좋겠다.」
  이 시스템이 이미 두 번 쓴 모양 그대로다 — **원본 파일(사람이 append) → 파이프라인 층(세기만) → 화면**.
  원본은 계속 아래로 쌓이고(행을 지우지 않는다), 그림은 매 실행 다시 굽는다. 그림 쪽에서 새 값을 만들지
  않으므로 두 트랙이 갈라질 수 없다.

★ 하는 일 / 하지 않는 일
  · 한다: 티커별 최신 행 추리기 · 커버리지(유니버스 대비) · 신선도 구간(유효/임박/만료) · 판정 분포 ·
    스킬점수와 시트 투자점수의 **쌍**(산점도용) · 월별 분석 건수 · 재분석 후보(경과일 순).
  · 하지 않는다: 두 점수를 합치거나 평균 내지 않는다. 산식이 다른 값이라 **나란히만** 둔다.
    분석이 없는 종목을 0점으로 세지 않는다 — 없는 것은 없는 것이다.
    행이 0개면 「아직 없음」을 그대로 내보낸다. 지어낸 점을 찍지 않는다.
"""
import csv
import datetime as dt
import json
import os
import sys

import human_csv as _hc

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'
DST = f'{OUT}/deep_index_latest.json'
SRC = f'{BASE}/deep_analysis_index.csv'
SHEET = f'{BASE}/sheet_export.csv'

# sla.json(deep_analysis) · s9_sheet_export.DEEP_STALE_DAYS 와 같은 값이어야 한다 — 검사가 대조한다.
DEEP_STALE_DAYS = 90
DEEP_SOON_DAYS = 75            # 만료 15일 전부터 「임박」 — 재분석에 하루 이상 걸리므로 미리 띄운다.
VERDICTS = ('매수', '중립', '매도')

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g
    NG += (not g)


def _num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def bucket(age):
    if age is None:
        return '날짜불명'
    if age > DEEP_STALE_DAYS:
        return '만료'
    if age >= DEEP_SOON_DAYS:
        return '임박'
    return '유효'


def main():
    today = dt.date.today()
    rows, enc = _hc.read_rows(SRC)

    # 시트 쪽 값 — 유니버스와 투자점수. 없으면 커버리지를 지어내지 않고 「모름」으로 둔다.
    SE = {}
    if os.path.exists(SHEET):
        for r in csv.DictReader(open(SHEET, encoding='utf-8-sig')):
            SE[(r.get('티커') or '').strip().upper()] = r

    latest = {}
    for r in rows:
        t = (r.get('ticker') or '').strip().upper()
        if not t:
            continue
        if (r.get('analyzed_on') or '') >= (latest.get(t, {}).get('analyzed_on') or ''):
            latest[t] = r

    items, months, pairs = [], {}, []
    for t, r in sorted(latest.items()):
        d = None
        try:
            d = dt.date.fromisoformat((r.get('analyzed_on') or '').strip())
        except ValueError:
            pass
        age = (today - d).days if d else None
        se = SE.get(t, {})
        sk = _num(r.get('skill_score'))
        iv = _num(se.get('투자점수'))
        it = {'ticker': t, 'name': (se.get('종목명') or '').strip(), 'basket': (se.get('바구니') or '').strip(),
              'analyzed_on': (r.get('analyzed_on') or '').strip(), 'age': age, 'bucket': bucket(age),
              'skill_score': sk, 'skill_verdict': (r.get('skill_verdict') or '').strip(),
              'sheet_score': iv, 'sheet_verdict': (se.get('판정') or '').strip(),
              'file': (r.get('file') or '').strip(), 'note': (r.get('note') or '').strip(),
              '유니버스': t in SE}
        items.append(it)
        if d:
            months[d.strftime('%Y-%m')] = months.get(d.strftime('%Y-%m'), 0) + 1
        if sk is not None and iv is not None:
            pairs.append({'ticker': t, 'skill': sk, 'sheet': iv, 'diff': round(sk - iv, 2)})

    n_uni = len(SE)
    n_done = sum(1 for i in items if i['유니버스'])
    cnt_b = {k: sum(1 for i in items if i['bucket'] == k) for k in ('유효', '임박', '만료', '날짜불명')}
    cnt_v = {v: sum(1 for i in items if i['skill_verdict'] == v) for v in VERDICTS}
    cnt_v['그 밖'] = len(items) - sum(cnt_v[v] for v in VERDICTS)

    out = {
        '있음': bool(items), '생성일': today.isoformat(), '인코딩': enc,
        '원본': 'deep_analysis_index.csv', '행수': len(rows), '티커수': len(items),
        '만료_허용일': DEEP_STALE_DAYS, '임박_기준일': DEEP_SOON_DAYS,
        '커버리지': {'유니버스': n_uni, '분석됨': n_done, '남음': max(n_uni - n_done, 0),
                     '비율_pct': (round(n_done * 100.0 / n_uni, 1) if n_uni else None),
                     '유니버스_밖': sorted(i['ticker'] for i in items if not i['유니버스'])},
        '신선도': cnt_b, '판정분포': cnt_v, '월별': dict(sorted(months.items())),
        '쌍': sorted(pairs, key=lambda x: -abs(x['diff'])),
        '재분석_후보': [i['ticker'] for i in sorted(items, key=lambda x: -(x['age'] if x['age'] is not None else -1))
                        if i['bucket'] in ('임박', '만료')],
        '항목': items,
    }
    json.dump(out, open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print(f"① 색인 {len(rows)}행 · 티커 {len(items)}개 ({enc or '파일 없음'}) — 유니버스 {n_uni} 중 {n_done} 분석됨")
    for i in items:
        print(f"     {i['bucket']:<5} {i['ticker']:<7} {i['analyzed_on']:<11} 스킬 {i['skill_score']} / 시트 {i['sheet_score']}  {i['skill_verdict']}")

    print("\n② 자기 검사")
    chk("만료 허용일이 sla.json과 같다", DEEP_STALE_DAYS,
        next(x['허용일'] for x in json.load(open(f'{BASE}/sla.json', encoding='utf-8'))['항목'] if x['id'] == 'deep_analysis'))
    chk("임박 기준이 만료보다 앞이다 (경계가 뒤집히지 않는다)", DEEP_SOON_DAYS < DEEP_STALE_DAYS, True)
    chk("티커별 최신 행만 남았다 (같은 티커가 두 번 세지지 않는다)", len({i['ticker'] for i in items}), len(items))
    chk("항목의 분석일이 전부 색인 원본에 실재한다 (날짜를 만들지 않았다)",
        [i['ticker'] for i in items if i['analyzed_on'] and
         i['analyzed_on'] not in {(r.get('analyzed_on') or '').strip() for r in rows if (r.get('ticker') or '').strip().upper() == i['ticker']}], [])
    chk("점수 쌍은 두 값이 다 있는 종목만이다 (없는 값을 0으로 채우지 않았다)",
        sorted(p['ticker'] for p in pairs),
        sorted(i['ticker'] for i in items if i['skill_score'] is not None and i['sheet_score'] is not None))
    chk("신선도 구간 합 = 티커 수 (어느 구간에도 안 들어간 종목이 없다)", sum(cnt_b.values()), len(items))
    chk("판정 분포 합 = 티커 수", sum(cnt_v.values()), len(items))
    chk("커버리지가 100%를 넘지 않는다 (유니버스 밖 종목은 분자에서 뺀다)",
        out['커버리지']['분석됨'] <= n_uni, True)
    # 대조군 — 경계가 실제로 갈리는가. 만료/임박/유효가 코드에서 늘 같은 값만 내지 않는지 확인한다.
    chk("대조군: 91일 경과는 「만료」", bucket(DEEP_STALE_DAYS + 1), '만료')
    chk("대조군: 80일 경과는 「임박」", bucket(DEEP_SOON_DAYS + 5), '임박')
    chk("대조군: 3일 경과는 「유효」", bucket(3), '유효')
    chk("대조군: 날짜가 없으면 「날짜불명」 (조용히 유효로 새지 않는다)", bucket(None), '날짜불명')

    print(f"\n→ {DST}  커버리지 {n_done}/{n_uni} · 신선도 {cnt_b} · 판정 {cnt_v}")
    print(f"  OK {OK} · NG {NG}")
    return NG


if __name__ == '__main__':
    sys.exit(1 if main() else 0)


