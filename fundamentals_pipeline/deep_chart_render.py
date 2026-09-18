# -*- coding: utf-8 -*-
"""심층분석 종목별 그래프 — 공용 SVG 렌더러 (9ah층/build_deep_card.py가 공유해서 쓴다).

★ 왜 별도 파일인가 (2026-09-08 밤)
  build_deep_card.py는 "심층분석 색인"(전 종목 커버리지) 카드 하나를 굽는다. 이 파일은 그 아래
  덧붙는 "종목별 그래프"(티커 하나하나의 트렌드·밸류에이션·ROIC 그림) 렌더러다. 종목마다 판올림
  스크립트를 새로 짜지 않도록, deep_chart_data/{티커}.json 하나의 공통 스키마(패널 3종:
  trend/bar_compare/bar_grouped)로 어떤 업종이든 그릴 수 있게 만들었다 -- 제조업(아지노모토:
  10년 매출·이익 추이 + DCF/RIM/Graham vs 컨센서스 + 세그먼트 ROIC-WACC)과 은행(MUFG: 예대금리차
  추이 + 정당PBR 시나리오 + 부문별 손익증감)이 서로 다른 지표를 쓰지만 패널 3종의 조합으로 둘 다
  표현된다.

★ 2026-09-08 밤, 가독성 개선 (사용자 지적: "카드박스 3장의 내용이 작아서 가독성이 떨어지고
  무슨 내용인지 하나도 와닿지가 않는다"):
  근본 원인은 미관이 아니라 산수였다 -- viewBox=560 너비 SVG를 flex:1 1 260px(3장 나란히)
  컨테이너에 구겨 넣으면 브라우저가 SVG 전체를 260/560 ≈ 0.46배로 축소해서 그린다. viewBox
  좌표계 안의 font-size는 그 축소율을 그대로 따라가므로, 예를 들어 "11px" 라벨은 화면에 실제로
  약 5px로 찍힌다 -- 확대해도 원래 안 보이게 설계된 셈이다. 고쳐야 할 건 "더 화려하게"가
  아니라 "축소율을 1에 가깝게" -- 그래서 ① 3장을 가로로 욱여넣던 배치를 세로 1열(패널마다
  카드 전체 너비)로 바꾸고 ② 그 늘어난 너비에 맞춰 viewBox 자체를 훨씬 크게(560→880) 다시 잡고
  ③ y축 눈금(기존엔 아예 없었다 -- 숫자 자체가 안 보이니 "와닿지" 않는 게 당연했다)과 각 선의
  마지막 값(가장 최근 실적)을 그래프 위에 직접 찍는 데이터 콜아웃을 더했다. 숫자를 새로 계산한
  건 하나도 없다 -- JSON에 이미 있는 마지막 원소를 좌표로 한 번 더 옮겼을 뿐이다.

★ 규칙 (기존 build_deep_card.py와 같은 원칙, 변함없음)
  · 여기서 숫자를 계산하지 않는다 -- JSON에 이미 있는 값을 좌표로 옮기기만 한다.
  · 색은 --good(양호)/--critical(경고)/--s1(강조)/--text-muted(중립) 대시보드 기존 토큰만 쓴다
    (라이트/다크 테마를 이 파일이 새로 신경 쓰지 않아도 되게).
  · 패널이 비어 있으면(값이 없으면) 그리지 않는다 -- 축만 있고 점이 없는 그래프를 만들지 않는다.
"""
import html as _html

TONE_VAR = {'good': 'var(--good)', 'warn': 'var(--critical)', 'accent': 'var(--s1)',
            'neutral': 'var(--text-muted)', 'gold': 'var(--warning)'}


def _e(s):
    return _html.escape(str(s))


def _fmt(v, d=1):
    if v is None:
        return '—'
    try:
        return f'{v:,.{d}f}'
    except (TypeError, ValueError):
        return str(v)


