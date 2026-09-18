# -*- coding: utf-8 -*-
"""portfolio-dashboard.html에 8번째 탭 「집중모니터링」을 붙인다.

★ 왜 (2026-09-07 저녁, 투트랙 통합)
  다른 트랙(Cowork 「주식투자」)의 집중모니터링 설계안 A9: 「대시보드에 코어 12종목 × (점수·등급·매력도·
  신뢰도·50일선괴리·상태·게이트) + 편입/제외 이력」. 입력 채널(A8)은 레포 커밋으로 잡혀 있었는데 그 채널은
  이 세션이 못 읽으므로(비공개 레포·자격증명 없음) **폴더의 core_watch.csv**로 바꿨다.

★ 이 탭이 보여 주는 것과 안 보여 주는 것
  · 기계 스크린(R): 게이트 현황 집계·순위표 — 9ac층 산출물(core_screen.json)을 **그대로** 그린다.
  · 사람 선택(H): core_watch.csv에 적힌 상태 — 파이프라인이 만들지 않는다. 비어 있으면 비어 있다고 쓴다.
  · 정책값: core_gate.json을 읽어 표로 — 숫자를 여기 다시 적지 않는다(한 곳).
  · **코어를 추천하지 않는다.** 순위표는 정책 「순위」를 그대로 적용한 참고 목록이다.
  새 계산은 하나도 없다. 앵커 기반 문자열 패치 패턴(build_priceonly_panel_tab.py)을 그대로 따른다.
"""
import csv
import html as _h
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'
SRC = f'{BASE}/portfolio-dashboard.html'

html = open(SRC, encoding='utf-8').read()
assert 'id="pane-priceonly"' in html, 'build_priceonly_panel_tab.py를 먼저 돌려야 한다 -- 7탭 구조가 아직 없다'
assert 'id="pane-core"' not in html, '이미 집중모니터링 탭이 붙어 있다 -- 중복 실행 방지'

CS = json.load(open(f'{OUT}/core_screen.json', encoding='utf-8')) if os.path.exists(f'{OUT}/core_screen.json') else None
P = json.load(open(f'{BASE}/core_gate.json', encoding='utf-8'))
SE = {r['티커']: r for r in csv.DictReader(open(f'{BASE}/sheet_export.csv', encoding='utf-8-sig'))}
e = _h.escape

# ── 1. 탭 버튼
NEW_BTN = ('  <button role="tab" data-pane="core" aria-selected="false" '
           'title="코어(집중모니터링) 게이트 현황과 사람이 적은 코어의 대조 — 코어를 추천하지 않습니다 (2026-09-07)">'
           '집중모니터링</button>\n  <span class="hint" id="tabHint">')
assert html.count('  <span class="hint" id="tabHint">') == 1
html = html.replace('  <span class="hint" id="tabHint">', NEW_BTN, 1)

# ── 2. 탭 전환 JS 배열·힌트
assert "['ov','queue','audit','quant','detail','index','priceonly']" in html
html = html.replace("['ov','queue','audit','quant','detail','index','priceonly']",
                    "['ov','queue','audit','quant','detail','index','priceonly','core']", 1)
_hint_key = "priceonly: 'SEC 채점표에 없는 가격전용 13종목 전용 — 이 브라우저 안에서만 도는 what-if이며 구글시트에 반영되지 않습니다'"
assert _hint_key in html
html = html.replace(_hint_key, _hint_key + ",\n    core: '코어 게이트는 기계가 표시만 하고, 코어에 무엇을 넣을지는 사람이 core_watch.csv에 적습니다 — 이 탭은 둘을 나란히 놓습니다'", 1)

# ── 3. 본문
g = P['게이트'][P['기본_게이트']]
if CS:
    cnt = CS.get('집계', {})
    table = CS.get('순위표', [])
    cw = CS.get('사람이_적은_코어', {})
    out_gate = CS.get('게이트_밖_사람선택', [])
else:
    cnt, table, cw, out_gate = {}, [], {}, []

def tile(lbl, val, note, color='var(--text-primary)'):
    return (f'<div class="tile"><div class="lbl">{e(lbl)}</div><div class="val" style="color:{color}">{e(str(val))}</div>'
            f'<div class="note">{note}</div></div>')

core_h = [t for t, r in cw.items() if (r.get('status') or '').strip() in ('편입', '보유')]
tiles = ''.join([
    tile('게이트 통과 (50일선 위)', cnt.get('통과', 0), f"정책 {P['기본_게이트']} · 코어 목표 {P['코어_종목수']['목표']}종목 (허용 {P['코어_종목수']['허용'][0]}~{P['코어_종목수']['허용'][1]})", 'var(--good)'),
    tile('대기 (50일선 아래)', cnt.get('대기(50일선 아래)', 0), '게이트는 통과 — 타이밍만 안 맞습니다', 'var(--warning)'),
    tile('시세 대기', cnt.get('시세 대기', 0), '<b>미달이 아닙니다.</b> 시세가 없어 신뢰도가 바닥인 종목 — 목요일 Actions 뒤 파이프라인을 다시 돌리면 판정이 바뀝니다', 'var(--text-muted)'),
    tile('사람이 적은 코어 (편입·보유)', len(core_h), ('core_watch.csv가 비어 있습니다 — 아직 사람이 코어를 적지 않았습니다(9z층이 이 사실을 셉니다)' if not cw
                                       else f"파일 {len(cw)}행(관찰·대기 포함) · 게이트 밖 선택 {len(out_gate)}건 ({' · '.join(out_gate) or '없음'}) — 막지 않고 표시만"),
         'var(--text-muted)' if not cw else 'var(--good)'),
])

