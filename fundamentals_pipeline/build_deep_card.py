# -*- coding: utf-8 -*-
"""「종목별 상세」 탭 머리 — 심층분석 색인 인포그래픽. 9af층 산출물(deep_index_latest.json)을 그대로 그린다.

★ 투트랙의 그림 쪽 (2026-09-08 밤)
  누적 쪽: deep_analysis_index.csv — 사람이 한 줄씩 아래로 붙인다(옛 행을 지우지 않는다).
  그림 쪽: 이 카드 — 매 실행 다시 굽는다. **여기서 숫자를 만들지 않는다**(계산은 9af 한 벌).

★ 규칙
  · 행이 없으면 「아직 없음」 카드를 그린다 — 빈 축에 점을 지어내지 않는다.
  · 스킬점수와 시트 투자점수는 산식이 다르다. 산점도에 45도선을 그어 **나란히** 두되, 차이를 「오차」라
    부르지 않는다(둘 중 무엇이 옳은지 이 화면은 모른다).
  · 커버리지 막대의 분모는 유니버스이고, 미분석분은 회색이다 — 0점이 아니라 「아직 없음」이다.
"""
import html
import json
import os

import deep_chart_render as _dcr

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = f'{BASE}/pipeline/out/deep_index_latest.json'
CHART_SRC = f'{BASE}/pipeline/out/deep_chart_latest.json'
DST = f'{BASE}/deep_card.html'

D = json.load(open(SRC, encoding='utf-8')) if os.path.exists(SRC) else {'있음': False}
e = html.escape

HEAD = ('<div class="card" style="margin:0 0 20px;padding:22px 24px">\n'
        '  <div style="font-size:12px;color:var(--text-muted);font-weight:640;letter-spacing:.02em;margin-bottom:7px">'
        '심층분석 색인 · 그림 트랙 (누적은 <code>deep_analysis_index.csv</code>, 이 카드는 매 실행 다시 굽습니다)</div>\n')

if not D.get('있음'):
    body = (HEAD +
            '  <div style="font-size:20px;font-weight:800;margin:0 0 8px">아직 분석된 종목이 없습니다</div>\n'
            '  <div style="font-size:12.5px;color:var(--text-secondary)">'
            '<code>06_데이터·대장/deep_analysis_index.csv</code>에 <code>ticker,analyzed_on,skill_score,skill_verdict,file,note</code> '
            '한 줄을 붙이면 다음 실행에서 이 자리에 커버리지·신선도·판정 분포·점수 대조가 그려집니다. '
            '지금은 빈 축에 점을 지어내지 않습니다.</div>\n</div>\n')