def _head(title, unit):
    """모든 패널이 공유하는 제목 줄 -- 기존보다 한 단계씩 키웠다(12.5→15 / 10.5→12.5)."""
    return (f'<div style="margin-bottom:10px"><div style="font-size:15px;font-weight:750;'
            f'letter-spacing:-.01em">{_e(title)}</div>'
            f'{f"<div style=font-size:12.5px;color:var(--text-muted);margin-top:2px>{_e(unit)}</div>" if unit else ""}</div>')


def _yticks(lo, hi, n=4):
    """0을 포함하는 n+1개의 "적당히 둥근" 눈금값. 데이터 재계산이 아니라 축 좌표 보조선일 뿐."""
    span = (hi - lo) or 1
    step = span / n
    return [lo + step * i for i in range(n + 1)]


# ── 패널 1: trend (배경 막대 1종 + 선 n종) ──────────────────────────────────
def render_trend(p, W=880, H=280, PAD_L=54, PAD_R=86, PAD_T=20, PAD_B=34):
    xs = p.get('x') or []
    lines = p.get('lines') or []
    bg = p.get('background_bar')
    if not xs or not lines:
        return ''
    n = len(xs)
    plot_w, plot_h = W - PAD_L - PAD_R, H - PAD_T - PAD_B
    step = plot_w / max(n - 1, 1)

    def X(i):
        return PAD_L + step * i

    svg_bars = ''
    bg_top_label = ''
    if bg and bg.get('values'):
        bv = bg['values']
        bmax = max((v for v in bv if v is not None), default=1) * 1.15 or 1
        bw = step * 0.56
        for i, v in enumerate(bv):
            if v is None:
                continue
            bh = plot_h * 0.46 * (v / bmax)
            x = X(i) - bw / 2
            y = (PAD_T + plot_h) - bh
            svg_bars += (f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" '
                         f'fill="var(--surface-2)" stroke="var(--border)" stroke-width=".6"/>')
        # 막대 계열의 마지막(최신) 값도 선처럼 콜아웃 -- 매출 규모를 숫자로 바로 확인
        last_bv = next((v for v in reversed(bv) if v is not None), None)
        if last_bv is not None:
            i_last = max(i for i, v in enumerate(bv) if v is not None)
            bh = plot_h * 0.46 * (last_bv / bmax)
            bg_top_label = (f'<text x="{X(i_last):.1f}" y="{(PAD_T+plot_h-bh-6):.1f}" font-size="11" '
                             f'font-weight="700" text-anchor="middle" fill="var(--text-secondary)">'
                             f'{_e(_fmt(last_bv,1))}</text>')

    all_vals = [v for ln in lines for v in ln.get('values', []) if v is not None]
    lmax = max(all_vals) if all_vals else 1
    lmin = min(0, min(all_vals) if all_vals else 0)
    span = (lmax - lmin) or 1
    # 여유폭 -- 맨 위 점이 그래프 상단에 바짝 붙지 않도록
    lmax_disp = lmax + span * 0.10

    def Y(v):
        return (PAD_T + plot_h) - (v - lmin) / (lmax_disp - lmin or 1) * plot_h

    # y축 눈금 + 가로 보조선 (기존엔 전혀 없었다 -- 숫자를 못 읽는 게 "안 와닿는다"의 핵심 원인)
    grid_lines, grid_labels = '', ''
    for gv in _yticks(lmin, lmax_disp, 4):
        gy = Y(gv)
        grid_lines += (f'<line x1="{PAD_L}" y1="{gy:.1f}" x2="{W-PAD_R}" y2="{gy:.1f}" '
                        f'stroke="var(--border)" stroke-width=".6" stroke-dasharray="2,3"/>')
        grid_labels += (f'<text x="{PAD_L-8:.1f}" y="{gy+3.5:.1f}" font-size="10.5" text-anchor="end" '
                         f'fill="var(--text-muted)">{_e(_fmt(gv,0))}</text>')

    colors = ['var(--s1)', 'var(--warning)', 'var(--good)', 'var(--critical)']
    svg_lines = ''
    legend = ''
    for k, ln in enumerate(lines):
        vals = ln.get('values') or []
        col = colors[k % len(colors)]
        pts = ' '.join(f'{X(i):.1f},{Y(v):.1f}' for i, v in enumerate(vals) if v is not None)
        emph = ln.get('emphasis')
        svg_lines += (f'<polyline points="{pts}" fill="none" stroke="{col}" '
                      f'stroke-width="{3 if emph else 2.2}" stroke-linejoin="round" stroke-linecap="round"/>')
        last_i = last_v = None
        for i, v in enumerate(vals):
            if v is None:
                continue
            r = 3.4 if emph else 2.8
            svg_lines += f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="{r:.1f}" fill="{col}"/>'
            last_i, last_v = i, v
        # 각 선의 최신값을 그래프 끝에 직접 표기 (데이터 콜아웃) -- 새 계산 아님, 마지막 원소 재사용
        if last_v is not None:
            svg_lines += (f'<text x="{X(last_i)+8:.1f}" y="{Y(last_v)+4:.1f}" font-size="12" '
                          f'font-weight="750" fill="{col}">{_e(_fmt(last_v,1))}</text>')
        legend += (f'<span style="display:inline-flex;align-items:center;gap:5px;margin-right:16px">'
                   f'<span style="width:10px;height:10px;border-radius:2px;background:{col};display:inline-block"></span>'
                   f'<span style="font-size:12px">{_e(ln.get("label", ""))}</span></span>')
    if bg:
        legend = (f'<span style="display:inline-flex;align-items:center;gap:5px;margin-right:16px">'
                  f'<span style="width:10px;height:10px;border-radius:2px;background:var(--surface-2);'
                  f'border:1px solid var(--border);display:inline-block"></span>'
                  f'<span style="font-size:12px">{_e(bg.get("label", ""))}</span></span>') + legend

    xlabels = ''.join(
        f'<text x="{X(i):.1f}" y="{H - 8:.1f}" font-size="11" fill="var(--text-muted)" text-anchor="middle">{_e(x)}</text>'
        for i, x in enumerate(xs) if n <= 14 or i % 2 == 0)
    zero_line = (f'<line x1="{PAD_L}" y1="{Y(0):.1f}" x2="{W-PAD_R}" y2="{Y(0):.1f}" stroke="var(--border)" stroke-width="1.2"/>'
                 if lmin < 0 else '')

    return (_head(p.get('title', ''), p.get('unit', ''))
            + f'<svg viewBox="0 0 {W} {H}" width="100%" style="display:block" role="img" aria-label="{_e(p.get("title",""))}">'
            f'{grid_lines}{grid_labels}{svg_bars}{bg_top_label}{zero_line}{svg_lines}{xlabels}</svg>'
            f'<div style="font-size:12px;margin-top:8px;line-height:1.7">{legend}</div>')


