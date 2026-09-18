# -*- coding: utf-8 -*-
"""portfolio-dashboard.html에 9번째 탭 「운영 캘린더」를 붙이고, 같은 정책으로 04_가이드문서/운영_타임테이블.md를 굽는다.

★ 왜 (2026-09-08 밤) — 사용자: 「언제 어떤 행동을 해야 할지, 루틴 주기와 시기를 명시한 타임테이블」.
  · 정책(무엇·언제·누가·시간)은 routines.json 한 곳. 「마지막으로 한 날·다음 예정·상태」는 9ae층이 실물 파일에서
    매 실행 계산한 routine_calendar.json. 이 파일은 둘을 그릴 뿐 — 새 계산 없음, 숫자 박아 두기 없음.
  · 문서(.md)는 정책만 담는다 — 날짜를 적으면 낡으므로 「지금 상태는 대시보드 탭」으로 보낸다.
  앵커 기반 문자열 패치 패턴(build_core_watch_tab.py)을 그대로 따른다.
"""
import html as _h
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'
SRC = f'{BASE}/portfolio-dashboard.html'
MD = f'{BASE}/docs_merge/운영_타임테이블.md'
e = _h.escape

html = open(SRC, encoding='utf-8').read()
assert 'id="pane-core"' in html, 'build_core_watch_tab.py를 먼저 돌려야 한다 -- 8탭 구조가 아직 없다'
assert 'id="pane-routine"' not in html, '이미 운영 캘린더 탭이 붙어 있다 -- 중복 실행 방지'

C = json.load(open(f'{OUT}/routine_calendar.json', encoding='utf-8'))
R = {r['id']: r for r in C['루틴']}
PERIOD_KO = {'daily': '매일', 'weekly': '매주', 'monthly': '매월', 'quarterly': '분기', 'yearly': '연 1회'}
WEEK = ['월', '화', '수', '목', '금', '토', '일']
COLOR = {'밀림': 'var(--critical)', '지금': 'var(--serious)', '할 일 있음': 'var(--serious)', '임박': 'var(--warning)',
         '정상': 'var(--good)', '기록 없음': 'var(--text-muted)'}
WHO = {'사람': 'var(--s2)', '세션': 'var(--s1)', '사람+세션': 'var(--s7)', 'GAS': 'var(--s3)', 'GitHub': 'var(--s4)'}

# ── 1. 탭 버튼 · JS 배열 · 힌트
NEW_BTN = ('  <button role="tab" data-pane="routine" aria-selected="false" '
           'title="무엇을 · 언제 · 누가 — 루틴의 다음 예정일과 밀린 것을 실물 파일에서 계산합니다 (2026-09-08)">'
           '운영 캘린더</button>\n  <span class="hint" id="tabHint">')
assert html.count('  <span class="hint" id="tabHint">') == 1
html = html.replace('  <span class="hint" id="tabHint">', NEW_BTN, 1)
_arr = "['ov','queue','audit','quant','detail','index','priceonly','core']"
assert _arr in html
html = html.replace(_arr, "['ov','queue','audit','quant','detail','index','priceonly','core','routine']", 1)
_hint_key = "core: '코어 게이트는 기계가 표시만 하고, 코어에 무엇을 넣을지는 사람이 core_watch.csv에 적습니다 — 이 탭은 둘을 나란히 놓습니다'"
assert _hint_key in html
html = html.replace(_hint_key, _hint_key + ",\n    routine: '루틴의 정책은 routines.json 한 곳, 마지막 실행일은 각 루틴이 남긴 실물 파일에서 — 밀림은 실패가 아니라 알려야 할 사실입니다'", 1)


def chip(text, color):
    return f'<span class="chip" style="border-color:{color};color:{color}">{e(text)}</span>'


def tile(lbl, val, note, color='var(--text-primary)'):
    return (f'<div class="tile"><div class="lbl">{e(lbl)}</div><div class="val" style="color:{color}">{e(str(val))}</div>'
            f'<div class="note">{e(note)}</div></div>')