else:
    C, F, V = D['커버리지'], D['신선도'], D['판정분포']
    n, uni, done = D['티커수'], C['유니버스'], C['분석됨']
    pct = C['비율_pct'] or 0.0

    # ── 1. 커버리지 막대 (분모 = 유니버스) ──────────────────────────────
    w_done = max(pct, 0.6)                       # 1종목도 눈에 보이도록 최소 폭 — 숫자는 옆에 그대로 적는다
    cover = (
        '  <div style="display:flex;align-items:baseline;gap:10px;margin:0 0 6px">'
        f'<div style="font-size:30px;font-weight:850;font-variant-numeric:tabular-nums;line-height:1">{done}<span style="font-size:16px;color:var(--text-muted);font-weight:700"> / {uni}</span></div>'
        f'<div style="font-size:12.5px;color:var(--text-secondary)">유니버스 대비 <b>{pct}%</b> — 남은 {C["남음"]}종목은 <b>0점이 아니라 「아직 없음」</b>입니다</div></div>\n'
        '  <div style="height:12px;border-radius:99px;background:var(--surface-2);overflow:hidden;display:flex;margin:0 0 4px">'
        f'<div style="width:{w_done:.2f}%;background:var(--s1)"></div></div>\n')

    # ── 2. 신선도 · 판정 분포 (칩 줄) ────────────────────────────────────
    def chips(d, colors):
        return ''.join(
            f'<div style="display:flex;align-items:center;gap:7px;padding:7px 12px;border-radius:9px;'
            f'background:var(--surface-2);{"opacity:.5" if not v else ""}">'
            f'<span style="width:8px;height:8px;border-radius:99px;background:{colors.get(k, "var(--text-muted)")}"></span>'
            f'<span style="font-size:12px;color:var(--text-secondary)">{e(k)}</span>'
            f'<b style="font-size:14px;font-variant-numeric:tabular-nums">{v}</b></div>'
            for k, v in d.items())

    fresh = chips(F, {'유효': 'var(--good)', '임박': 'var(--warning)', '만료': 'var(--critical)'})
    verd = chips(V, {'매수': 'var(--good)', '중립': 'var(--text-muted)', '매도': 'var(--critical)'})

    # ── 3. 산점도 — 스킬점수(가로) vs 시트 투자점수(세로), 둘 다 10점 만점 ──
    P = D['쌍']
    SZ, PAD = 210, 30
    def _x(v):
        return PAD + (v / 10.0) * (SZ - PAD - 8)
    def _y(v):
        return (SZ - PAD) - (v / 10.0) * (SZ - PAD - 8)
    grid = ''.join(
        f'<line x1="{_x(g):.1f}" y1="{_y(0):.1f}" x2="{_x(g):.1f}" y2="{_y(10):.1f}" stroke="var(--border)" stroke-width="1"/>'
        f'<line x1="{_x(0):.1f}" y1="{_y(g):.1f}" x2="{_x(10):.1f}" y2="{_y(g):.1f}" stroke="var(--border)" stroke-width="1"/>'
        for g in (0, 2.5, 5, 7.5, 10))
    ticks = ''.join(
        f'<text x="{_x(g):.1f}" y="{SZ - PAD + 14:.1f}" font-size="9" fill="var(--text-muted)" text-anchor="middle">{g:g}</text>'
        f'<text x="{PAD - 6:.1f}" y="{_y(g) + 3:.1f}" font-size="9" fill="var(--text-muted)" text-anchor="end">{g:g}</text>'
        for g in (0, 5, 10))
    dots = ''.join(
        f'<circle cx="{_x(p["skill"]):.1f}" cy="{_y(p["sheet"]):.1f}" r="5" fill="var(--s1)" fill-opacity=".85" stroke="var(--surface)" stroke-width="1.5"/>'
        f'<text x="{_x(p["skill"]) + 9:.1f}" y="{_y(p["sheet"]) + 3.5:.1f}" font-size="10" font-weight="700" fill="var(--text-primary)">{e(p["ticker"])}</text>'
        for p in P)
    scatter = (
        f'<svg viewBox="0 0 {SZ + 46} {SZ + 6}" width="100%" style="max-width:300px" role="img" aria-label="스킬점수와 시트 투자점수 대조">'
        f'{grid}'
        f'<line x1="{_x(0):.1f}" y1="{_y(0):.1f}" x2="{_x(10):.1f}" y2="{_y(10):.1f}" stroke="var(--text-muted)" stroke-width="1" stroke-dasharray="4 3"/>'
        f'{ticks}{dots}'
        f'<text x="{_x(5):.1f}" y="{SZ + 2:.1f}" font-size="9.5" fill="var(--text-secondary)" text-anchor="middle">스킬점수(심층분석)</text>'
        f'<text x="11" y="{_y(5):.1f}" font-size="9.5" fill="var(--text-secondary)" text-anchor="middle" transform="rotate(-90 11 {_y(5):.1f})">시트 투자점수</text>'
        '</svg>')
    if not P:
        scatter = ('<div style="font-size:12px;color:var(--text-muted);padding:24px 0">두 점수가 다 있는 종목이 아직 없습니다 — '
                   '점을 지어내지 않습니다.</div>')
    gap = ''.join(
        f'<tr><td style="text-align:left"><b>{e(p["ticker"])}</b></td>'
        f'<td class="num">{p["skill"]:g}</td><td class="num">{p["sheet"]:g}</td>'
        f'<td class="num" style="color:{"var(--text-muted)" if abs(p["diff"]) < 0.05 else ("var(--good)" if p["diff"] > 0 else "var(--critical)")}">'
        f'{"±0.0" if abs(p["diff"]) < 0.05 else format(p["diff"], "+.1f")}</td></tr>'
        for p in P) or '<tr><td colspan="4" style="text-align:left;color:var(--text-muted)">—</td></tr>'

    # ── 4. 월별 누적 막대 ──────────────────────────────────────────────
    MO = D['월별']
    mx = max(MO.values()) if MO else 1
    bars = ''.join(
        f'<div style="display:flex;flex-direction:column;align-items:center;gap:5px;min-width:38px">'
        f'<div style="font-size:11px;font-weight:700;font-variant-numeric:tabular-nums">{v}</div>'
        f'<div style="width:22px;height:{max(6, int(46 * v / mx))}px;border-radius:4px 4px 0 0;background:var(--s1);opacity:.8"></div>'
        f'<div style="font-size:9.5px;color:var(--text-muted)">{e(k[2:])}</div></div>'
        for k, v in MO.items()) or '<div style="font-size:12px;color:var(--text-muted)">—</div>'

    todo = (' · '.join(D['재분석_후보']) if D['재분석_후보']
            else f"없음 — 전부 {D['만료_허용일']}일 안입니다")
    outside = C['유니버스_밖']
    out_note = ('' if not outside else
                f'<div style="font-size:11.5px;color:var(--warning);margin-top:6px">유니버스 밖 색인 {len(outside)}건: '
                f'{e(" · ".join(outside))} — 시트에 없는 종목이라 「스킬점수·심층분석」 열로 가지 못합니다.</div>')

    body = (HEAD +
            '  <div style="font-size:20px;font-weight:800;margin:0 0 12px">심층분석은 어디까지 왔나</div>\n'
            + cover +
            f'  <div style="font-size:11px;color:var(--text-muted);margin:0 0 16px">색인 원본 {D["행수"]}행 · 티커 {n}개 · 재분석 후보: {e(todo)}</div>\n'
            + out_note +
            '  <div style="display:flex;flex-wrap:wrap;gap:8px;margin:0 0 8px">' + fresh + '</div>\n'
            f'  <div style="font-size:11px;color:var(--text-muted);margin:0 0 12px">신선도 — {D["임박_기준일"]}일부터 임박, {D["만료_허용일"]}일 넘기면 만료(값은 지우지 않고 ⚠만 붙습니다).</div>\n'
            '  <div style="display:flex;flex-wrap:wrap;gap:8px;margin:0 0 18px">' + verd + '</div>\n'
            '  <hr style="border:none;border-top:1px solid var(--border);margin:0 0 16px">\n'
            '  <div style="display:flex;flex-wrap:wrap;gap:22px;align-items:flex-start">\n'
            '    <div style="flex:1 1 280px;min-width:250px">\n'
            '      <div style="font-size:13px;font-weight:700;margin-bottom:6px">두 점수 대조 — 합치지 않습니다</div>\n'
            '      <div style="font-size:11.5px;color:var(--text-secondary);margin-bottom:8px">가로는 <b>스킬점수</b>(stock-deep-analysis 5항목), 세로는 시트 <b>투자점수</b>(사람 루브릭 5항목). '
            '산식이 다르므로 점선(45도)에서 벗어나는 것은 <b>오차가 아니라 관점 차이</b>입니다 — 어느 쪽이 옳은지 이 화면은 판단하지 않습니다.</div>\n'
            f'      {scatter}\n'
            '      <div class="scroll" style="margin-top:8px"><table style="width:100%">'
            '<thead><tr><th style="text-align:left">티커</th><th>스킬</th><th>시트</th><th>차이</th></tr></thead>'
            f'<tbody>{gap}</tbody></table></div>\n'
            '    </div>\n'
            '    <div style="flex:1 1 200px;min-width:180px">\n'
            '      <div style="font-size:13px;font-weight:700;margin-bottom:6px">월별 분석 건수</div>\n'
            '      <div style="font-size:11.5px;color:var(--text-secondary);margin-bottom:12px">색인에 붙은 행의 분석일 기준. 같은 종목을 다시 분석하면 그 달에 한 건 더 쌓입니다.</div>\n'
            '      <div style="display:flex;align-items:flex-end;gap:10px;flex-wrap:wrap">' + bars + '</div>\n'
            '    </div>\n'
            '  </div>\n'
            '  <div class="pend" style="margin:16px 0 0">\n'
            '    <b>투트랙이 갈라지지 않는 이유</b><br>\n'
            '    누적 트랙(<code>deep_analysis_index.csv</code>)은 <b>사람만 씁니다</b> — 파이프라인은 읽기만 하고 한 줄도 고치지 않습니다. '
            '그림 트랙(이 카드)은 <b>파이프라인만 씁니다</b> — 매 실행 통째로 다시 굽고 사람이 손대지 않습니다. '
            '그래서 둘이 어긋날 자리가 없습니다. 구글 드라이브에 올린 사본은 <b>보기용</b>이며, 거기서 고친 값은 이 화면에 오지 않습니다.\n'
            '  </div>\n</div>\n')