# ── 패널 2: bar_compare (단일 막대 n개, 가로형, 값에 부호 있을 수 있음) ──────
def render_bar_compare(p, W=880, ROW_H=42, LBL_W=248):
    items = [it for it in (p.get('items') or []) if it.get('value') is not None]
    if not items:
        return ''
    vals = [it['value'] for it in items]
    vmax = max(max(vals, default=0), 0)
    vmin = min(min(vals, default=0), 0)
    span = (vmax - vmin) or 1
    plot_w = W - LBL_W - 92
    zero_x = LBL_W + (0 - vmin) / span * plot_w
    H = ROW_H * len(items) + 14
    rows = ''
    for i, it in enumerate(items):
        y = 8 + i * ROW_H
        v = it['value']
        col = TONE_VAR.get(it.get('tone', 'neutral'), 'var(--text-muted)')
        bx = LBL_W + (min(v, 0) - vmin) / span * plot_w
        bw = abs(v) / span * plot_w
        bar_h = ROW_H - 15
        rows += (f'<text x="{LBL_W-12:.1f}" y="{y+bar_h/2+5:.1f}" font-size="12.5" text-anchor="end" '
                 f'fill="var(--text-secondary)" font-weight="{"700" if it.get("tone")=="accent" else "500"}">{_e(it["label"])}</text>'
                 f'<rect x="{bx:.1f}" y="{y:.1f}" width="{max(bw,1.5):.1f}" height="{bar_h:.1f}" rx="3.5" fill="{col}" '
                 f'fill-opacity="{".97" if it.get("tone")=="accent" else ".85"}"/>'
                 f'<text x="{(LBL_W + (v - vmin)/span*plot_w + (8 if v>=0 else -8)):.1f}" y="{y+bar_h/2+5:.1f}" font-size="13" '
                 f'font-weight="750" fill="var(--text-primary)" text-anchor="{"start" if v>=0 else "end"}">'
                 f'{_e(_fmt(v, it.get("decimals", 0)))}{_e(it.get("suffix",""))}</text>')
    zero_line = (f'<line x1="{zero_x:.1f}" y1="2" x2="{zero_x:.1f}" y2="{H-2}" stroke="var(--border)" stroke-width="1.2"/>'
                 if vmin < 0 else '')
    return (_head(p.get('title', ''), p.get('unit', ''))
            + f'<svg viewBox="0 0 {W} {H}" width="100%" style="display:block" role="img" aria-label="{_e(p.get("title",""))}">'
            f'{zero_line}{rows}</svg>')


