# -*- coding: utf-8 -*-
"""대시보드 가독성 층 — 긴 경고문을 접고, 숫자를 화면 맨 위로 올린다.

★ 왜 이 층이 따로 있는가
  경고문(.warn)과 대기 안내(.pend)는 탭마다 흩어져 있고, 그것을 만드는 조립 스크립트도
  네 개(build_ops_dash · build_ticker_detail_dash · build_ops_index_tab ·
  build_priceonly_panel_tab)다. 각 스크립트를 따로 고치면 새 탭이 생길 때마다 또 빠뜨린다.
  그래서 **조립이 다 끝난 뒤 완성된 화면을 한 번 훑어서** 처리한다 — 목록을 박지 않고
  '.warn/.pend 클래스를 가진 것 전부'라는 사실로 찾는다.

★ 무엇을 하고 무엇을 안 하는가
  ① 접는다  — <div class="warn"> → <details class="warn">. 첫 <b>…</b> 줄이 요약이 되고
              나머지는 펼쳐야 보인다. **글자는 한 자도 지우지 않는다** — 접을 뿐이다.
  ② 올린다  — 개요 탭의 핵심 숫자 타일 4개를 경고문보다 위로 옮긴다.
              첫 화면에서 숫자가 보여야 대시보드다.
  ③ 안 한다 — 숫자·표·계산 로직은 건드리지 않는다. 이 층은 순수하게 표시 순서와
              접힘 상태만 바꾼다. 값이 바뀌면 그건 버그다(아래 chk가 그것을 검사한다).

2026-09-06 신설.
"""
import re
import sys

SRC = '/home/claude/portfolio-dashboard.html'
MARK = '/* ── 가독성 층(s9j) 2026-09-06 ── */'

CSS = MARK + """
  details.warn, details.pend { position:relative; }
  details.warn > summary, details.pend > summary {
    list-style:none; cursor:pointer; display:flex; align-items:center; gap:9px;
    font-weight:700; line-height:1.45; }
  details.warn > summary::-webkit-details-marker,
  details.pend > summary::-webkit-details-marker { display:none; }
  details.warn > summary { color:var(--critical); font-size:13px; }
  details.pend  > summary { color:var(--text-secondary); font-size:12px; }
  details.warn > summary .sfx, details.pend > summary .sfx {
    margin-left:auto; flex:none; font-size:11px; font-weight:600; color:var(--text-muted);
    border:1px solid var(--border); border-radius:999px; padding:2px 9px; white-space:nowrap; }
  details[open] > summary .sfx::after { content:'접기'; }
  details:not([open]) > summary .sfx::after { content:'자세히'; }
  details.warn > summary:hover .sfx, details.pend > summary:hover .sfx { color:var(--text-secondary); }
  details.warn > .dbody, details.pend > .dbody { margin-top:11px; padding-top:11px;
    border-top:1px solid var(--border); }
  details.warn:not([open]), details.pend:not([open]) { padding-top:11px; padding-bottom:11px; }
  details.warn > summary:focus-visible, details.pend > summary:focus-visible {
    outline:2px solid var(--s1); outline-offset:3px; border-radius:4px; }
  /* 접힌 안내가 연달아 있을 때 서로 붙어 보이지 않게 */
  details.warn + details.warn, details.pend + details.pend { margin-top:8px; }
"""

_OPEN = re.compile(r'<div class="(warn|pend)"([^>]*)>')
_B = re.compile(r'<b\b[^>]*>(.*?)</b>', re.S)
_TAG = re.compile(r'<[^>]+>')
_NOTEXT = re.compile(r'<(style|script)\b[^>]*>.*?</\1>', re.S)


def visible_text(h):
    """사람이 화면에서 읽는 글자만 남긴다 — CSS·JS 본문은 글자 수에서 뺀다."""
    return re.sub(r'\s+', '', _TAG.sub('', _NOTEXT.sub('', h)))


LEAD = ('\n<div class="cap" style="margin:14px 2px 8px">'
        '이 네 숫자가 이 대시보드의 요약입니다. 아래 접힌 안내는 '
        '<b>이 숫자를 어떻게 읽어야 하는지</b>를 적어 둔 것이니, 처음 보시거나 '
        '해석이 헷갈릴 때 펼쳐 보십시오.</div>\n')


def _match_div(html, start):
    """start는 여는 <div ...> 의 시작 위치. 짝이 맞는 </div> 바로 뒤 위치를 돌려준다."""
    i, depth = start, 0
    while i < len(html):
        if html.startswith('<div', i):
            depth += 1
            i += 4
        elif html.startswith('</div>', i):
            depth -= 1
            i += 6
            if depth == 0:
                return i
        else:
            i += 1
    raise SystemExit(f'  ✗ 짝이 안 맞는 <div>가 있다 (offset {start})')


def collapse(html):
    """모든 .warn / .pend 블록을 <details>로 바꾼다. 본문 글자는 보존한다."""
    out, pos, n = [], 0, 0
    while True:
        m = _OPEN.search(html, pos)
        if not m:
            break
        end = _match_div(html, m.start())
        inner = html[m.end():end - len('</div>')]
        kind, attrs = m.group(1), m.group(2)

        b = _B.search(inner)
        if b:
            summary = _TAG.sub('', b.group(1)).strip()
            body = inner[:b.start()] + inner[b.end():]
            body = re.sub(r'^\s*(<br\s*/?>\s*){1,2}', '', body.lstrip())
        else:
            # 굵은 머리글이 없는 블록 — 지어내지 않고 본문 앞머리를 그대로 요약으로 쓴다
            summary = _TAG.sub('', inner).strip()[:60] + '…'
            body = inner
        summary = re.sub(r'\s+', ' ', summary)

        out.append(html[pos:m.start()])
        out.append(
            f'<details class="{kind}"{attrs}>'
            f'<summary>{summary}<span class="sfx"></span></summary>'
            f'<div class="dbody">{body}</div></details>')
        pos = end
        n += 1
    out.append(html[pos:])
    return ''.join(out), n


