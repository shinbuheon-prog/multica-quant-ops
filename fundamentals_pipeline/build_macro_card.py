# -*- coding: utf-8 -*-
"""「퀀트 기반」 탭 매크로 카드(LEI v1) — 9ad층 산출물(macro_latest.json)을 그대로 그린다.

★ 규칙
  · 숫자는 전부 macro_latest.json에서 온다. 여기서 계산하지 않는다(계산은 한 벌 — 9ad층).
  · 국면 라벨·점수·권고를 쓰지 않는다. 방향 화살표와 부호·경과일만 보여 준다.
  · 파일이 없거나 「있음: false」면 「미수집」 카드를 그린다 — 지어낸 숫자로 채우지 않는다.
  · 결과물 quant_macro.html은 build_ops_dash.py가 트라이팟·레버리지 참고 카드 다음에 끼운다.
"""
import html
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = f'{BASE}/pipeline/out/macro_latest.json'
DST = f'{BASE}/quant_macro.html'

M = json.load(open(SRC, encoding='utf-8')) if os.path.exists(SRC) else {'있음': False, '이유': '9ad층 미실행'}


def _fmt(v, unit):
    if v is None:
        return '<span style="color:var(--text-muted)">—</span>'
    if unit == '%p':
        return f"{v:+.2f}%p"
    if unit == '%':
        return f"{v:+.2f}%"
    return f"{v:,}"


def _val(v, unit):
    if v is None:
        return '—'
    if unit == '지수':
        return f"{v:,.3f}"
    if unit == '%':
        return f"{v:.2f}%"
    if unit == '백만달러' or unit.startswith('천호'):
        return f"{int(v):,}"
    return f"{v}"


HEAD = ('<div class="card" style="margin:0 0 22px;padding:24px 26px">\n'
        '  <div style="font-size:12px;color:var(--text-muted);font-weight:640;letter-spacing:.02em;margin-bottom:7px">'
        '매크로 국면 · LEI v1 (표시만 · 판정 없음)</div>\n')

if not M.get('있음'):
    body = (HEAD +
            '  <div style="font-size:22px;font-weight:800;margin:0 0 10px;color:var(--text-primary)">거시 지표 — 미수집</div>\n'
            f'  <div style="font-size:12.5px;color:var(--text-secondary)">{html.escape(M.get("이유", ""))}. '
            '세션에서 Alpha Vantage 경제지표 6종을 받아 <code>macro_collect.py</code>에 옮겨 적으면 채워집니다. '
            '숫자를 지어내지 않습니다.</div>\n</div>\n')
