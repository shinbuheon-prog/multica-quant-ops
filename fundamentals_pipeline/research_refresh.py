# -*- coding: utf-8 -*-
"""외부 리서치 카드 — 대시보드 「퀀트 기반」 탭의 매크로 국면 카드 바로 뒤에 KB 시각을 붙인다.

★ 왜 이 모양인가 (2026-09-23)
  대시보드는 섹션 빌더가 붙여 만들고, 갱신은 데이터 구간만 제자리에서 간다(dash_refresh 방식).
  이 스크립트도 같다 — 화면을 다시 굽지 않고 카드 한 장만 넣거나 갈아 끼운다.
  표식(RESEARCH_CARD)으로 감싸므로 두 번 돌려도 카드가 두 장 생기지 않는다.

★ 무엇을 보여 주고 무엇을 안 보여 주나
  · 보여 준다: KB House View 최신호 11개 자산군, 전월 대비 점수·의견 변화, 최근 리서치 목록과 신선도.
  · 안 한다: 종목 점수·판정·비중에 반영. 이 카드는 **읽기만 하는 참고 카드**다(매크로 카드와 같은 위치).

★ 신선도
  일간 7일 · 주간 30일 · 월간 90일. 지나면 ⚠만료를 붙이고 「마지막으로 본 시점」으로만 읽는다
  (심층분석 90일·ARK 30일과 같은 관례).

사용: python3 research_refresh.py <src.html> <out.html> [--index CSV] [--house CSV] [--asof YYYY-MM-DD]
"""
import argparse
import csv
import datetime as dt
import html
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
STALE = {'일간': 7, '주간': 30, '월간': 90}
OK = NG = 0


def chk(name, a, b):
    global OK, NG
    g = a == b
    print(('  OK ' if g else '  NG ') + name + ('' if g else f'  ({a!r} vs {b!r})'))
    OK += g
    NG += (not g)