# ── 5. 종목별 그래프 — 9ah층 산출물(deep_chart_latest.json)을 종목마다 접이식으로 붙인다 ──
#    ★ 2026-09-08 밤: 사용자가 「그래프도 만들어줘」라고 한 아지노모토 리포트를 계기로, 종목별
#      상세 탭에서 심층분석 리포트의 그림(추세·적정주가 비교·ROIC-WACC 등)을 바로 볼 수 있게
#      연계했다. 리포트가 있어도 그래프 데이터 파일(deep_chart_data/{티커}.json)이 없으면
#      아무것도 안 그린다 — 그래프를 지어내지 않는다.
CH = json.load(open(CHART_SRC, encoding='utf-8')) if os.path.exists(CHART_SRC) else {'있음': False}
if CH.get('있음'):
    blocks = ''.join(_dcr.render_ticker_panels(doc) for doc in CH['차트'].values())
    body += (
        '<div class="card" style="margin:0 0 20px;padding:22px 24px">\n'
        '  <div style="font-size:12px;color:var(--text-muted);font-weight:640;letter-spacing:.02em;margin-bottom:7px">'
        '종목별 그래프 · 심층분석 리포트의 그림 (deep_chart_data/*.json — 리포트 승인·색인 편입된 종목만)</div>\n'
        f'  <div style="font-size:20px;font-weight:800;margin:0 0 4px">{len(CH["차트"])}개 종목</div>\n'
        '  <div style="font-size:11.5px;color:var(--text-secondary);margin:0 0 14px">클릭하면 펼쳐집니다. '
        '리포트 본문(부록)에 이미 검증된 계산 도구 결과를 그대로 옮긴 그림이며, 여기서 새로 계산하지 않습니다.</div>\n'
        f'  {blocks}\n</div>\n'
    )

open(DST, 'w', encoding='utf-8').write(body)
print(f"→ {DST} ({len(body):,}자 · {'채움' if D.get('있음') else '빈 카드'}"
      f" · 그래프 {CH.get('그래프_있는_티커수', 0)}종목)")