cnt = C['집계']
now_list = [r for r in C['루틴'] if r['상태'] in ('밀림', '지금', '할 일 있음')]
soon = [r for r in C['루틴'] if r['상태'] == '임박']
tiles = ''.join([
    tile('지금 할 것', len(now_list), ' · '.join(r['이름'].split(' (')[0] for r in now_list) or '없음',
         'var(--critical)' if now_list else 'var(--good)'),
    tile('임박 (3일 안)', len(soon), ' · '.join(r['이름'].split(' (')[0] for r in soon) or '없음', 'var(--warning)' if soon else 'var(--text-primary)'),
    tile('주간 예산', f"{C['주간_예산_분'] / 60:.1f}h", f"월간 +{C['월간_예산_분']}분 · 분기 +{C['분기_예산_분']}분 — 인터뷰의 주 8h 안"),
    tile('기록 없는 루틴', cnt.get('기록 없음', 0), '사람 행동이라 파일이 안 남는 것 — 체크리스트로만 본다', 'var(--text-muted)'),
])

# ── 2. 이번 주 표 (월~일)
today = C['생성일']
import datetime as _dt
monday = _dt.date.fromisoformat(C['이번주']['월요일'])
cells = []
for i, wd in enumerate(WEEK):
    d = monday + _dt.timedelta(days=i)
    ids = C['이번주']['표'].get(wd, [])
    is_today = d.isoformat() == today
    items = ''.join(
        f'<div style="margin:6px 0;font-size:11.5px;line-height:1.45">{chip(R[i_]["누가"], WHO.get(R[i_]["누가"], "var(--border)"))} '
        f'<b>{e(R[i_]["이름"].split(" (")[0])}</b><br><span style="color:var(--text-muted)">{e(R[i_]["언제"])}'
        f'{" · " + str(R[i_]["시간_분"]) + "분" if R[i_]["시간_분"] else ""}</span> {chip(R[i_]["상태"], COLOR[R[i_]["상태"]])}</div>'
        for i_ in ids) or '<div style="font-size:11.5px;color:var(--text-muted);margin-top:6px">—</div>'
    cells.append(
        f'<div style="background:var(--surface-{2 if is_today else 1});border:1px solid {"var(--s1)" if is_today else "var(--border)"};'
        f'border-radius:10px;padding:10px 12px;min-width:0">'
        f'<div style="font-size:12px;font-weight:700;color:{"var(--s1)" if is_today else "var(--text-secondary)"}">{wd} <span style="font-weight:400;color:var(--text-muted)">{d.strftime("%m/%d")}{" · 오늘" if is_today else ""}</span></div>'
        f'{items}</div>')
week_html = '<div style="display:grid;grid-template-columns:repeat(7,1fr);gap:8px">' + ''.join(cells) + '</div>'

# ── 3. 지금 할 것 목록
now_rows = ''.join(
    f'<tr><td style="text-align:left">{chip(r["상태"], COLOR[r["상태"]])}</td><td style="text-align:left"><b>{e(r["이름"])}</b></td>'
    f'<td style="text-align:left">{chip(r["누가"], WHO.get(r["누가"], "var(--border)"))}</td>'
    f'<td style="text-align:left;white-space:normal;font-size:11.5px" class="why">{e(r["무엇"])}</td>'
    f'<td style="text-align:left;font-size:11px;color:var(--text-muted)">{e(r["근거_문구"])}</td></tr>'
    for r in now_list) or '<tr><td colspan="5" style="text-align:left;color:var(--text-muted)">지금 밀린 루틴이 없습니다.</td></tr>'

# ── 4. 루틴 전체 표 (주기별)
def routine_rows(per):
    rs = [r for r in C['루틴'] if r['주기'] == per]
    out = []
    for r in rs:
        when = r['언제']
        if r['주기'] == 'weekly' and r['요일'] is not None:
            when = f"{WEEK[r['요일']]}요일 · {when}"
        last = r['마지막_실행'] or '—'
        out.append(
            f'<tr><td style="text-align:left"><b>{e(r["이름"])}</b><div class="why" style="margin-top:3px">{e(r["무엇"])}</div>'
            f'<div style="font-size:10.5px;color:var(--text-muted);margin-top:2px">근거: {e(r["근거"])}</div></td>'
            f'<td style="text-align:left">{e(when)}</td><td>{chip(r["누가"], WHO.get(r["누가"], "var(--border)"))}</td>'
            f'<td>{r["시간_분"] or "—"}</td>'
            f'<td>{e(last)}<div style="font-size:10.5px;color:var(--text-muted)">{e(r["근거_문구"])}</div></td>'
            f'<td>{e(r["다음_예정"] or "—")}</td><td>{chip(r["상태"], COLOR[r["상태"]])}</td></tr>')
    return ''.join(out)