rows_html = ''
_CAP = '<span class="chip mid">바구니 상한 초과</span>'
_DASH = '<span style="color:var(--text-muted)">—</span>'
for i, x in enumerate(table, 1):
    _cap = _CAP if x['capped'] else ''
    _hum = e(x['human']) or _DASH
    rows_html += (f"<tr><td class='num'>{i}</td><td style='text-align:left'><b>{e(x['ticker'])}</b></td>"
                  f"<td style='text-align:left'>{e(x['basket'])}</td><td class='num'>{e(x['score'])}</td>"
                  f"<td>{e(x['att'])}</td><td>{e(x['health'])}</td><td class='num'>{e(x['conf'])}</td>"
                  f"<td class='num'>{e(x['ma_gap'])}</td><td>{_cap}</td>"
                  f"<td style='text-align:left'>{_hum}</td></tr>")
if not rows_html:
    rows_html = "<tr><td colspan='10' style='text-align:left;color:var(--text-muted)'>게이트를 통과한 종목이 없거나 9ac층이 아직 안 돌았습니다.</td></tr>"

wait_rows = ''.join(
    f"<tr><td style='text-align:left'><b>{e(t)}</b></td><td class='num'>{e(r['투자점수'])}</td><td>{e(r['매력도'])}</td>"
    f"<td>{e(r['건전성등급']) or e(r['건전성공란사유']) or '—'}</td><td style='text-align:left'>{e(r['코어게이트'])}</td></tr>"
    for t, r in sorted(SE.items()) if r['코어게이트'].split(' — ')[0] in ('시세 대기', '자료 대기', '대기(50일선 아래)'))

cw_rows = ''.join(
    f"<tr><td style='text-align:left'><b>{e(t)}</b></td><td>{e(v.get('status', ''))}</td><td>{e(v.get('since', ''))}</td>"
    f"<td style='text-align:left'>{e(SE.get(t, {}).get('코어게이트', '유니버스 밖'))}</td><td style='text-align:left'>{e(v.get('memo', ''))}</td></tr>"
    for t, v in sorted(cw.items())) or \
    "<tr><td colspan='5' style='text-align:left;color:var(--text-muted)'>비어 있습니다. <code>06_데이터·대장/core_watch.csv</code>에 <code>ticker,status,since,memo</code> 한 줄씩 적으면 다음 실행에서 여기와 시트 「코어상태」 열에 뜹니다. 상태값: 관찰 · 대기 · 편입 · 보유 · 제외.</td></tr>"

policy_rows = (
    f"<tr><td style='text-align:left'>투자점수</td><td>≥ {g['투자점수_이상']}</td></tr>"
    f"<tr><td style='text-align:left'>매력도</td><td>{' / '.join(g['매력도'])}</td></tr>"
    f"<tr><td style='text-align:left'>건전성등급</td><td>{' / '.join(g['건전성'])} · 공란은 사유로 갈림 (모델 비적용 → {P['건전성_공란']['모델_비적용']} · 자료 미확보 → {P['건전성_공란']['자료_미확보']})</td></tr>"
    f"<tr><td style='text-align:left'>신뢰도</td><td>≥ {g['신뢰도_이상']} (미만이고 시세가 없으면 「시세 대기」)</td></tr>"
    f"<tr><td style='text-align:left'>판정</td><td>「{g['판정_제외어']}」 포함 시 관찰(코어·새틀라이트 불가)</td></tr>"
    f"<tr><td style='text-align:left'>타이밍</td><td>기준종가 &gt; 50일선 (아니면 「대기」)</td></tr>"
    f"<tr><td style='text-align:left'>순위 · 상한</td><td>{' → '.join(P['순위'])} · 바구니당 ≤ {P['바구니_상한']} · 종목 비중 ≤ {P['종목_비중_상한_pct']}%</td></tr>"
    f"<tr><td style='text-align:left'>제외 트리거</td><td>투자점수 &lt; {P['제외_트리거']['투자점수_미만']} {P['제외_트리거']['연속_주']}주 연속 · 건전성 {P['제외_트리거']['건전성_하락']} · 판정에 「{P['제외_트리거']['판정_변경어']}」 · 신뢰도 &lt; {P['제외_트리거']['신뢰도_미만']} · 50일선 대비 ≤ {P['제외_트리거']['50일선_대비_pct_이하']}%</td></tr>"
)