# ── 패널 3: bar_grouped (막대 2종 나란히, 세로형 -- ROIC vs WACC류) ─────────
def render_bar_grouped(p, W=880, H=280, PAD_L=54, PAD_R=16, PAD_T=22, PAD_B=44):
    items = [it for it in (p.get('items') or []) if it.get('a') is not None]
    if not items:
        return ''
    n = len(items)
    plot_w, plot_h = W - PAD_L - PAD_R, H - PAD_T - PAD_B
    slot = plot_w / n
    bw = min(slot * 0.32, 54)
    vmax = max(max(it['a'], it.get('b') or 0) for it in items) * 1.22 or 1

    def h_(v):
        return plot_h * (v / vmax) if v else 0

    grid_lines, grid_labels = '', ''
    for gv in _yticks(0, vmax, 4):
        gy = PAD_T + plot_h - h_(gv)
        grid_lines += (f'<line x1="{PAD_L}" y1="{gy:.1f}" x2="{W-PAD_R}" y2="{gy:.1f}" '
                        f'stroke="var(--border)" stroke-width=".6" stroke-dasharray="2,3"/>')
        grid_labels += (f'<text x="{PAD_L-8:.1f}" y="{gy+3.5:.1f}" font-size="10.5" text-anchor="end" '
                         f'fill="var(--text-muted)">{_e(_fmt(gv,0))}</text>')

    bars = ''
    for i, it in enumerate(items):
        cx = PAD_L + slot * i + slot / 2
        a, b = it['a'], it.get('b')
        ah = h_(a)
        bars += (f'<rect x="{cx-bw-2:.1f}" y="{PAD_T+plot_h-ah:.1f}" width="{bw:.1f}" height="{ah:.1f}" rx="3" fill="var(--good)"/>'
                 f'<text x="{cx-bw/2-2:.1f}" y="{PAD_T+plot_h-ah-8:.1f}" font-size="12" font-weight="750" text-anchor="middle" fill="var(--text-primary)">{_e(_fmt(a,1))}</text>')
        if b is not None:
            bh = h_(b)
            bars += (f'<rect x="{cx+2:.1f}" y="{PAD_T+plot_h-bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="var(--surface-2)" stroke="var(--border)" stroke-width=".6"/>'
                     f'<text x="{cx+bw/2+2:.1f}" y="{PAD_T+plot_h-bh-8:.1f}" font-size="12" font-weight="750" text-anchor="middle" fill="var(--text-secondary)">{_e(_fmt(b,1))}</text>')
        lbl = it['label']
        bars += f'<text x="{cx:.1f}" y="{H-12:.1f}" font-size="11.5" text-anchor="middle" fill="var(--text-muted)">{_e(lbl)}</text>'
    a_lbl, b_lbl = p.get('a_label', 'A'), p.get('b_label', 'B')
    legend = (f'<span style="display:inline-flex;align-items:center;gap:5px;margin-right:16px">'
              f'<span style="width:10px;height:10px;border-radius:2px;background:var(--good);display:inline-block"></span>'
              f'<span style="font-size:12px">{_e(a_lbl)}</span></span>'
              f'<span style="display:inline-flex;align-items:center;gap:5px">'
              f'<span style="width:10px;height:10px;border-radius:2px;background:var(--surface-2);border:1px solid var(--border);display:inline-block"></span>'
              f'<span style="font-size:12px">{_e(b_lbl)}</span></span>')
    return (_head(p.get('title', ''), p.get('unit', ''))
            + f'<svg viewBox="0 0 {W} {H}" width="100%" style="display:block" role="img" aria-label="{_e(p.get("title",""))}">'
            f'{grid_lines}{grid_labels}{bars}</svg>'
            f'<div style="font-size:12px;margin-top:8px">{legend}</div>')