def section(per, title):
    return (f'<h2>{title}</h2>\n<div class="card scroll"><table>'
            '<thead><tr><th style="text-align:left">루틴 · 무엇</th><th style="text-align:left">언제</th><th>누가</th><th>분</th>'
            '<th>마지막 실행</th><th>다음 예정</th><th>상태</th></tr></thead>'
            f'<tbody>{routine_rows(per)}</tbody></table></div>\n')


PANE = f"""
<section class="pane" id="pane-routine" hidden>

<details class="warn"><summary>⚠ 이 탭이 하는 일 — 루틴을 대신 실행하지 않습니다<span class="sfx"></span></summary><div class="dbody">
  정책(무엇·언제·누가·시간)은 <code>routines.json</code> 한 곳에 있고, <b>「마지막으로 한 날」은 여기 적지 않습니다</b> — 각 루틴이
  남긴 실물 파일(run_baseline.json · macro_latest.json · ark_holdings · deep_analysis_index.csv · drive_sync …)에서 9ae층이
  매 실행 읽어 다음 예정일과 상태를 계산합니다. 사람이 보기만 하는 루틴(주간 점검·킬 기준 재평가)은 파일이 안 남으므로
  <b>「기록 없음」</b>으로 두고 지어내지 않습니다. 상태 규칙: 예정일 + 허용 경과일을 넘기면 <b>밀림</b>, 예정일만 지났으면
  <b>지금</b>, 3일 안이면 <b>임박</b>. 밀림은 검사 실패가 아니라 알려야 할 사실입니다.
</div></details>

<div class="tiles">{tiles}</div>

<h2>1. 이번 주 ({C['이번주']['월요일']} 주 · 오늘 {today} {C['요일']}요일)</h2>
<div class="card">{week_html}
  <div class="cap">매주 반복은 요일 자리에, 월간·분기 루틴은 다음 예정일이 이번 주 안일 때만 그 날에 뜹니다. 매일 자동(GAS 트리거)은 7절에만 둡니다. 목요일이 중심입니다 — GitHub 시세 수집이 한 바퀴 도는 날이라 그 뒤에 파이프라인 → 시트 업로드 → 점검 순서로 이어집니다.</div>
</div>

<h2>2. 지금 할 것 (밀림 · 예정일 지남 · 열린 대기열)</h2>
<div class="card scroll"><table>
  <thead><tr><th style="text-align:left">상태</th><th style="text-align:left">루틴</th><th style="text-align:left">누가</th><th style="text-align:left">무엇</th><th style="text-align:left">근거</th></tr></thead>
  <tbody>{now_rows}</tbody></table></div>

{section('weekly', '3. 매주')}
{section('monthly', '4. 매월')}
{section('quarterly', '5. 분기 (실적 시즌 뒤 — 2·5·8·11월)')}
{section('yearly', '6. 연 1회')}
{section('daily', '7. 매일 (자동 — 사람은 안 봅니다)')}

<div class="pend">
  <b>바꾸는 법</b> — 루틴을 더하거나 요일·주기를 바꾸려면 <code>06_데이터·대장/routines.json</code>만 고칩니다(세션에 말해도 됩니다).
  이 탭과 <code>04_가이드문서/운영_타임테이블.md</code>는 그 파일에서 매 실행 다시 구워집니다 — 둘 중 하나를 손으로 고치면 다음 실행에 씻깁니다.
</div>

</section>
"""
ANCHOR = '<section class="pane" id="pane-core"'
idx = html.index(ANCHOR)
close_idx = html.index('\n</section>\n', idx) + len('\n</section>\n')
html = html[:close_idx] + PANE + html[close_idx:]
open(SRC, 'w', encoding='utf-8').write(html)

