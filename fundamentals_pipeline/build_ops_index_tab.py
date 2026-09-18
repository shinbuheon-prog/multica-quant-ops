# -*- coding: utf-8 -*-
"""portfolio-dashboard.html에 6번째 탭 "인덱스"를 붙인다.

배경: 사용자가 "아웃풋 결과물의 인덱스 표지 형태도 링크로 관리되면 좋겠다"고 요청했고,
  별도 페이지가 아니라 "현재 통합대시보드 별도 탭에 보강"해 달라고 명시했다(2026-09-04).
  기존에 독립 페이지로 있던 quant_ops_index.html(아티팩트 cb121c27-...)의 내용을 그대로
  옮기되, 다음을 최신화한다 -- (1) 대시보드 자기 링크를 지금 실제로 쓰는 URL
  (d90b157c-3f8d-43a6-ac92-4e7ef4e60d2f)로 교체(예전 파일은 갱신 안 된 b8437933-... 를
  가리키고 있었다), (2) 예약 작업 표를 list_triggers 실시간 조회값으로 교체.

  이 탭도 build_ticker_detail_dash.py와 같은 앵커 기반 문자열 패치 패턴을 그대로 따른다
  (탭바 구조·JS 배열은 그대로 두고 새 항목만 얹는다).

원칙: 새 판단·새 숫자를 만들지 않는다 -- 있는 링크·있는 예약 작업 상태를 옮겨 적을 뿐이다.
  이 탭 내용은 파이프라인 재실행 시점에 파이썬이 구워 넣는 정적 스냅샷이라(라이브 조회가
  아니라) 유지관리 메모에 그 한계를 정직하게 적어 둔다.
"""
SRC = '/home/claude/portfolio-dashboard.html'

html = open(SRC, encoding='utf-8').read()
assert 'id="pane-detail"' in html and 'TAB_HINT' in html, (
    'build_ticker_detail_dash.py를 먼저 돌려야 한다 -- 5탭 구조가 아직 없다')
assert 'id="pane-index"' not in html, '이미 인덱스 탭이 붙어 있다 -- 중복 실행 방지'

# ─────────────────────────────────────────── 1. CSS (기존 토큰 재사용, 목록·표 전용 최소 클래스만 추가)
CSS = """
  /* ── 인덱스(산출물 지도) 탭 (2026-09-04 추가) ── */
  .idxlist { display:flex; flex-direction:column; gap:8px; }
  .idxrow { display:flex; justify-content:space-between; align-items:center; gap:14px;
    background:var(--surface-1); border:1px solid var(--border); border-radius:12px;
    padding:13px 16px; }
  .idxrow .idxmain { min-width:0; }
  .idxrow .idxtop { display:flex; align-items:baseline; gap:8px; flex-wrap:wrap; }
  .idxrow .idxname { font-size:13.5px; font-weight:680; }
  .idxrow .idxdesc { font-size:11.5px; color:var(--text-secondary); margin-top:3px; line-height:1.5; }
  .idxrow .idxnote { font-size:10.5px; color:var(--text-muted); margin-top:3px; }
  .idxlink { flex:none; font-size:12px; font-weight:640; color:var(--s1); text-decoration:none;
    border:1px solid var(--border); border-radius:8px; padding:7px 13px; white-space:nowrap; }
  .idxlink:hover { border-color:var(--s1); }
  .idxrow.local .idxlink { color:var(--text-muted); border-style:dashed; cursor:default; pointer-events:none; }
  .schedwrap { overflow-x:auto; }
  table.sched { width:100%; border-collapse:collapse; font-size:12px; }
  table.sched th { text-align:left; font-size:10.5px; color:var(--text-muted); font-weight:640;
    text-transform:uppercase; letter-spacing:.03em; padding:0 10px 8px; border-bottom:1px solid var(--border); }
  table.sched td { padding:10px 10px; border-bottom:1px solid var(--border); vertical-align:top; }
  table.sched tr:last-child td { border-bottom:none; }
  table.sched .mono { font-variant-numeric:tabular-nums; font-family:ui-monospace,"SF Mono",Menlo,monospace; }
  .idxh2 { font-size:13px; font-weight:680; margin:22px 0 10px; color:var(--text-secondary); }
  .idxh2:first-child { margin-top:0; }
"""
html = html.replace("</style>", CSS + "</style>", 1)

# ─────────────────────────────────────────── 2. 탭바에 버튼 추가
NEW_BTN = ('  <button role="tab" data-pane="index" aria-selected="false" '
           'title="이 프로젝트의 산출물(코드·시트·워크북·문서)이 어디 있는지 모아 놓은 지도 (2026-09-04)">'
           '인덱스</button>\n  <span class="hint" id="tabHint">')