def collapse_lineage(html):
    """「데이터 계보」 카드도 접는다 — 설명이지 숫자가 아니다.

    다만 이 카드가 유일하게 나르는 **신선도 신호**(사람이 매긴 값이 며칠 묵었나)는
    접혀 있어도 보여야 한다. 그래서 그 값만 요약 줄로 끌어올린다 — 새 값을
    만드는 게 아니라 카드 안에 이미 있는 문자열을 그대로 옮긴다.
    """
    key = '데이터 계보 —'
    if key not in html:
        return html, None
    i = html.rindex('<div class="card"', 0, html.index(key))
    end = _match_div(html, i)
    inner = html[html.index('>', i) + 1:end - len('</div>')]
    b = _B.search(inner)
    head = _TAG.sub('', b.group(1)).strip()
    body = re.sub(r'^\s*(<br\s*/?>\s*){1,2}', '', (inner[:b.start()] + inner[b.end():]).lstrip())
    m = re.search(r'judgment_scores\.csv.*?>(\d+일 전)<', inner, re.S)
    tail = (f' <span style="color:var(--warning);font-weight:600">'
            f'· 사람이 매긴 값 {m.group(1)}</span>') if m else ''
    new = (f'<details class="pend" style="margin:14px 0 4px">'
           f'<summary style="font-size:13px;color:var(--text-primary)">{head}{tail}'
           f'<span class="sfx"></span></summary>'
           f'<div class="dbody">{body}</div></details>')
    return html[:i] + new + html[end:], tail


def lift_tiles(html):
    """개요 탭의 핵심 숫자 타일을 경고문보다 위로 올린다."""
    anchor = '<section class="pane" id="pane-ov">'
    if anchor not in html:
        raise SystemExit('  ✗ 개요 탭을 못 찾았다')
    s = html.index(anchor) + len(anchor)
    t = html.index('<div class="tiles">', s)
    e = _match_div(html, t)
    tiles = html[t:e]
    if '종목 수' not in tiles:
        raise SystemExit('  ✗ 첫 번째 tiles가 핵심 숫자 타일이 아니다 — 옮기지 않는다')
    rest = html[s:t] + html[e:]
    return html[:s] + LEAD + tiles + rest


def main():
    html = open(SRC, encoding='utf-8').read()
    if MARK in html:
        print('  이미 적용돼 있다 — 건너뛴다(멱등).')
        return

    before_text = visible_text(html)
    n_warn = html.count('<div class="warn"')
    n_pend = html.count('<div class="pend"')

    html = html.replace('</style>', CSS + '</style>', 1)
    html, n = collapse(html)
    html, lineage_tail = collapse_lineage(html)
    html = lift_tiles(html)

    ok = ng = 0

    def chk(label, got, want):
        nonlocal ok, ng
        good = got == want
        print(f"  {'✓' if good else '✗'} {label}: {got}" + ('' if good else f' (기대 {want})'))
        if good:
            ok += 1
        else:
            ng += 1

    # 접기는 '숨기는 것'이지 '지우는 것'이 아니다 — 안내문 한 줄을 더한 것 말고는
    # 화면 글자 수가 그대로여야 한다. 요약으로 올린 <b> 머리글은 <summary>로
    # 자리만 옮겼으므로 총량이 보존된다.
    chk('접은 뒤에도 화면 글자가 한 자도 안 없어졌다 (더한 안내 두 줄 제외)',
        len(visible_text(html)),
        len(before_text) + len(visible_text(LEAD)) + len(visible_text(lineage_tail or '')))
    chk('계보 카드가 접혔고 신선도 신호는 요약 줄에 남았다',
        bool(lineage_tail) and '데이터 계보' in html
        and html.count('<div class="card" style="margin:14px 0 4px') == 0, True)
    chk('.warn / .pend 가 남김없이 접혔다', (html.count('<div class="warn"'),
                                             html.count('<div class="pend"')), (0, 0))
    chk('접은 개수가 원래 개수와 같다', n, n_warn + n_pend)
    chk('모든 details 에 요약 줄이 있다',
        html.count('<details class='), html.count('<summary'))
    chk('개요 탭에서 숫자 타일이 첫 경고문보다 앞에 온다',
        html.index('<div class="tiles">') < html.index('<details class="warn"'), True)
    # ★ 2026-09-07 저녁 — 「7개」로 박혀 있었다. 8번째 탭(집중모니터링)을 붙이자 깨졌는데, 사실이 나빠진 게
    #   아니라 좋아진 것이다(박아 둔 숫자는 사실이 좋아질 때 깨진다). 탭 수가 아니라 **탭 버튼과 본문이
    #   1:1인가**를 본다 — 버튼만 있고 본문이 없거나 그 반대면 그게 진짜 결함이다.
    import re as _re
    _btns = len(_re.findall(r'<button role="tab" data-pane="', html))
    chk('탭 버튼 수 = 탭 본문 수 (버튼만 있거나 본문만 있는 탭이 없다)', html.count('<section class="pane"'), _btns)
    chk('탭이 하나 이상 있다', _btns > 0, True)

    print(f"\n  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9j층 실패 — 화면을 쓰지 않는다')
    open(SRC, 'w', encoding='utf-8').write(html)
    print(f"  ✅ 9j층 통과 — 안내 {n}개를 접고, 핵심 숫자를 개요 탭 맨 위로 올렸다")


if __name__ == '__main__':
    main()