PANE = f"""
<section class="pane" id="pane-core" hidden>

<details class="warn"><summary>⚠ 이 탭이 하지 않는 일 — 코어를 추천하지 않습니다<span class="sfx"></span></summary><div class="dbody">
  기계 스크린은 <b>게이트를 통과했는지만 표시</b>합니다. 순위표는 정책(<code>core_gate.json</code>)의 「순위」를 그대로 적용한
  참고 목록이며 매수 근거가 아닙니다. 코어에 무엇을 넣을지는 <b>사람이 <code>core_watch.csv</code>에 적고</b>, 기계는 그 선택이
  게이트 밖이어도 막지 않습니다 — 「게이트 밖 선택」으로 표시할 뿐입니다. 임계값은 저 파일 한 곳에만 있고, 바꾸면 시트
  「코어게이트」 열·이 탭·9ac층이 다음 실행에서 함께 바뀝니다. 투자 조언이 아닙니다.
</div></details>

<div class="tiles">{tiles}</div>

<h2>1. 게이트 통과 순위 (기계 · 참고)</h2>
<div class="card scroll">
  <table>
    <thead><tr><th>#</th><th style="text-align:left">티커</th><th style="text-align:left">바구니</th><th>투자점수</th><th>매력도</th><th>건전성</th><th>신뢰도</th><th>50일선괴리</th><th></th><th style="text-align:left">사람 상태</th></tr></thead>
    <tbody>{rows_html}</tbody>
  </table>
  <div class="cap">건전성 「공란(비적용)」은 은행·준비금 구조라 산업기업 루브릭을 못 쓰는 종목입니다 — 판정 불가이지 미달이 아니라서 통과 후보에 남습니다(JPM·MUFG). 정책의 「건전성_공란」을 「미달」로 바꾸면 빠집니다.</div>
</div>

<h2>2. 대기 중 — 시세·자료·타이밍</h2>
<div class="card scroll">
  <table>
    <thead><tr><th style="text-align:left">티커</th><th>투자점수</th><th>매력도</th><th>건전성 / 공란 사유</th><th style="text-align:left">게이트</th></tr></thead>
    <tbody>{wait_rows or "<tr><td colspan='5' style='text-align:left;color:var(--text-muted)'>대기 중인 종목이 없습니다.</td></tr>"}</tbody>
  </table>
  <div class="cap"><b>「시세 대기」는 미달이 아닙니다.</b> 신규 편입 10종목은 Alpha Vantage 일일 한도 때문에 시세를 아직 못 받았고, 그 상태의 신뢰도(0.001)로는 어떤 종목도 게이트를 못 넘습니다. GitHub Actions가 평일 아침 20종목씩 돌아 목요일에 다 덮이면 파이프라인을 다시 돌립니다 — 그때 이 표가 바뀝니다. 시트를 재업로드해도 이 값은 안 바뀝니다.</div>
</div>

<h2>3. 사람이 적은 코어 (<code>core_watch.csv</code>)</h2>
<div class="card scroll">
  <table>
    <thead><tr><th style="text-align:left">티커</th><th>상태</th><th>편입일</th><th style="text-align:left">지금 게이트</th><th style="text-align:left">메모</th></tr></thead>
    <tbody>{cw_rows}</tbody>
  </table>
  <div class="cap">이 파일은 <b>사람 소유</b>입니다 — 파이프라인은 읽기만 하고 절대 쓰지 않습니다. 진실값이 시트가 아니라 이 파일인 이유: 시트→파이프라인 역방향 채널이 없어, 시트가 진실값이면 이 탭이 그 값을 못 읽습니다. 파일이 진실값이면 시트(지표 「코어상태」 열 참조)와 이 탭이 둘 다 읽습니다.</div>
</div>

<h2>4. 정책값 (<code>core_gate.json</code> — 한 곳)</h2>
<div class="card scroll">
  <table><thead><tr><th style="text-align:left">항목</th><th style="text-align:left">값</th></tr></thead><tbody>{policy_rows}</tbody></table>
  <div class="cap">값은 다른 트랙 설계안(2026-09-07)의 초안을 그대로 가져온 것이며 <b>사용자 확정 전</b>입니다. 바꿀 때는 이 파일만 바꿉니다 — 시트 수식이나 이 탭에 숫자를 다시 적지 않습니다.</div>
</div>

</section>
"""
ANCHOR = '<section class="pane" id="pane-priceonly"'
idx = html.index(ANCHOR)
close_idx = html.index('\n</section>\n', idx) + len('\n</section>\n')
html = html[:close_idx] + PANE + html[close_idx:]

open(SRC, 'w', encoding='utf-8').write(html)
print(f"  OK 집중모니터링 탭 삽입 — 통과 {cnt.get('통과', 0)} · 대기 {cnt.get('대기(50일선 아래)', 0)} · 시세 대기 {cnt.get('시세 대기', 0)} · 사람 코어 {len(cw)}")