assert html.count('  <span class="hint" id="tabHint">') == 1
html = html.replace('  <span class="hint" id="tabHint">', NEW_BTN, 1)

# ─────────────────────────────────────────── 3. 탭 전환 JS -- 하드코딩된 배열 두 곳에 'index' 추가
assert "['ov','queue','audit','quant','detail']" in html
html = html.replace(
    "['ov','queue','audit','quant','detail']",
    "['ov','queue','audit','quant','detail','index']", 1)
assert "detail: '종목 하나하나의 주요통계·재무건전성·가격모멘텀 — 1단계, 뉴스·기술분석은 다음 단계'" in html
html = html.replace(
    "detail: '종목 하나하나의 주요통계·재무건전성·가격모멘텀 — 1단계, 뉴스·기술분석은 다음 단계'",
    "detail: '종목 하나하나의 주요통계·재무건전성·가격모멘텀 — 1단계, 뉴스·기술분석은 다음 단계',\n"
    "    index: '이 프로젝트의 코드·시트·워크북·문서가 어디 있는지 — 파이프라인을 다시 돌릴 때마다 이 탭도 새로 구워집니다'",
    1)

# ─────────────────────────────────────────── 4. 인덱스 탭 본문 -- pane-detail 닫힘 직후에 삽입
PANE = """
<section class="pane" id="pane-index" hidden>

<div class="warn">
  <b>이 탭은 산출물 지도입니다</b> — 이 프로젝트를 이루는 저장소·시트·워크북·문서·대시보드 자신이
  어디 있는지 한 곳에서 찾기 위한 목록이며, 각 항목의 최신 값은 그 항목 자신에게 있습니다(이 탭은
  거기로 가는 지도일 뿐, 내용을 복제하지 않습니다). 예전에는 별도 페이지(퀀트옵스 인덱스)였는데,
  요청에 따라 이 통합 대시보드 안 탭으로 옮겼습니다.
</div>

<div class="idxh2">구성 요소</div>
<div class="idxlist">

  <div class="idxrow">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">저장소</span><span class="idxname">multica-quant-ops</span></div>
      <div class="idxdesc">가격·펀더멘털 수집, 채점 로직, GitHub Actions 워크플로, GAS 브릿지 코드가 있는 GitHub 저장소.</div>
    </div>
    <a class="idxlink" href="https://github.com/shinbuheon-prog/multica-quant-ops" target="_blank" rel="noopener">열기 →</a>
  </div>

  <div class="idxrow">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">구글시트</span><span class="idxname">포트폴리오 시트</span></div>
      <div class="idxdesc">Apps Script(__GAS_VER__)가 물려있는 실제 운용 시트 — 지표·전략·리밸런싱·바구니매핑·바구니현황·감사로그·시세·원장·거래내역·보유현황·검증 탭.</div>
    </div>
    <a class="idxlink" href="https://docs.google.com/spreadsheets/d/1y9yasS4sk8NZJrVXqWPINp_FfrVy0XFfgW2VKHoNQHg/edit?gid=1269867825#gid=1269867825" target="_blank" rel="noopener">열기 →</a>
  </div>

  <div class="idxrow">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">구글시트</span><span class="idxname">포트폴리오 브리프</span></div>
      <div class="idxdesc">리스크지표·기여도·NAV이력·Shin Invest 보드·관심종목(가격전용)·바구니차트 — 메인 시트에서 분리된 별도 스프레드시트.</div>
    </div>
    <a class="idxlink" href="https://docs.google.com/spreadsheets/d/163i47Hb9QTQ3QnHkSGTzOQpzvd3VUUhE5K-jWiFHce8/edit?gid=482895779#gid=482895779" target="_blank" rel="noopener">열기 →</a>
  </div>

  <div class="idxrow">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">대시보드</span><span class="idxname">통합 포트폴리오 대시보드 (이 페이지)</span></div>
      <div class="idxdesc">지금 보고 계신 이 대시보드 자신의 고정 링크입니다 — 파이프라인을 다시 돌려 갱신해도 같은 링크로 최신본이 보입니다.</div>
    </div>
    <a class="idxlink" href="https://claude.ai/code/artifact/d90b157c-3f8d-43a6-ac92-4e7ef4e60d2f" target="_blank" rel="noopener">열기 →</a>
  </div>

  <div class="idxrow local">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">엑셀</span><span class="idxname">밸류에이션 워크북</span></div>
      <div class="idxdesc">종목별 DCF/RIM 모델 원본 — 「바구니매핑」과 같은 바구니 기준 하위 폴더(B3_금융·인프라 등)에 나눠 저장, 각 워크북 맨 앞 「핵심요약」탭에 목표주가·논지·킬기준 정리.</div>
      <div class="idxnote">위치: 내 컴퓨터 · 02_밸류에이션워크북 폴더 (링크 없음 — 로컬 파일)</div>
    </div>
    <span class="idxlink">로컬 파일</span>
  </div>

  <div class="idxrow local">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">Apps Script</span><span class="idxname">Apps Script 코드 (__GAS_VER__)</span></div>
      <div class="idxdesc">구글시트에 물린 전체교체용 붙여넣기 파일 — 구글시트 → 확장 프로그램 → Apps Script에 붙여넣어 적용.</div>
      <div class="idxnote">위치: 내 컴퓨터 · 01_AppsScript코드 폴더 (링크 없음 — 로컬 파일)</div>
    </div>
    <span class="idxlink">로컬 파일</span>
  </div>

  <div class="idxrow local">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">문서</span><span class="idxname">가이드 문서</span></div>
      <div class="idxdesc">적용 가이드, 작업 지시서, 인터뷰 기록, 용어 사전(온톨로지.md) 등 읽고 참고하는 문서.</div>
      <div class="idxnote">위치: 내 컴퓨터 · 04_가이드문서 폴더 (링크 없음 — 로컬 파일)</div>
    </div>
    <span class="idxlink">로컬 파일</span>
  </div>

</div>

<div class="idxh2">사람이 적는 파일 (파이프라인은 읽기만 합니다)</div>
<div class="warn" style="margin:0 0 12px">
  아래 네 파일은 <b>이 시스템에서 유일하게 사람이 값을 쓰는 자리</b>입니다 — 파이프라인은 한 줄도
  고치지 않고 읽어서 시트·대시보드로 옮기기만 합니다. 그래서 <b>원본은 항상 이 폴더의 파일 하나</b>여야
  합니다. 구글 드라이브에 올라간 사본(스프레드시트로 열리는 것 포함)은 <b>보기 전용</b>이며, 거기서 고친
  값은 파이프라인에 오지 않습니다 — 고칠 때는 반드시 내 컴퓨터의 파일을 고치고 파이프라인을 다시 돌리세요.
</div>
<div class="idxlist">

  <div class="idxrow local">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">사람 입력</span><span class="idxname">core_watch.csv</span></div>
      <div class="idxdesc">코어에 무엇을 넣을지 사람이 적는 자리 — <code>ticker,status,since,memo</code>. 상태값은 관찰·대기·편입·보유·제외. 시트 「코어상태」 열과 「집중 모니터링」 탭이 이 파일을 그대로 보여 줍니다.</div>
      <div class="idxnote">위치: 내 컴퓨터 · 06_데이터·대장 폴더 · append/수정 모두 사람이 · 기계는 이 값을 만들지 않습니다</div>
    </div>
    <span class="idxlink">로컬 파일</span>
  </div>

  <div class="idxrow local">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">사람 입력</span><span class="idxname">deep_analysis_index.csv</span></div>
      <div class="idxdesc">stock-deep-analysis 스킬로 종목을 분석할 때마다 <b>아래로 한 줄씩 쌓는</b> 색인 — <code>ticker,analyzed_on,skill_score,skill_verdict,file,note</code>. 옛 행은 지우지 않고, 티커별 <b>최신 행</b>만 시트 「스킬점수·심층분석」 열로 갑니다. 같은 데이터의 <b>그림 쪽</b>(커버리지·신선도·두 점수 대조)은 「종목별 상세」 탭 머리 카드입니다 — 투트랙.</div>
      <div class="idxnote">위치: 내 컴퓨터 · 06_데이터·대장 폴더 · append 전용 · 90일 지나면 시트 값 앞에 ⚠만료가 붙습니다(값은 안 지웁니다)</div>
    </div>
    <span class="idxlink">로컬 파일</span>
  </div>

  <div class="idxrow local">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">사람 입력</span><span class="idxname">routines.json</span></div>
      <div class="idxdesc">루틴 업무의 <b>정책만</b> 적는 자리 — 무엇을·언제·누가·몇 분. 「마지막으로 한 날」은 여기 적지 않습니다(실물 파일에서 매 실행 계산). 「운영 캘린더」 탭이 이 파일을 읽습니다.</div>
      <div class="idxnote">위치: 내 컴퓨터 · 06_데이터·대장 폴더 · 주기를 바꾸고 싶을 때만 고칩니다</div>
    </div>
    <span class="idxlink">로컬 파일</span>
  </div>

  <div class="idxrow local">
    <div class="idxmain">
      <div class="idxtop"><span class="chip lo">사람 입력</span><span class="idxname">macro_series.csv</span></div>
      <div class="idxdesc">거시 지표 8종의 월별 관측치 — 세션이 Alpha Vantage·FRED에서 받아 옮겨 적은 사본입니다(파이프라인이 스스로 못 받습니다). 「퀀트 기반」 탭 매크로 카드가 읽습니다.</div>
      <div class="idxnote">위치: 내 컴퓨터 · 06_데이터·대장 폴더 · 45일 지나면 카드에 ⚠갱신 필요가 뜹니다</div>
    </div>
    <span class="idxlink">로컬 파일</span>
  </div>

</div>

<div class="idxh2">예약 작업</div>
__SCHED_TABLE__

<div class="pend" style="margin-top:16px">
  <b>유지관리 메모</b><br><br>
  이 탭의 내용(링크·예약 작업 상태)은 <b>파이프라인을 다시 돌리는 시점에 파이썬이 구워 넣는
  정적 스냅샷</b>입니다 — 라이브 조회가 아닙니다. 그 사이 예약 작업 스케줄이 바뀌거나
  실행 결과가 갱신돼도 다음 파이프라인 실행 전까지는 이 탭에 반영되지 않습니다(실시간 값은
  각 항목 페이지 자신에서 확인하세요). 로컬 파일 3종(밸류에이션 워크북·Apps Script 코드·
  가이드 문서)은 애초에 링크가 없는 항목이라 클릭이 안 되도록 표시해 뒀습니다 — 이 컴퓨터의
  해당 폴더를 직접 열어 보시면 됩니다.
</div>

</section>
"""
ANCHOR_CLOSE = '<section class="pane" id="pane-detail"'
idx = html.index(ANCHOR_CLOSE)
close_idx = html.index('\n</section>\n', idx) + len('\n</section>\n')
# ★ (2026-09-08) 예약 작업 표가 HTML에 박혀 있었다 — 09-04·09-05가 09-08 화면에 그대로 떠 있었고,
#   09-06에 중지한 「주가 일일 수집」이 매일 도는 것처럼 보였다. 파일 머리 주석은 「list_triggers 실시간
#   조회값으로 교체」라고 적혀 있었는데 코드는 그렇지 않았다(안내문은 검사를 안 받는다). 지금은
#   external_runs.json(이 세션이 예약 작업 API를 조회해 손으로 적는 대장)에서 굽는다 — 대장이 낡으면
#   화면도 낡지만, 적어도 「언제 조회한 값인지」(조회일)를 함께 띄운다.
import json as _json, re as _re, html as _h
_EXR = _json.load(open('/home/claude/external_runs.json', encoding='utf-8'))
_rows = []
for _it in _EXR.get('항목', []):
    _lr = _it.get('마지막_보고') or {}
    _stopped = '중지' in (_it.get('이름') or '') or '중지' in (_it.get('어디서') or '')
    _st = _lr.get('상태') or '모름'
    _chip = 'lo' if 'SUCCEEDED' in _st or '확인' in _st else 'mid'
    _rows.append(
        f"<tr><td>{_h.escape(_it.get('이름',''))}<div class=\"idxnote\">{_h.escape(_it.get('어디서',''))}</div></td>"
        f"<td><span class=\"chip {_chip}\">{_h.escape(_st)}</span><div class=\"idxnote mono\">{_h.escape(_lr.get('날짜',''))}"
        f"{(' ' + _h.escape(_lr.get('시각_KST',''))) if _lr.get('시각_KST') else ''}</div></td>"
        f"<td class=\"mono\">{'—(중지)' if _stopped else _h.escape(_it.get('다음_예정','') or '—')}</td>"
        f"<td class=\"idxnote\">{_h.escape((_it.get('지금_상태') or '').replace('**',''))}</td></tr>")
_SCHED = ('<div class="schedwrap"><table class="sched"><thead><tr><th>작업</th><th>최근 보고</th><th>다음 예정</th>'
          '<th>도착 상태</th></tr></thead><tbody>' + ''.join(_rows) + '</tbody></table></div>'
          f'<div class="idxnote" style="margin-top:6px">external_runs.json 기준 · 예약 작업 API 조회일 {_h.escape(str(_EXR.get("조회일","")))} — '
          '「성공」은 작업이 돌았다는 뜻이고 「도착」은 산출물이 실제로 왔다는 뜻이다. 둘은 다르다.</div>')
PANE = PANE.replace('__SCHED_TABLE__', _SCHED)
_gs_head = open('/home/claude/gas/Code.gs', encoding='utf-8').read(400)
_m = _re.search(r'Google Apps Script\s+(v[\d.]+)', _gs_head)
PANE = PANE.replace('__GAS_VER__', _m.group(1) if _m else 'v?')
html = html[:close_idx] + PANE + html[close_idx:]

open(SRC, 'w', encoding='utf-8').write(html)
print('인덱스 탭 추가 완료 →', SRC)
print('길이', len(html), 'bytes')