RENDERERS = {'trend': render_trend, 'bar_compare': render_bar_compare, 'bar_grouped': render_bar_grouped}


def render_ticker_panels(chart_doc):
    """chart_doc = {'ticker':.., 'name':.., 'unit_note':.., 'as_of':.., 'panels':[...]} 한 종목분 -> HTML 블록.

    2026-09-08 밤 개편: 패널을 3장 가로 배치(flex-wrap) 하지 않고 세로 1열로 쌓는다. 카드 전체
    너비를 패널 하나가 다 쓰므로 viewBox(880) 대비 축소율이 거의 1에 가까워져 글자가 실제로
    읽힌다 -- 이게 이번 개편의 핵심이고, 아래 스타일 값(패딩·구분선)은 그 결과를 감싸는 포장일 뿐.
    """
    panels_html = ''
    for p in (chart_doc.get('panels') or []):
        fn = RENDERERS.get(p.get('type'))
        if not fn:
            continue
        rendered = fn(p)
        if rendered:
            panels_html += (f'<div style="padding:18px 20px 20px;background:var(--surface-1);'
                             f'border:1px solid var(--border);border-radius:12px">{rendered}</div>')
    if not panels_html:
        return ''
    t, nm = chart_doc.get('ticker', ''), chart_doc.get('name', '')
    note = chart_doc.get('unit_note', '')
    as_of = chart_doc.get('as_of', '')
    return (
        f'<details class="dchart" style="margin-bottom:12px;border:1px solid var(--border);border-radius:12px;background:var(--surface-0,transparent)">'
        f'<summary style="cursor:pointer;padding:13px 16px;font-size:14.5px;font-weight:750;list-style:none;display:flex;'
        f'align-items:center;gap:9px"><span style="font-family:monospace;color:var(--s1);font-size:15px">{_e(t)}</span>'
        f'{f"<span style=font-weight:550;color:var(--text-secondary)>{_e(nm)}</span>" if nm else ""}'
        f'<span style="margin-left:auto;font-size:11.5px;color:var(--text-muted);font-weight:500">{_e(as_of)}{f" · {_e(note)}" if note else ""}</span></summary>'
        f'<div style="display:flex;flex-direction:column;gap:16px;padding:0 16px 16px">{panels_html}</div>'
        f'</details>'
    )