# ── 5. 문서: 정책만 (날짜 없음)
def md_rows(per):
    rs = [r for r in C['루틴'] if r['주기'] == per]
    lines = []
    for r in rs:
        when = r['언제']
        if r['주기'] == 'weekly' and r['요일'] is not None:
            when = f"{WEEK[r['요일']]}요일 · {when}"
        lines.append(f"| {r['이름']} | {when} | {r['누가']} | {r['시간_분'] or '—'} | {r['무엇']} |")
    return '\n'.join(lines)


md = f"""# 운영 타임테이블 — 무엇을 · 언제 · 누가

이 문서는 `06_데이터·대장/routines.json`에서 자동으로 구워진다(손으로 고치면 다음 파이프라인 실행에 씻긴다 — 고칠 것은 routines.json).
**지금 어느 루틴이 밀렸는지, 다음 예정일이 언제인지는 여기 적지 않는다** — 적는 순간 낡는다. 그것은 통합 대시보드
「운영 캘린더」 탭이 매 실행 실물 파일에서 계산해 보여 준다. 여기는 정책만 있다.

주간 예산 {C['주간_예산_분']}분 · 월간 +{C['월간_예산_분']}분 · 분기 +{C['분기_예산_분']}분 — 인터뷰에서 밝힌 주 8시간 안이다.

## 한 주의 모양

목요일이 중심이다. GitHub Actions 시세 수집이 평일 아침 20종목씩 돌아 목요일에 한 바퀴가 끝나므로, 그 뒤에
**파이프라인 재실행(세션) → sheet_export.csv 새 버전 업로드 + ① 지표 새로고침(사람) → 주간 점검(사람)** 순서로 잇는다.
월요일엔 일요일에 돈 예약 작업(주간 스냅샷·공시 감지)의 결과만 인덱스 탭에서 확인한다. 심층분석 1종목은 주말이나
여유 있는 저녁에 넣는다.

## 매주

| 루틴 | 언제 | 누가 | 분 | 무엇 |
|---|---|---|---|---|
{md_rows('weekly')}

## 매월

| 루틴 | 언제 | 누가 | 분 | 무엇 |
|---|---|---|---|---|
{md_rows('monthly')}

## 분기 (실적 시즌 뒤 — 2·5·8·11월 중순)

| 루틴 | 언제 | 누가 | 분 | 무엇 |
|---|---|---|---|---|
{md_rows('quarterly')}

## 연 1회

| 루틴 | 언제 | 누가 | 분 | 무엇 |
|---|---|---|---|---|
{md_rows('yearly')}

## 매일 (자동)

| 루틴 | 언제 | 누가 | 분 | 무엇 |
|---|---|---|---|---|
{md_rows('daily')}

## 세션에 말하는 한 마디 (복사해서 쓰는 문장)

「파이프라인 돌려줘」 · 「PLTR 분석해줘」 · 「매크로 갱신」(+ FRED 링크 두 줄) · 「ARK 갱신」(PDF 7개 둔 뒤) · 「워크북 재빌드 대기열 처리해줘」 ·
「재배분표 v6 만들어줘」 · 「이 질문을 골든 질문에 넣어줘: …」

## 하지 말 것 (사고 대장에서 온 규칙)

시트 격자에 직접 타이핑하지 않는다(onEdit이 전략을 덮는다). 큰 파일의 base64를 손으로 다루지 않는다(큰 파일은 「새 버전 업로드」).
sheet_export.csv를 지우고 새로 올리지 않는다(파일 ID가 바뀌고 같은 이름이 둘이 되면 시트가 멈춘다). 05_파이프라인코드 파일을
손으로 고치지 않는다(다음 배포에 씻긴다 — 세션에 말한다). 토큰·키·파일 ID를 문서나 시트 셀에 적지 않는다.
"""
os.makedirs(os.path.dirname(MD), exist_ok=True)
open(MD, 'w', encoding='utf-8').write(md)
print(f"  OK 운영 캘린더 탭 삽입 — 루틴 {len(C['루틴'])} · 지금 할 것 {len(now_list)} · 임박 {len(soon)} · 문서 {os.path.basename(MD)}")