def rows(path):
    with open(path, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def esc(x):
    return html.escape(x or '')


def card_html(idx, hv, asof):
    idx = sorted(idx, key=lambda r: r['pub_date'], reverse=True)
    issues = sorted({(r['pub_date'], r['doc_id']) for r in hv})
    cur = issues[-1] if issues else None
    prev = issues[-2] if len(issues) > 1 else None
    cur_rows = [r for r in hv if cur and r['doc_id'] == cur[1]]
    prev_map = {(r['대분류'], r['자산군']): r for r in hv if prev and r['doc_id'] == prev[1]}

    # ① House View 표
    tr = []
    for r in cur_rows:
        p = prev_map.get((r['대분류'], r['자산군']))
        if not p:
            mark, why = '—', '비교할 앞 호 없음'
        elif (p['단기점수'], p['장기점수']) != (r['단기점수'], r['장기점수']):
            mark, why = '▲▼', f"{p['단기점수']}/{p['장기점수']} → {r['단기점수']}/{r['장기점수']}"
        elif p['투자의견'] != r['투자의견']:
            mark, why = '●', f"이전: {p['투자의견']}"
        else:
            mark, why = '·', '그대로'
        tr.append(
            f'<tr><td style="text-align:left"><b>{esc(r["대분류"])} · {esc(r["자산군"])}</b></td>'
            f'<td style="font-variant-numeric:tabular-nums">{esc(r["단기점수"])}</td>'
            f'<td style="font-variant-numeric:tabular-nums">{esc(r["장기점수"])}</td>'
            f'<td style="text-align:left">{esc(r["투자의견"])}</td>'
            f'<td style="font-size:15px">{mark}</td>'
            f'<td style="text-align:left;font-size:11px;color:var(--text-muted)">{esc(why)}</td></tr>')

    # ② 최근 리서치 목록
    li = []
    for r in idx[:8]:
        d = dt.date.fromisoformat(r['pub_date'])
        age = (asof - d).days
        limit = STALE.get(r['tier'], 30)
        badge = (f'<span style="color:var(--text-muted)">⚠만료 · {age}일 지남</span>'
                 if age > limit else f'<span>{age}일 전</span>')
        tags = ' · '.join(x for x in [r.get('macro_tags', ''), r.get('themes', '')] if x)
        li.append(
            f'<tr><td style="text-align:left;white-space:nowrap">{esc(r["pub_date"])}</td>'
            f'<td style="white-space:nowrap">{esc(r["tier"])}</td>'
            f'<td style="text-align:left">{esc(r["title"])}'
            f'<br><span style="font-size:11px;color:var(--text-muted)">{esc(r["view"])}</span></td>'
            f'<td style="text-align:left;font-size:11px;color:var(--text-muted)">{esc(tags)}</td>'
            f'<td style="font-size:11px;white-space:nowrap">{badge}</td></tr>')

    n_stale = sum(1 for r in idx if (asof - dt.date.fromisoformat(r['pub_date'])).days > STALE.get(r['tier'], 30))
    head = f'{cur[0]} 발행분' if cur else '자료 없음'
    return f"""
<!-- RESEARCH_CARD:BEGIN -->
<div class="card" style="margin:0 0 22px;padding:24px 26px">
  <div style="font-size:12px;color:var(--text-muted);font-weight:640;letter-spacing:.02em;margin-bottom:7px">외부 리서치 · KB국민은행 (참고용 · 판정 미반영)</div>
  <div style="font-size:22px;font-weight:800;margin:0 0 6px;color:var(--text-primary)">밖에서는 이 시장을 어떻게 보고 있나</div>
  <div style="font-size:12px;color:var(--text-muted);margin:0 0 14px">
    색인 <b>{len(idx)}건</b> · 이 화면 기준일 <b>{asof.isoformat()}</b> · 만료 표시 <b>{n_stale}건</b> ·
    출처는 KB 투자정보(월간·주간)이며 <b>사람이 내려받아 적재</b>합니다(자동 수집 안 함).
    이 카드는 <b>종목 점수·판정·비중에 들어가지 않습니다</b> — 매크로 국면 카드와 같은 참고 카드입니다.
  </div>

  <div style="font-size:13px;font-weight:700;margin:0 0 6px">① KB House View — {head}, 앞 호 대비</div>
  <div style="font-size:11px;color:var(--text-muted);margin:0 0 8px">점수는 5단계 투자매력도(단기 3개월 · 장기 1년). <b>점수는 잘 바뀌지 않습니다 — 의견 문장이 바뀌는 것(●)이 신호입니다.</b></div>
  <div class="scroll"><table style="width:100%">
    <thead><tr><th style="text-align:left">자산군</th><th>단기</th><th>장기</th><th style="text-align:left">투자 의견</th><th>전호비</th><th style="text-align:left">바뀐 내용</th></tr></thead>
    <tbody>{''.join(tr)}</tbody>
  </table></div>

  <div style="font-size:13px;font-weight:700;margin:18px 0 6px">② 최근 들어온 리서치</div>
  <div class="scroll"><table style="width:100%">
    <thead><tr><th style="text-align:left">발행일</th><th>종류</th><th style="text-align:left">제목 · 한 줄 시각</th><th style="text-align:left">태그</th><th>신선도</th></tr></thead>
    <tbody>{''.join(li)}</tbody>
  </table></div>

  <div style="font-size:11px;color:var(--text-muted);margin-top:12px">
    원문 PDF와 요약은 <code>08_외부리서치/KB/</code>, 색인은 <code>06_데이터·대장/research_index.csv</code>,
    House View 시계열은 <code>kb_house_view.csv</code>에 있습니다. 원문은 사내 참고용이며 무단 배포·복사는 금지돼 있습니다.
  </div>
</div>
<!-- RESEARCH_CARD:END -->
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('out')
    ap.add_argument('--index', default=f'{BASE}/../06_데이터·대장/research_index.csv')
    ap.add_argument('--house', default=f'{BASE}/../06_데이터·대장/kb_house_view.csv')
    ap.add_argument('--asof', default=dt.date.today().isoformat())
    a = ap.parse_args()

    idx, hv = rows(a.index), rows(a.house)
    card = card_html(idx, hv, dt.date.fromisoformat(a.asof))
    s = open(a.src, encoding='utf-8').read()

    if '<!-- RESEARCH_CARD:BEGIN -->' in s:
        s2 = re.sub(r'\n?<!-- RESEARCH_CARD:BEGIN -->.*?<!-- RESEARCH_CARD:END -->\n?', card, s, flags=re.S)
        where = '기존 카드 교체'
    else:
        i = s.rfind('<div class="card"', 0, s.find('매크로 국면 · LEI v1'))
        if i < 0:
            raise SystemExit('✖ 매크로 국면 카드를 못 찾았다 — 화면 구조가 바뀌었다')
        depth, j = 0, -1
        for m in re.finditer(r'<div\b|</div>', s[i:]):
            depth += 1 if m.group(0).startswith('<div') else -1
            if depth == 0:
                j = i + m.end()
                break
        if j < 0:
            raise SystemExit('✖ 매크로 카드의 끝을 못 찾았다')
        s2 = s[:j] + card + s[j:]
        where = '매크로 국면 카드 뒤에 새로 넣음'

    open(a.out, 'w', encoding='utf-8').write(s2)

    # 화면을 바꿨으면 날짜를 찍는다 — 카드 한 장이라도 built_on이 따라가야 한다(2026-09-23 규칙)
    try:
        sys.path.insert(0, BASE)
        from dash_stamp import stamp_file
        stamp_file(a.out, by='research_refresh', what=f'외부 리서치 카드 · 색인 {len(idx)}건', on=a.asof)
    except Exception as ex:
        print(f'  NG 날짜 찍기 실패 — dash_stamp.py를 같은 폴더에 두고 다시 돌린다 ({ex})')
    chk('카드가 화면에 한 장만 있다', s2.count('<!-- RESEARCH_CARD:BEGIN -->'), 1)
    chk('퀀트 기반 탭 안에 있다',
        s2.find('id="pane-quant"') < s2.find('<!-- RESEARCH_CARD:BEGIN -->') < s2.find('id="pane-detail"'), True)
    chk('색인 건수가 카드에 그대로 적혔다', f'색인 <b>{len(idx)}건</b>' in s2, True)
    chk('House View 자산군 수가 최신호 행 수와 같다',
        s2.count('</tr>', s2.find('<!-- RESEARCH_CARD:BEGIN -->'), s2.find('② 최근 들어온 리서치')) - 1,
        len([r for r in hv if r['doc_id'] == sorted({(r['pub_date'], r['doc_id']) for r in hv})[-1][1]]))
    chk('화면이 줄지 않았다', len(s2) > len(s), True)
    print(f'\n→ {a.out} ({where} · {len(s2) - len(s):+,}바이트)')
    print(f'  OK {OK} · NG {NG}')
    return NG


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