else:
    warn = ''
    if M.get('갱신_필요'):
        warn = (f'<span style="color:var(--critical);font-weight:700"> · ⚠갱신 필요 ({M["조회_경과일"]}일 경과)</span>')
    rows = []
    for sid, r in M['시리즈'].items():
        stale = ' <span style="color:var(--warning)">⚠낡음</span>' if r.get('낡음') else ''
        cu = r['변화단위']
        rows.append(
            '      <tr>'
            f'<td style="text-align:left"><b>{html.escape(r["이름"])}</b><br><span style="font-size:11px;color:var(--text-muted)">{html.escape(r["LEI역할"])} · {"FRED" if r.get("출처") == "fred_txt" else "AV"}</span></td>'
            f'<td>{r["최신월"][:7]}{stale}</td>'
            f'<td style="font-variant-numeric:tabular-nums">{_val(r["값"], r["단위"])}</td>'
            f'<td style="font-variant-numeric:tabular-nums">{_fmt(r["전월비"], cu)}</td>'
            f'<td style="font-variant-numeric:tabular-nums">{_fmt(r["3개월전비"], cu)}</td>'
            f'<td style="font-variant-numeric:tabular-nums">{_fmt(r["12개월전비"], cu)}</td>'
            f'<td style="font-size:16px">{r["방향"]}</td></tr>')
    D = M['파생']
    sp = D['spread_10y_3m']
    sp_color = 'var(--critical)' if sp['역전'] else 'var(--good)'
    hist = ' · '.join(f"{h['월'][2:]} {h['값']:+.2f}" if h['값'] is not None else f"{h['월'][2:]} —"
                      for h in sp['최근12개월'])
    derived = [
        (sp['이름'], _fmt(sp['값'], '%p'), sp_color, f"{sp['월'][:7]} · {'역전' if sp['역전'] else '정상(양수)'} · " + html.escape(sp['설명'])),
        (D['cpi_yoy']['이름'], _fmt(D['cpi_yoy']['값'], '%'), 'var(--text-primary)', f"{D['cpi_yoy']['월'][:7]} 관측 · 지수 원값을 12개월 전과 나눈 것"),
        (D['real_fedfunds']['이름'], _fmt(D['real_fedfunds']['값'], '%p'), 'var(--text-primary)', html.escape(D['real_fedfunds']['설명'])),
        (D['sahm_input']['이름'], _fmt(D['sahm_input']['값'], '%p'), 'var(--text-primary)', html.escape(D['sahm_input']['설명']) + ' ' + html.escape(D['sahm_input']['결측_영향'])),
    ]
    dcards = ''.join(
        '    <div style="background:var(--surface-2);border-radius:10px;padding:12px 14px;display:flex;justify-content:space-between;align-items:center;gap:14px">\n'
        f'      <div><div style="font-size:13.5px;font-weight:700;margin-bottom:3px">{html.escape(n)}</div>'
        f'<div style="font-size:11.5px;color:var(--text-secondary)">{note}</div></div>\n'
        f'      <div style="text-align:right;white-space:nowrap;font-size:16px;font-weight:800;color:{c};font-variant-numeric:tabular-nums">{v}</div>\n'
        '    </div>\n' for n, v, c, note in derived)
    unav = ''.join(f'<li><b>{html.escape(u["이름"])}</b> — {html.escape(u["출처"])}</li>' for u in M['미수집'])
    body = (HEAD +
            '  <div style="font-size:22px;font-weight:800;margin:0 0 6px;color:var(--text-primary)">경기선행 요소 — 받을 수 있는 것만, 방향만</div>\n'
            f'  <div style="font-size:12px;color:var(--text-muted);margin:0 0 14px">Alpha Vantage 6종 + FRED 텍스트 페이지 2종(2026-09-08부터) · 세션 조회일 <b>{M["기준일"]}</b>{warn} · '
            '이 카드는 <b>종합 점수도 국면 판정도 내지 않습니다</b>. 화살표는 3개월 전 대비 부호이고, 문턱(스프레드 0 · Sahm 0.5%p)은 원저자의 것입니다. '
            '종목 점수·비중은 이 카드를 읽지 않습니다.</div>\n'
            '  <hr style="border:none;border-top:1px solid var(--border);margin:0 0 14px">\n'
            '  <div class="scroll"><table id="tMacro" style="width:100%">\n'
            '    <thead><tr><th style="text-align:left">지표</th><th>최신월</th><th>값</th><th>전월비</th><th>3개월전비</th><th>12개월전비</th><th>방향</th></tr></thead>\n'
            '    <tbody>\n' + '\n'.join(rows) + '\n    </tbody></table></div>\n'
            '  <div style="font-size:11px;color:var(--text-muted);margin:8px 0 14px">내구재·CPI·주택허가·소비자심리는 %, 금리·실업률은 %p. 결측(&#39;.&#39;)은 빈 칸 — 다른 달로 채우지 않았습니다.</div>\n'
            '  <div style="display:flex;flex-direction:column;gap:8px;margin-bottom:14px">\n' + dcards + '  </div>\n'
            f'  <div style="font-size:11px;color:var(--text-muted);margin:0 0 14px">스프레드 최근 12개월(%p): {hist}</div>\n'
            '  <div class="pend" style="margin:0">\n'
            '    <b>LEI 항목 중 이 시스템이 못 받는 것 — 자리만 비워 둡니다</b>\n'
            f'    <ul style="margin:6px 0 0 18px;font-size:12px;line-height:1.7">{unav}</ul>\n'
            '    <div style="font-size:11.5px;color:var(--text-secondary);margin-top:6px">주택허가·미시간 심리는 FRED 텍스트 페이지(fred.stlouisfed.org/data/ID.txt)를 세션이 읽어 두 번 추출·대조한 값입니다. 주간 실업수당 청구·S&P500은 페이지가 잘려 이 길로는 못 받습니다 — 사용자가 CSV를 06_데이터·대장/fred/ 에 두면 들어옵니다. '
            'ISM·컨퍼런스보드는 유료라 대용값만 씁니다.</div>\n'
            '  </div>\n</div>\n')

open(DST, 'w', encoding='utf-8').write(body)
print(f"→ {DST} ({len(body):,}자 · {'채움' if M.get('있음') else '미수집 카드'})")
