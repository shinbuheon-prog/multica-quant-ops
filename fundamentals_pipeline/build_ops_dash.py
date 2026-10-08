# -*- coding: utf-8 -*-
"""portfolio-dashboard.html → 3탭 구조로 재구성.

기존 개요 내용은 한 줄도 지우지 않는다. 감싸서 탭 하나로 만들고,
「우선순위 큐」와 「데이터 검수」 두 탭을 새로 붙인다.
필터는 파일을 나누는 대신 **섹터 ↔ 실측 군집을 같은 자리에서 전환**하게 한다.
두 구분이 어긋나는 지점이 화면에 그대로 보여야 하기 때문이다.
"""
import json, re, io, sys, csv, os

SRC = '/home/claude/portfolio-dashboard.html'
OPS = json.load(open('/home/claude/ops_data.json', encoding='utf-8'))

# ── 허용 경과일(SLA) — 정책은 sla.json 한 곳에 있다 (2026-09-07) ────────────────
#   화면이 「며칠째」만 보여 주고 「며칠까지가 정상인가」는 사람 머릿속에 있었다.
#   그 기준을 파일에서 읽어 타일 색과 안내문에 같이 쓴다. 여기서 숫자를 다시 정하지 않는다.
_SLA = {i['id']: i for i in
        json.load(open('/home/claude/sla.json', encoding='utf-8'))['항목']}
def _sla_days(_id, _default=None):
    return (_SLA.get(_id) or {}).get('허용일', _default)
# ★ 4판 — 파이프라인 4층(s4_view.py)이 만든 화면 위에 탭을 얹는다.
#   전에는 손타이핑 상수가 든 원본을 읽었다.
html = open(SRC, encoding='utf-8').read()
assert 'var ST=[' in html and '데이터 계보' in html, (
    's4_view.py를 먼저 돌려야 한다 — 계보 배너와 파이프라인 ST 배열이 없다')

# ─────────────────────────────────────────── 1. 추가 CSS
CSS = """
  /* ── 탭 · 필터 (2026-08-28 추가) ── */
  .tabbar { display:flex; gap:4px; border-bottom:1px solid var(--border); margin:0 0 6px; flex-wrap:wrap; }
  .tabbar button { font-family:inherit; font-size:13px; font-weight:640; padding:9px 16px 10px;
    border:none; border-bottom:2px solid transparent; background:none; cursor:pointer;
    color:var(--text-muted); margin-bottom:-1px; }
  .tabbar button:hover { color:var(--text-secondary); }
  .tabbar button[aria-selected="true"] { color:var(--s1); border-bottom-color:var(--s1); }
  .tabbar .hint { margin-left:auto; align-self:center; font-size:11px; color:var(--text-muted); padding-right:2px; }
  .pane[hidden] { display:none; }
  .filt { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin:14px 0 4px;
    padding:10px 12px; background:var(--surface-2); border:1px solid var(--border); border-radius:10px; }
  .filt .fl { font-size:11.5px; color:var(--text-muted); margin-right:2px; }
  .filt button { font-family:inherit; font-size:11.5px; padding:4px 11px; border-radius:999px;
    border:1px solid var(--border); background:var(--surface-1); color:var(--text-secondary); cursor:pointer; }
  .filt button[aria-pressed="true"] { background:var(--s1); border-color:var(--s1); color:#fff; }
  .filt .sep { width:1px; height:20px; background:var(--border); margin:0 4px; }
  .qbar { display:flex; height:15px; border-radius:4px; overflow:hidden; background:var(--surface-2); min-width:130px; }
  .qbar i { display:block; height:100%; }
  .qrow td { vertical-align:middle; }
  .qrank { font-weight:720; font-variant-numeric:tabular-nums; }
  .why { font-size:11.5px; color:var(--text-secondary); line-height:1.5; white-space:normal; }
  .chip { display:inline-block; font-size:10px; padding:1px 6px; border-radius:999px; font-weight:640;
    border:1px solid var(--border); color:var(--text-secondary); }
  .chip.hi { border-color:var(--critical); color:var(--critical); }
  .chip.mid { border-color:var(--warning); color:#8a6200; }
  .chip.lo { border-color:var(--border); color:var(--text-muted); }
  :root[data-theme="dark"] .chip.mid { color:var(--warning); }
  @media (prefers-color-scheme: dark) { :root:where(:not([data-theme="light"])) .chip.mid { color:var(--warning); } }
  .cov { display:flex; height:11px; border-radius:3px; overflow:hidden; background:var(--surface-2); min-width:96px; }
  .cov i { display:block; height:100%; }
  .pend { border:1px dashed var(--border); border-radius:10px; padding:13px 15px; margin-top:12px;
    font-size:12px; color:var(--text-secondary); line-height:1.6; background:var(--surface-2); }
  .mismatch { background:color-mix(in srgb, var(--s2) 11%, transparent); }

  /* ── Controls 패널 · 누적 막대+범례 (2026-09-01 추가 — QuickSight 대시보드 참고) ── */
  .controls-bar { display:flex; align-items:center; gap:14px; flex-wrap:wrap; }
  .cb-label { display:inline-flex; align-items:center; gap:5px; font-family:inherit; font-size:11.5px;
    font-weight:700; color:var(--text-secondary); background:none; border:none; cursor:pointer;
    padding:2px 2px 2px 0; margin:0; }
  .cb-label .chev { display:inline-block; font-size:9px; transition:transform .15s ease; }
  .cb-label[aria-expanded="false"] .chev { transform:rotate(-90deg); }
  .cb-body { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  .cb-body.cb-hidden { display:none; }
  /* .legend·.swatch는 기존 스타일(base html)에 이미 있음 — 여기선 막대만 추가 */
  .stackbars { display:flex; flex-direction:column; gap:9px; margin:2px 0 6px; }
  .stackrow { display:grid; grid-template-columns:128px 1fr 48px; align-items:center; gap:10px; }
  .stacklbl { font-size:12.5px; font-weight:640; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .stackbar { display:flex; height:20px; border-radius:5px; overflow:hidden; background:var(--surface-2); }
  .stackbar i { display:block; height:100%; }
  .stacktot { font-size:12.5px; font-weight:700; font-variant-numeric:tabular-nums; text-align:right; }

  /* ── 좌측 사이드바 (2026-09-04 추가 — "탭을 찾으려 위로 스크롤"하는 불편 해소, 웹앱 느낌) ──
     881px 이상에서만: 탭바를 상단 가로 줄에서 고정 좌측 세로열로 바꾼다. 마크업(.tabbar
     button[data-pane])은 그대로라 JS 전환 로직은 손댈 필요가 없다 — 자리만 바꾼다.
     880px 이하(모바일)는 위에서 정의한 기본 가로형 탭바를 그대로 쓴다(별도 되돌림 불필요). */
  @media (min-width: 881px) {
    .tabbar { position:fixed; top:0; left:0; bottom:0; width:184px; flex-direction:column;
      align-items:stretch; gap:1px; padding:22px 10px 16px; margin:0; overflow-y:auto;
      border-bottom:none; border-right:1px solid var(--border); background:var(--surface-1); z-index:15; }
    .tabbar button { border-bottom:none; border-left:2.5px solid transparent; border-radius:0 8px 8px 0;
      text-align:left; margin-bottom:0; padding:9px 10px 9px 12px; }
    .tabbar button[aria-selected="true"] { border-left-color:var(--s1); background:var(--surface-2); }
    .tabbar .hint { margin-left:0; display:block; align-self:auto; padding:12px 2px 0; font-size:10.5px;
      line-height:1.5; color:var(--text-muted); border-top:1px solid var(--border); margin-top:8px; }
    .toggle { top:14px; right:16px; }
    body { padding-left:184px; }
    .wrap { max-width:1120px; margin:0; padding-left:32px; }
  }
"""
html = html.replace("</style>", CSS + "</style>", 1)

# ─────────────────────────────────────────── 2. 탭바 · 필터바 삽입
NAV = """
<div class="tabbar" role="tablist">
  <button role="tab" data-pane="ov"    aria-selected="true"  title="매주 제일 먼저 — 배분·집중도 한눈에">개요 · 배분</button>
  <button role="tab" data-pane="queue" aria-selected="false" title="이번 주에 뭘 확인할지 — 매매 신호 아님, 확인 순서일 뿐">우선순위 큐</button>
  <button role="tab" data-pane="audit" aria-selected="false" title="신호를 의심할 때만 — 데이터가 믿을 만한지 점검">데이터 검수</button>
  <button role="tab" data-pane="quant" aria-selected="false" title="백테스트 준비 상태 점검용 — 아직 매매 판단에는 안 씀">퀀트 기반</button>
  <span class="hint" id="tabHint">매주 제일 먼저 보는 탭 — 배분·집중도를 한눈에 봅니다</span>
</div>

<div class="filt controls-bar" id="filt">
  <button type="button" class="cb-label" id="cbToggle" aria-expanded="true" aria-controls="cbBody">
    <span class="chev">▾</span>Controls
  </button>
  <div class="cb-body" id="cbBody">
    <span class="fl">묶는 기준</span>
    <button data-mode="sector" aria-pressed="true">내 판단 섹터</button>
    <button data-mode="cluster" aria-pressed="false">실측 군집</button>
    <button data-mode="grade" aria-pressed="false">건전성 등급</button>
    <button data-mode="score" aria-pressed="false">투자점수 구간</button>
    <button data-mode="horizon" aria-pressed="false">매매기간성향</button>
    <span class="sep"></span>
    <span class="fl" id="fLbl">분류</span>
    <span id="fBtns" style="display:flex;gap:6px;flex-wrap:wrap"></span>
    <span class="sep"></span>
    <button id="fClear">전체</button>
  </div>
</div>
<div class="cap" id="filtNote" style="margin:6px 2px 0"></div>
"""
anchor = '<div class="warn">'
assert html.count(anchor) == 1
html = html.replace(anchor, NAV + '\n<section class="pane" id="pane-ov">\n' + anchor, 1)

# ─────────────────────────────────────────── 3. 새 탭 두 개
QUEUE_HTML = """
</section>

<section class="pane" id="pane-queue" hidden>

<div class="warn">
  <b style="color:var(--critical)">⚠ 이 큐가 지금 무엇을 못 하는지 먼저 밝힙니다</b><br><br>
  <b>네 개 신호 중 두 개만 살아 있습니다.</b>
  <b>이벤트</b>와 <b>가격 이탈</b>은 보유한 데이터로 계산한 값입니다.
  <b style="color:var(--s2)">이번 판부터 이벤트는 추정이 아니라 사실입니다</b> —
  1층이 SEC 접수 기록에서 <b>공시일을 301행 중 295행(98.0%)에 붙였기 때문</b>에,
  「그 분기 보고서가 나왔는가」를 법정기한으로 추정하지 않고 접수 여부로 압니다.
  전판은 <code>src_detail</code> 문자열에 「10-Q」가 있는지로 판단했고, 그 탓에
  <b>BE·ON·PANW·VRT 네 종목을 「정기보고서 없음」으로 오탐</b>했습니다 —
  BE의 10-Q는 2026-07-28에 이미 접수돼 있었고 제가 안 받아왔을 뿐이었습니다.
  <b>건전성 등급 변화</b>와 <b>신규 공시 감지</b>는 주간 스냅샷 작업이 아직 한 번도 실행되지 않아
  <b>비교할 기준선이 없습니다.</b> 그래서 <b>점수에 넣지 않았습니다</b> —
  없는 신호를 0점으로 채우면 큐가 조용히 틀린 순서를 만듭니다.<br><br>
  <b>순위를 어디까지 믿을지</b> — 1위와 2위 차이는 __GAP__점이지만
  <b>2위부터 11위까지가 __BAND__점 안에 몰려 있습니다.</b>
  실적 이벤트가 없는 주에는 이 큐가 사실상 <b>가격 이격도 순</b>이 됩니다. 그렇게 읽으십시오.<br><br>
  <b>이것은 매매 신호가 아닙니다.</b> 「이번 주에 <u>확인할</u> 종목」의 순서일 뿐이고,
  확인한 결과 아무것도 하지 않는 것이 정상적인 결말입니다.
</div>

<h2>1. 이번 주 큐 — 상위 8종목 + 하드 이벤트</h2>
<div class="card scroll">
  <table id="tQueue">
    <thead><tr>
      <th>#</th><th style="text-align:left">티커</th><th style="text-align:left">분류</th>
      <th>점수</th><th style="text-align:left;min-width:140px">구성</th>
      <th style="text-align:left">이벤트</th><th style="text-align:left">가격</th><th style="text-align:left">데이터</th>
    </tr></thead>
    <tbody></tbody>
  </table>
  <div class="cap">
    <b>배점</b> — 이벤트 0~40(법정기한 경과 40 · 분기 종료 후 대기 25 · 분기말 D-30 이내 15) ·
    가격 0~35(50일선 이격 ≥15% 20점, ≥10% 14점, ≥5% 7점 + 3거래일 내 20일선 교차 10점, 그 이전 4점 +
    연율 변동성 상위 4분위 5점) · 데이터 0~25 상한(최신 분기 미적재 항목당 5점 최대 15 +
    태그 함정 높음 7·중간 4 + 정기보고서 인용 없음 5 + 최신 기간을 누계로만 보유 3 + 미해결 3).<br>
    <b>회사별 실제 공시 지연</b>도 이제 씁니다 — 25종목의 관측 지연 중앙값은 <b>21~45일</b>로 회사마다 다르고,
    법정기한 40일보다 <b>대부분 빠릅니다</b>(전체 중앙값 34일). 「기한」이 아니라 「이 회사의 평소」로 기다립니다.<br>
    <b style="color:var(--critical)">경계에 걸린 종목이 있습니다</b> — 연율 변동성 4분위 경계가 __VOLQ3__%인데
    <b>__VOLTIE__의 변동성이 정확히 그 값</b>입니다. 경계를 포함(≥)으로 두면 큐에 들어오고
    배타(&gt;)로 두면 빠집니다. 관례 하나로 결과가 바뀌는 자리라 숨기지 않고 적어 둡니다.
    현재는 <b>포함(≥)</b> 기준이며, 배타로 바꾸면 이번 주 큐는 __ALTCUT__이 됩니다.<br>
    <b style="color:var(--s2)">초판에서 한 번 틀렸습니다</b> — 20일선 교차에 25점을 줬는데
    돌려보니 <b>24종목 중 18종목이 교차</b>했습니다. 거의 모두에게 주는 점수는 순위를 만들지 못합니다.
    변별력이 있는 쪽은 이격도(−16.0% ~ +21.0%)였고, 교차를 보조로 내렸습니다.
    배점을 바꾼 것이지 결과에 맞춰 기준을 고른 것이 아니라는 점을 밝혀 둡니다.
  </div>
</div>

<h2>2. 전체 25종목 점수 분해</h2>
<div class="card scroll">
  <table id="tQueueAll">
    <thead><tr>
      <th>#</th><th style="text-align:left">티커</th><th style="text-align:left">섹터</th><th style="text-align:left">군집</th>
      <th>점수</th><th>이벤트</th><th>가격</th><th>데이터</th>
      <th>다음 분기말</th><th>제출기한</th><th>50일선 이격</th><th>20일 수익률</th><th>연율 변동성</th>
    </tr></thead>
    <tbody></tbody>
  </table>
  <div class="cap">
    <b>제출기한</b>은 미국 증권법상 정기보고서 기한(10-Q 분기말 후 40일 · 10-K 회계연도말 후 60일, 대형가속신고자 기준)을
    <b>결산 주기에서 산출한 다음 분기말</b>에 더한 날짜입니다. <b>회사가 발표한 실적 발표일이 아닙니다</b> —
    대부분의 회사는 기한보다 훨씬 먼저 냅니다. 이 열은 「늦어도 이때까진 나온다」는 상한선으로만 쓰십시오.<br>
    <b>다음 분기말</b>은 패널에 있는 기간말 간격의 중앙값을 최신 기간말에 더한 값이며,
    <b>월말 결산 종목은 월말로 스냅</b>합니다(스냅 전에는 6/30 + 91일 = 9/29로 하루 일렀습니다).
    <b>AAPL·ON·MRVL·JNJ 4종목은 52/53주 회계연도</b>라 분기말이 월말이 아니고 그래서 스냅하지 않습니다 —
    이 4종목만 최대 1주 어긋날 수 있습니다.<br>
    <b>MUFG에는 제출기한을 붙이지 않았습니다</b> — 외국민간발행인이라 10-Q를 제출하지 않습니다(20-F/6-K).
    여기에 40일 기한을 매기면 매주 거짓 경보가 납니다.<br>
    <b style="color:var(--s2)">SPCX에 대한 제 기록이 틀렸습니다</b> — 「비상장 관련 보유분」으로 적어 두었는데,
    CIK 0001181412는 <b>Space Exploration Technologies Corp이고 2026-06-12에 상장</b>했습니다.
    첫 10-Q(기간 2026-06-30, 접수 2026-08-04, <code>0001628280-26-052535</code>)가 실재하고 주가 시계열도 있습니다.
    이번에 편입했습니다.
  </div>
</div>

__SNAPTREND__

<div class="pend">
  <b>기준선 대기 중인 신호 2개 — 언제 켜지는지</b><br><br>
  <b>① 건전성 등급 변화</b> — <b>2026-09-07 정정.</b> 여기에는 「주간관측·최근변화 열로 읽기전용
  신호는 이미 뜬다」고 적혀 있었는데 <b>사실이 아니었습니다</b>. 두 열은 한 번도 채워진 적이 없습니다.
  주간 스냅샷 작업이 그 값을 CSV로 남겨 주기로 돼 있었는데, 그 작업은 <b>매 실행이 새 컨테이너</b>라
  이 워크스페이스에 파일을 남길 수 없습니다. 작업은 매주 <b>성공으로 끝나는데 산출물이 없는</b>
  상태였고, 화면은 그냥 공란이라 조용했습니다.<br>
  이제 <b>받아오지 않고 계산합니다</b>(9q층) — 건전성등급과 50일선 이격은 이미 갖고 있는
  데이터라 <b>「주간관측」은 지금 59종목 전부 채워져 있습니다</b>. 「최근변화」는 직전 실행의
  스냅샷과 비교하는 값이라 <b>이번이 첫 적재라 아직 비어 있습니다</b> — 「변화 없음」이 아니라
  「아직 비교 대상이 없음」이며, 다음 실행부터 채워집니다.
  점수화는 여전히 안 돼 있습니다.<br>
  <b>② 신규 공시 감지</b> — 주 1회 공시 감지 작업(매주 일요일 07:00 KST)이 남긴 감지 로그가 쌓여야
  「지난주 이후 새로 나온 공시」를 큐에 올릴 수 있습니다.
  <b>2026-09-07 정정 (같은 날 두 번째)</b> — 오전에 여기 「감지된 공시 자체는 지표 시트 「공시신호」
  열에 읽기전용으로 뜹니다」라고 적었는데 <b>그것도 사실이 아니었습니다</b>. 확인해 보니 「공시신호」
  열도 <b>59종목 전부 공란</b>이고 한 번도 채워진 적이 없습니다. 원인은 위 ①과 똑같습니다 —
  공시 감지 작업이 남기기로 한 filing_alerts.csv가 워크스페이스에 도달하지 못합니다.
  ①을 고치면서 같은 착각을 한 번 더 한 것이라, 숨기지 않고 여기 적어 둡니다.<br>
  두 예약작업의 죽은 파일 쓰기 지시는 2026-09-07에 <b>지웠습니다</b>. 공시 감지 작업의 산출물은
  이제 <b>보고 텍스트 자체</b>이며, 「정밀 분석 필요: 예」인 종목은 보고 맨 위에 모아 나옵니다 —
  사람이 그 보고를 읽고 판단합니다. 「공시신호」 열을 자동으로 채우려면 감지를 워크스페이스를
  가진 세션으로 옮겨야 하고, 그건 아직 안 했습니다.<br>
  <b>③ 예측정확도</b> — 열은 있지만 <b>0건이 정상입니다</b>. 가장 오래된 채점이 2026-08-28이라
  검증 기준인 90거래일이 아직 하나도 안 지났습니다(만기 전 57건). 만기가 지나면 9q층이
  워크스페이스의 수정주가로 직접 실현수익률을 계산합니다 — 외부 재조회가 필요 없습니다.<br><br>
  그때까지 이 두 신호의 자리는 <b>패널 신선도</b>가 대신하고 있습니다 —
  분기말이 지났는데 패널에 해당 분기가 없으면 이벤트 점수로 잡힙니다.
  <b>완전한 대체는 아닙니다.</b> 8-K(중대사항)·Form 4(내부자 거래)는 이 방식으로 잡히지 않습니다.
</div>

</section>

<section class="pane" id="pane-audit" hidden>

<div class="tiles" style="margin-bottom:6px">
  <div class="tile"><div class="lbl">패널 행 출처</div><div class="val" id="kAuto">__AUTO__ <span style="font-size:13px;color:var(--text-muted)">/ __TOT__</span></div><div class="note" id="kAutoN">SEC XBRL 자동 __AUTOPCT__% · 나머지 __MAN__행은 원문 수기 판독</div></div>
  <div class="tile"><div class="lbl">태그 함정 「높음」</div><div class="val" style="color:var(--critical)" id="kHi">__HI__</div><div class="note" id="kHiN">자동화가 조용히 틀릴 수 있는 종목</div></div>
  <div class="tile"><div class="lbl">미해결 항목</div><div class="val" style="color:var(--warning)" id="kOpen">__OPEN__</div><div class="note" id="kOpenN">답을 못 찾은 채 남겨 둔 것</div></div>
  <div class="tile"><div class="lbl">검증 통과</div><div class="val" style="color:var(--good)">__CHK__</div><div class="note">산출 48 + 독립 재검증 69 · NG 0 · <b>필터와 무관</b></div></div>
  <div class="tile"><div class="lbl">Drive 동기화</div><div class="val" style="color:__DRIVECOLOR__" id="kDrive">__DRIVEDATE__</div><div class="note" id="kDriveN">__DRIVENOTE__</div></div>
  <div class="tile"><div class="lbl">데이터 확보 큐</div><div class="val" style="color:__DQCOLOR__" id="kDq">__DQVAL__</div><div class="note" id="kDqN">__DQNOTE__</div></div>
  <div class="tile"><div class="lbl">채점 신선도</div><div class="val" style="color:__JFCOLOR__" id="kJf">__JFVAL__</div><div class="note" id="kJfN">__JFNOTE__</div></div>
  <div class="tile"><div class="lbl">재채점 진폭</div><div class="val" style="color:__SHCOLOR__" id="kSh">__SHVAL__</div><div class="note" id="kShN">__SHNOTE__</div></div>
  <div class="tile"><div class="lbl">예측정확도 누적</div><div class="val" style="color:__PHCOLOR__" id="kPh">__PHVAL__</div><div class="note" id="kPhN">__PHNOTE__</div></div>
  <div class="tile"><div class="lbl">판정 성과표</div><div class="val" style="color:__JSCOLOR__" id="kJs">__JSVAL__</div><div class="note" id="kJsN">__JSNOTE__</div></div>
  <div class="tile"><div class="lbl">루브릭 민감도</div><div class="val" style="color:__RSCOLOR__" id="kRs">__RSVAL__</div><div class="note" id="kRsN">__RSNOTE__</div></div>
  <div class="tile"><div class="lbl">사람이 되돌려 준 것</div><div class="val" style="color:__HLCOLOR__" id="kHl">__HLVAL__</div><div class="note" id="kHlN">__HLNOTE__</div></div>
  <div class="tile"><div class="lbl">재현성</div><div class="val" style="color:__RPCOLOR__" id="kRp">__RPVAL__</div><div class="note" id="kRpN">__RPNOTE__</div></div>
  <div class="tile"><div class="lbl">레포 동기화</div><div class="val" style="color:__RSYCOLOR__" id="kRsy">__RSYVAL__</div><div class="note" id="kRsyN">__RSYNOTE__</div></div>
  <div class="tile"><div class="lbl">코덱스 코드감사</div><div class="val" style="color:__CXCOLOR__" id="kCx">__CXVAL__</div><div class="note" id="kCxN">__CXNOTE__</div></div>
  <div class="tile"><div class="lbl">골든 질문</div><div class="val" style="color:__GQCOLOR__" id="kGq">__GQVAL__</div><div class="note" id="kGqN">__GQNOTE__</div></div>
  <div class="tile"><div class="lbl">시세 신선도</div><div class="val" style="color:__PXCOLOR__" id="kPx">__PXAGE__</div><div class="note" id="kPxN">__PXNOTE__</div></div>
  <div class="tile"><div class="lbl">판정·가이드 분리</div><div class="val" style="color:__DBCOLOR__" id="kDb">__DBVAL__</div><div class="note" id="kDbN">__DBNOTE__</div></div>
  <div class="tile"><div class="lbl">틀렸던 것 · 재발방지</div><div class="val" style="color:__DFCOLOR__" id="kDf">__DFVAL__</div><div class="note" id="kDfN">__DFNOTE__</div></div>
  <div class="tile"><div class="lbl">단일 의존 · 대안 없음</div><div class="val" style="color:__NAVCOLOR__" id="kNoAlt">__NAVVAL__</div><div class="note" id="kNoAltN">__NAVNOTE__</div></div>
  <!-- ★ 이 타일만 값을 여기서 못 채운다. 9u층은 이 파일보다 **나중에** 돌기 때문이다
       (로그에 이번 회차 집계선이 다 찍힌 뒤라야 검사 수를 셀 수 있다). 그래서
       stamp_checks.py와 같은 방식으로, 조립이 끝난 HTML에 9u가 직접 끼워 넣는다. -->
  <div class="tile"><div class="lbl">지난 실행 대비</div><div class="val" id="kDelta"><span id="deltaVal">집계 대기</span></div><div class="note" id="kDeltaN">9u층이 실행 뒤에 채웁니다</div></div>
</div>

<div class="warn">
  <b style="color:var(--critical)">⚠ 이 탭의 목적은 「숫자를 믿어도 되는가」 하나입니다</b><br><br>
  <b>가장 위험한 실패 방식은 오류가 아니라 조용한 성공입니다.</b>
  <b>GLW의 표준 매출 태그는 HTTP 200을 반환하고 데이터도 들어 있습니다 — 그런데 2018-09-30에 멈춰 있습니다.</b>
  상태코드만 확인하는 자동화는 이걸 통과시키고 <b>8년 전 숫자를 최신 분기로 씁니다.</b>
  HOOD도 같은 방식으로 2021-06-30에 멈춰 있습니다.
  그래서 이 탭은 <b>「받았는가」가 아니라 「최신 end 날짜가 맞는가」</b>를 봅니다.<br><br>
  <b style="color:var(--s2)">영업이익 문제의 본질은 결측이 아니라 출처입니다.</b>
  <b>JNJ·MRK·BKR·COHR·HOOD·MUFG 6종목은 손익계산서에 영업이익 소계를 두지 않습니다.</b>
  그래서 패널이 비어 있기도 하고(JNJ·COHR 최신 분기), <b>값이 들어 있으면 그것은 제가 계산한 값</b>입니다.
  BKR은 원문 note에 직접 「계산치」라고 적어 두었습니다. 「비어 있다/차 있다」로만 보면 이 차이가 안 보입니다.
  <b>QS의 매출 $0</b>은 결측이 아니라 <b>매출 전 단계 회사의 정확한 표현</b>입니다.
  이런 것을 결측으로 세면 검수 화면이 매주 늑대를 외치고, 그러면 아무도 안 봅니다.
</div>

<h2>1. 종목별 데이터 신뢰도</h2>
<div class="card scroll">
  <table id="tAudit">
    <thead><tr>
      <th style="text-align:left">티커</th><th style="text-align:left">분류</th>
      <th>분기</th><th style="text-align:left;min-width:110px">출처 구성</th><th>자동%</th>
      <th>최신 분기</th><th>미적재</th><th>영업이익</th><th>최신 기간</th>
      <th style="text-align:left">태그 함정</th><th>미해결</th><th>50일선 대조</th><th>창</th>
    </tr></thead>
    <tbody></tbody>
  </table>
  <div class="cap">
    <b>출처 구성</b> — 파란색이 SEC XBRL 자동 적재, 주황색이 원문 수기 판독입니다.
    수기 비중이 높은 것 자체는 나쁘지 않습니다(오히려 눈으로 확인한 값입니다). 다만 <b>재현이 안 됩니다</b> —
    다음 갱신 때 사람이 다시 읽어야 합니다. <b>MUFG·SPCX는 100% 수기</b>이고 구조적으로 자동화가 불가능합니다
    (MUFG는 IFRS 태그, SPCX는 비상장).<br>
    <b style="color:var(--s2)">오른쪽 두 열은 감사에서 사실이 틀렸다고 지적받아 고친 것입니다.</b>
    이전에는 NTRA·RMBS·QS·CRSP·NVTS 5종목을 「밀림」으로 표시했는데,
    실제로 창이 밀린 것은 <b>NTRA(−1)·QS(−1)·RMBS(−2) 3종목뿐</b>이고 <b>CRSP·NVTS는 창이 정상</b>입니다.
    이 다섯은 「밀렸다」가 아니라 <b>제3자 게재 50일선 값을 확보하지 못해 대조 자체를 못 한 종목</b>이었습니다.
    두 가지는 다른 문제입니다.<br>
    <b>50일선 대조</b>는 「50개 종가의 단순평균 = 제3자가 게재한 50일 이동평균」이라는 항등식으로
    시계열 전체를 한 번에 검증한 결과입니다. 게재값을 확보한 19종목 중 <b>18종목이 오차 0.0054 이내</b>,
    <b>MUFG 하나만 +0.0416 어긋납니다.</b> 이전 허용오차 0.05는 <b>정확히 MUFG를 통과시키는 값</b>이었습니다 —
    답에 맞춰 고른 기준이라 0.01로 조이고 MUFG를 미해결로 올렸습니다.<br>
    <b>최신 기간</b>의 「누계」는 가장 최근 기간을 분기값이 아니라 누계(반기·9개월·연간)로만 보유한다는 뜻입니다.
  </div>
</div>

<h2>2. 태그 함정 — 자동화가 조용히 틀릴 수 있는 지점</h2>
<div class="card scroll">
  <table id="tTag">
    <thead><tr><th style="text-align:left">티커</th><th>위험</th><th style="text-align:left">내용</th></tr></thead>
    <tbody></tbody>
  </table>
  <div class="cap">
    2026-08-28에 <code>companyconcept</code> API를 25종목 전부 돌려 확인한 결과입니다.
    <b>표준 매출 태그가 통하는 종목이 25개 중 15개로 오히려 소수입니다.</b>
    MRK·COIN·PLUG는 <code>Revenues</code>, RMBS는 <code>...IncludingAssessedTax</code>,
    NEE는 <code>RegulatedAndUnregulatedOperatingRevenue</code>를 써야 하고, QS는 아예 매출 태그가 없습니다.<br>
    <b>또 하나</b> — XBRL·전문검색 색인은 <b>최대 한 달 지연됩니다.</b>
    7/29~7/30에 제출된 GLW·COIN의 2026 Q2가 8/28에도 일부 개념에서 조회되지 않았습니다.
    최신 공시 탐지는 <code>data.sec.gov/submissions/</code>의 filingDate 배열을 먼저 봐야 합니다.
  </div>
</div>

__TAGSTALL__

__SLATABLE__

<h2>3. 미해결 항목 — 답을 못 찾은 채 남겨 둔 것</h2>
<div class="card scroll">
  <table id="tOpen">
    <thead><tr><th style="text-align:left">티커</th><th style="text-align:left">내용</th><th style="text-align:left">무엇이 걸려 있나</th></tr></thead>
    <tbody></tbody>
  </table>
  <div class="cap">
    <b>이 표가 비어 있는 것보다 채워져 있는 편이 낫습니다.</b> 여기 없는 오류가 진짜 위험합니다.<br>
    <b style="color:var(--s2)">GLW 한 건은 등급을 직접 바꿉니다</b> — [3rd] D/E 0.71과 SEC 산출 0.642 중
    어느 쪽을 쓰느냐로 <b>B(80) ↔ A(85)</b>가 갈립니다. 루브릭 경계가 정확히 0.7이기 때문입니다.
    현재 대시보드는 <b>보수적으로 0.71 기준 B</b>를 쓰고 있고, 그 선택 자체를 여기 적어 둡니다.
  </div>
</div>

<h2>5. 내 섹터 구분과 실측 군집이 어긋나는 지점</h2>
<div class="card scroll">
  <table id="tMis">
    <thead><tr><th style="text-align:left">군집</th><th>종목 수</th><th>내부 평균 상관</th><th style="text-align:left">내 섹터 구분으로는</th></tr></thead>
    <tbody></tbody>
  </table>
  <div class="cap">
    48거래일(2026-06-17~08-25) 일간 로그수익률 47개로 24×24 상관행렬을 추정하고,
    거리 = 1 − 상관, 평균 연결로 계층 군집한 결과입니다. 임계 0.55와 0.65에서 결과가 같아
    <b>그 구간에서는 안정적</b>입니다.<br><br>
    <b style="color:var(--critical)">그래도 이 라벨을 못 박으면 안 됩니다.</b>
    관측치 47개로 자유도 276짜리 행렬을 추정하고 있습니다 — 구조적으로 과적합입니다.
    게다가 이 창에는 AI 관련주 조정 구간이 들어 있어 <b>상관이 평소보다 높게 나올 조건</b>입니다.
    <b>최소분산 최적화 같은 데 그대로 넣으면 잡음을 신호로 착각합니다.</b>
    주간 스냅샷이 8~12주 쌓이면 창을 넓혀 재추정할 수 있습니다. 그때까지는 <b>「표시」로만 쓰고 「칸막이」로 쓰지 마십시오.</b>
  </div>
</div>


<h2>6. 이번에 찾아서 고친 결함 — 이 탭을 만든 이유</h2>
<div class="card scroll">
  <div class="cap" style="margin:0 0 12px;font-size:12.5px;color:var(--text-primary)">
    <b style="color:var(--critical)">먼저 밝힐 것</b> — 아래 결함들은 <b>직전 검증이 전부 통과한 상태에서 남아 있었습니다</b> — 검사가 통과했다는 것과 결과가 옳다는 것은 다릅니다.
    검사가 틀린 게 아니라 <b>그 검사들이 아예 없었습니다.</b> 크기(scale) 검사도, 기간유형 검사도 없었습니다.
    검수 탭을 붙이자마자 나온 것이 이것이니, <b>탭을 만든 값은 이미 했다고 봅니다.</b>
    찾아준 것은 이 산출물을 적대적으로 감사한 별도 에이전트입니다.
  </div>
  <table>
    <thead><tr><th style="text-align:left">결함</th><th>규모</th><th style="text-align:left">무엇이 잘못됐나</th><th style="text-align:left">어떻게 고쳤나</th></tr></thead>
    <tbody>
      <tr class="mismatch">
        <td style="text-align:left"><b>금액 단위 10⁶배 과대</b></td>
        <td class="num">58셀 · 20개 종목</td>
        <td style="text-align:left" class="why">수기 판독 행에서 백만 단위 원문을 두 번 곱했습니다.
          <b>AAPL 자기자본이 $65,830조</b>로 들어가 있었습니다. 자본·영업현금흐름에 집중됐습니다.</td>
        <td style="text-align:left" class="why">전부 1e6으로 나눴습니다. 판정은 자릿수 분포가
          <b>1e11에서 끊기고 1e12~1e16에 58개가 몰려 있는</b> 이분화라 경계를 고를 여지가 없었습니다.
          <b>백업과 셀 단위로 대조해 배율이 정확히 1e6인 것을 확인</b>했습니다.</td></tr>
      <tr class="mismatch">
        <td style="text-align:left"><b>누계 행이 「분기」로 라벨링</b></td>
        <td class="num">9행 확정 · 4행 미확정</td>
        <td style="text-align:left" class="why">AAPL 2026-06-27은 <b>9개월 누계</b>인데 분기로 적혀 있었고,
          COHR 2026-06-30은 <b>연간</b>이었습니다. CRSP·HOOD·PLUG는 note에 「상반기 누계」라고 써 두고도
          period_type은 Q였습니다. 이대로 두면 <b>최신 분기 매출이 3~4배로 보입니다.</b></td>
        <td style="text-align:left" class="why">note 원문 또는 산술 항등식이 있는 9행만 고쳤습니다
          (AAPL 9M − 2개 분기 = 109,417 · COHR FY − 3개 분기 = 2,045,533).
          <b>IONQ·SPCX 4행은 근거를 못 만들어 '?'로 남기고 미해결로 올렸습니다.</b></td></tr>
      <tr>
        <td style="text-align:left"><b>큐가 BE를 못 잡았다</b></td>
        <td class="num">1종목</td>
        <td style="text-align:left" class="why">BE의 최신 분기 숫자는 <b>10-Q가 아니라 8-K 보도자료(EX-99.1)</b>에서 왔고,
          그 분기의 법정기한은 이미 지났습니다. 그런데 큐는 0점을 줬습니다.</td>
        <td style="text-align:left" class="why">「정기보고서 인용 없음」을 데이터 성분에 넣었습니다(5점).
          <b>처음엔 이벤트 성분에 30점으로 넣었다가 되돌렸습니다</b> —
          PANW·ON·MUFG까지 「연체」로 몰았는데, 확인해 보니 그 종목들은 <b>10-Q가 있는데 제가 인용을 안 적었을 뿐</b>이었습니다.
          「회사가 늦었다」와 「내 기록이 불완전하다」는 다른 이야기입니다.</td></tr>
      <tr>
        <td style="text-align:left"><b>허용오차를 답에 맞춰 골랐다</b></td>
        <td class="num">1건</td>
        <td style="text-align:left" class="why">50일선 대조 허용오차 0.05는 <b>정확히 MUFG 하나(오차 0.0416)를 통과시키는 값</b>이었습니다.
          나머지 18종목은 전부 0.0054 이내였습니다.</td>
        <td style="text-align:left" class="why">0.01로 조이고 <b>MUFG를 통과시키지 않았습니다.</b>
          미해결 항목으로 올렸습니다 — ADR 환산 때문으로 추정하나 확인하지 못했습니다.</td></tr>
      <tr>
        <td style="text-align:left"><b>「가격창 밀림」 목록이 사실과 달랐다</b></td>
        <td class="num">5종목 중 2종목 오기</td>
        <td style="text-align:left" class="why">NTRA·RMBS·QS·CRSP·NVTS를 밀림으로 표시했는데,
          실제로 창이 밀린 건 <b>NTRA·QS·RMBS 3종목</b>이고 <b>CRSP·NVTS는 창이 정상</b>이었습니다.
          이 다섯의 공통점은 밀림이 아니라 <b>제3자 게재값을 확보하지 못해 대조를 못 한 것</b>이었습니다.</td>
        <td style="text-align:left" class="why">하드코딩을 버리고 <b>창의 마지막 거래일을 최빈값과 비교해 산출</b>합니다.
          대조 상태는 별도 열로 분리했습니다.</td></tr>
      <tr>
        <td style="text-align:left"><b>본문 사실 오기</b></td>
        <td class="num">3건</td>
        <td style="text-align:left" class="why">「MRK·BKR·HOOD의 영업이익이 비어 있다」 — 셋 다 값이 있습니다.
          「52/53주는 AAPL·ON·MRVL」 — JNJ가 빠졌습니다.
          MUFG(외국민간발행인)·SPCX(비상장)에 <b>10-Q 40일 기한</b>을 매겼습니다.</td>
        <td style="text-align:left" class="why">영업이익은 「결측」이 아니라 <b>「계산치」</b>로 다시 서술했습니다.
          52/53주는 4종목으로 정정. MUFG·SPCX는 기한 산출에서 제외했습니다.</td></tr>
      <tr>
        <td style="text-align:left"><b>검증이 독립적이지 않았다</b></td>
        <td class="num">4개 검사</td>
        <td style="text-align:left" class="why">「독립 재계산」이라 적어 놓고 <b>변동성 경계를 산출물 자신에서 가져와</b>
          산출물의 점수와 비교했습니다. 20일선 교차와 미적재 항목은 <b>어디서도 원본에서 다시 만들지 않았습니다.</b>
          제출기한 검사는 산출물 내부 항등식이라 결산 달력 오류를 <b>원리적으로 못 잡습니다.</b></td>
        <td style="text-align:left" class="why">검증 스크립트가 <b>원본 CSV만 읽어 처음부터 다시 계산</b>하도록 다시 썼고,
          결산 달력은 <b>외부에서 아는 사실</b>(AAPL 9월·PANW 7/31·MRVL 1월말·COHR 6/30·MUFG 3월)로 박아 검사합니다.</td></tr>
      <tr>
        <td style="text-align:left">배점 경계에 종목이 정확히 걸림</td>
        <td class="num">1종목</td>
        <td style="text-align:left" class="why">연율 변동성 4분위 경계가 ON 자신의 값과 같아서,
          경계를 포함(≥)으로 두느냐 배타(&gt;)로 두느냐로 <b>ON이 이번 주 큐에 들어오고 빠집니다.</b></td>
        <td style="text-align:left" class="why">고치지 않고 <b>큐 탭 본문에 그대로 적었습니다.</b>
          관례 하나로 결과가 바뀌는 자리를 숨기는 것이 더 나쁩니다.</td></tr>
    </tbody>
  </table>
  <div class="cap">
    <b>고치지 못한 채 남긴 것</b> — IONQ·SPCX의 2025·2026 6월 기간이 분기인지 누계인지 확정하지 못했습니다.
    IONQ는 직전 분기값 자체가 「반기 − 2분기」로 역산된 것이라 순환 참조이고, SPCX는 비상장 시절 자료라
    대조할 분기 계열이 없습니다. <b>추정해서 채우는 대신 '?'로 두고 여기 적습니다.</b>
    IONQ의 매출 성장률 해석이 여기 걸려 있습니다 — 80.0M이 분기면 전분기 대비 +23.7%이고, 반기면 2분기가 15.4M로 <b>역성장</b>입니다.
  </div>
</div>

</section>
"""

# ── 표A 트렌드 (2026-09-06 신설) — 주간 스냅샷 작업이 CSV로 병행 기록하는 표A(주간 집계)
#   최근 8주를 그대로 표로 보여준다. 그 작업 4단계 보고 형식과 같은 열 순서라 낯설지 않다.
#   파일이 없으면(첫 스냅샷 실행 전) 표를 그리지 않고 "아직 이력 없음"만 정직하게 적는다 —
#   값을 지어내지 않는다.
import csv as _csv0
_SNAP_SRC = '/home/claude/snapshot_history.csv'
if os.path.exists(_SNAP_SRC):
    _snap_rows = list(_csv0.DictReader(open(_SNAP_SRC, encoding='utf-8-sig')))[-8:]
    _snap_trs = ''.join(
        f"<tr><td>{r['date']}</td><td>{r['n_tickers']}</td><td>{r['below_ma50']}</td>"
        f"<td>{r['below_ma200']}</td><td>{r['grade_a']}</td><td>{r['grade_b']}</td>"
        f"<td>{r['grade_c']}</td><td>{r['grade_d']}</td><td>{r['grade_f']}</td>"
        f"<td>{r['avg_upside_pct']}</td><td style=\"text-align:left\">{r['note']}</td></tr>"
        for r in _snap_rows)
    SNAPTREND_HTML = (
        '<h2>0. 주간관측 트렌드 — 관심종목 주간 스냅샷 최근 8주</h2>\n'
        '<div class="card scroll">\n  <table>\n'
        '    <thead><tr><th>날짜</th><th>종목수</th><th>50일선아래</th><th>200일선아래</th>'
        '<th>A</th><th>B</th><th>C</th><th>D</th><th>F</th><th>평균여력%</th>'
        '<th style="text-align:left">비고</th></tr></thead>\n'
        f'    <tbody>{_snap_trs}</tbody>\n  </table>\n'
        '  <div class="cap">'
        '「관심종목 주간 스냅샷 적재」 작업이 매주 남기는 집계입니다(최대 60주 누적, 여기는 최근 8주만).'
        ' 등급 분포·50일/200일선 아래 종목수·평균 상승여력의 추세를 봅니다 — 개별 종목 상세는'
        ' 지표 시트 「주간관측」·「최근변화」 열을 보십시오.'
        '  </div>\n</div>\n'
    )
else:
    SNAPTREND_HTML = (
        '<div class="cap" style="margin:6px 2px">'
        '주간관측 트렌드 — 「관심종목 주간 스냅샷 적재」 작업이 아직 CSV를 한 번도 안 남겼습니다.'
        ' 첫 실행 후부터 여기 최근 8주 추세가 뜹니다. (정상 대기 상태 — 실패 아님)'
        '</div>\n'
    )
QUEUE_HTML = QUEUE_HTML.replace('__SNAPTREND__', SNAPTREND_HTML)

QUEUE_HTML = QUEUE_HTML + '\n</section>\n\n<section class="pane" id="pane-quant" hidden>\n\n<div class="warn">\n  <b style="color:var(--critical)">⚠ 이 탭은 「아직 못 하는 것」을 세는 곳입니다</b><br><br>\n  백테스트가 성립하려면 넷이 필요합니다 — <b>충분한 표본 · 편향 없는 유니버스 · 시점별 값 · 거래비용</b>.\n  넷 다 구조는 만들었지만 <b>표본 하나가 아직 부족합니다.</b>\n  아래 숫자를 보고 「그래서 백테스트를 돌려도 되는가」를 판단하십시오. <b>지금은 아직 아닙니다.</b>\n</div>\n\n<div class="tiles" style="margin-bottom:6px">\n  <div class="tile"><div class="lbl">유니버스</div><div class="val">__NUNI__</div><div class="note">퇴출 0 · 감시 시작 __FIRSTW__</div></div>\n  <div class="tile"><div class="lbl">공시일 확보</div><div class="val" style="color:var(--good)">__KNOWN__%</div><div class="note">룩어헤드 방지의 전제 · 지연 중앙값 __LAGMED__일</div></div>\n  <div class="tile"><div class="lbl">수익률 관측치</div><div class="val" style="color:var(--warning)">__MEDOBS__</div><div class="note">중앙값 · 최장 999 · 검정에는 500~750 필요</div></div>\n  <div class="tile"><div class="lbl">리스테이트먼트</div><div class="val" style="color:var(--warning)">__NREST__</div><div class="note">vintage로 보존 · 반올림 __NSOFT__건은 제외</div></div>\n</div>\n\n<h2>1. 유니버스 — 생존편향은 스키마로 고쳐지지 않습니다</h2>\n<div class="card scroll">\n  <table id="tUni">\n    <thead><tr><th style="text-align:left">티커</th><th style="text-align:left">섹터</th><th>감시 시작</th>\n      <th>재무 분기</th><th>재무 시작</th><th>가격 관측치</th><th>가격 시작</th><th style="text-align:left">비고</th></tr></thead>\n    <tbody></tbody>\n  </table>\n  <div class="cap">\n    <b style="color:var(--critical)">__SURVTXT__</b><br>\n    가격 데이터는 <b>__PXEARLIEST__</b>까지 거슬러 가는데 감시 시작(최초 편입일)은 <b>__FIRSTW__</b>이니,\n    그 사이 <b>__GAPDAYS__일 구간의 백테스트는 「살아남을 것을 이미 알고 고른 목록」으로 돌리는 것</b>입니다.\n    <b>이 스키마가 하는 일은 그 사실을 숨기지 않는 것뿐입니다.</b><br>\n    각 종목의 <b>감시 시작일 이후 구간은 편향이 없습니다</b> — 편입·퇴출이 날짜와 함께 기록되기 때문입니다.\n    시점별 유니버스 크기(위 문장의 날짜별 분포)는 universe_meta.json에서 <b>실행마다 다시 계산</b>됩니다 —\n    손으로 적으면 편입할 때마다 낡습니다(2026-09-08에 실제로 그렇게 낡아 있던 것을 고쳤습니다).\n  </div>\n</div>\n\n<h2>2. 리스테이트먼트 — 나중에 바뀐 값을 그때 알았던 것처럼 쓰면 안 됩니다</h2>\n<div class="card scroll">\n  <table id="tVint">\n    <thead><tr><th style="text-align:left">티커</th><th style="text-align:left">항목</th><th>기간</th>\n      <th style="text-align:left">종류</th><th>최초 공시</th><th>수정 공시</th><th>변경폭</th></tr></thead>\n    <tbody></tbody>\n  </table>\n  <div class="cap">\n    <b style="color:var(--s2)">가장 큰 사례가 이것입니다</b> — <b>COIN의 2025년 상반기 영업현금흐름</b>은\n    처음 공시(2025-07-31) 때 <b>$145.7M</b>이었는데, 1년 뒤 10-Q의 비교 표시에서는 <b>$1,092.8M</b>입니다.\n    <b>+650%</b>입니다. 2025년 8월 시점의 시그널을 지금 값으로 계산하면\n    그때는 알 수 없던 숫자로 매매 판단을 만드는 것이 됩니다.<br>\n    <b>세 종류를 구분합니다.</b> <code>restatement</code>는 재무제표 양식에서 값이 바뀐 진짜 수정,\n    <code>amendment</code>는 수정신고(/A)가 원본을 고친 것,\n    <code>rounding</code>은 위임장(DEF 14A) 같은 비재무 양식이 반올림해 실은 것입니다.\n    LEU의 2025년 순이익이 10-K에서 $77.8M, 위임장에서 $78.0M인 게 그 예인데\n    <b>이걸 수정으로 세면 매 분기 가짜 경보가 납니다.</b><br>\n    규칙: <b>백테스트는 기준일까지 공시된 vintage를, 현황 화면은 최신 vintage를 씁니다.</b>\n    어느 쪽이 옳은지 판정하지 않습니다.\n  </div>\n</div>\n\n<h2>3. 가격 출처와 관측치 — 지금 얼마나 있는가</h2>\n<div class="card scroll">\n  <table id="tPx">\n    <thead><tr><th style="text-align:left">티커</th><th>관측치</th><th style="text-align:left">출처</th>\n      <th style="text-align:left">수정주가</th><th>시작</th><th>끝</th><th style="text-align:left">비고</th></tr></thead>\n    <tbody></tbody>\n  </table>\n  <div class="cap">\n    <b style="color:var(--s2)">stockanalysis.com 이력 페이지(기간 5년·행수 1000)로 수집 경로를 확정한 뒤,</b>\n    <b>__NUNI__종목 중 __PXHAVE__종목이 가격을 갖게 됐습니다.</b> 관측치는 중앙값 <b>__PXMED__개</b>,\n    최소 <b>__PXMIN__개</b> · 최대 <b>__PXMAX__개</b>이고 전부 <b>수정주가(long 소스)</b>입니다.<br>\n    <b style="color:var(--critical)">__PXNONE__종목(__PXNONELIST__)은 아직 가격이 없습니다</b> —\n    신규 편입 직후라 수집을 못 했거나 접근이 막힌 상태입니다. 이 종목들은 이번 회차 팩터·백테스트\n    계산에서 빠집니다(0으로 채우지 않습니다 — 빈 값이 지어낸 값보다 낫습니다).<br>\n    <b>수정주가 값 자체의 옳고 그름은 이 카드가 판정하지 않습니다</b> — 배당·분할 기록으로 수정계수를\n    직접 계산해 stockanalysis 값과 대조하는 별도 층(9p)이 그 일을 하고, verify_pipeline.py가 매 실행\n    그 결과를 확인합니다. 이 카드는 <b>관측치 수(표본 크기)</b>만 보고합니다.\n  </div>\n</div>\n\n<h2>4. 거래비용 — 무엇을 재고 무엇을 가정했는지</h2>\n<div class="card scroll">\n  <table id="tCost">\n    <thead><tr><th style="text-align:left">티커</th><th>일평균 거래대금</th><th>연율 변동성</th>\n      <th>반스프레드<br><span style="font-weight:400;color:var(--text-muted)">가정</span></th>\n      <th>$100K</th><th>$1M</th><th>$10M</th><th>$10M 참여율</th></tr></thead>\n    <tbody></tbody>\n  </table>\n  <div class="cap">\n    <b>측정한 것은 거래대금 하나뿐입니다.</b> 거래량 × 종가의 중앙값이고 가정이 없습니다.<br>\n    <b style="color:var(--critical)">스프레드는 추정에 실패했습니다.</b>\n    호가 데이터가 없어 Roll(1984) 추정량을 종가로 돌렸는데,\n    <b>일평균 거래대금 $1B을 넘는 12종목 전부가 추정 실패이거나 20bp를 넘게</b> 나왔습니다.\n    이 규모 종목의 실제 스프레드는 1~5bp입니다. AAPL($10.7B)조차 값을 못 냈고 BE는 615bp가 나왔습니다.\n    원인은 명확합니다 — Roll은 음의 자기공분산을 전부 스프레드로 돌리는데,\n    연율 변동성 60~124%짜리 종목에서는 작은 잡음 자기상관만으로 수백 bp가 만들어지고\n    <b>관측치 48개로는 그 잡음을 걸러낼 수 없습니다.</b>\n    그래서 <b>Roll 값은 저장만 하고 쓰지 않습니다.</b> 표의 반스프레드는 거래대금 구간별 통상 수준을 넣은\n    <b>가정치</b>이고, 브로커 체결 보고서로 교체해야 할 자리입니다.<br>\n    <b>시장충격</b>도 가정입니다 — 제곱근 법칙 <code>γ·σ·√(주문/거래대금)</code>에 γ=0.5를 썼습니다.\n    우리 체결 기록이 없으면 γ는 추정할 수 없습니다.<br>\n    <b>운용 규모별 편도 비용</b>: $1M → 3.0bp · $10M → 6.9bp · $100M → 19.1bp (동일비중 전량 회전 기준).\n    하루 거래대금의 10%를 넘는 종목은 $100M에서도 0개지만,\n    <b>MUFG는 $10M 주문이 하루 거래대금의 15.8%</b>라 단일 주문으로는 이미 제약입니다.\n  </div>\n</div>\n\n<div class="pend">\n  <b>백테스트까지 남은 것 — 넷 중 셋은 끝났습니다</b><br><br>\n  <b>① 표본 <span style="color:var(--warning)">__SAMPLESTATUS__</span></b> — 수익률 관측치가 종목마다 다릅니다.\n  중앙값 <b>__PXMED__개</b>(수집 경로 확정 — stockanalysis.com 이력 페이지 기간 5년·행수 1000)이고,\n  <b>__PXNONE__종목(__PXNONELIST__)은 여전히 0개</b>입니다. 관측치가 있는 종목도 표본이 500~750개는\n  돼야 팩터 유의성을 안정적으로 말할 수 있습니다(위 「팩터 시계열과 IC」 절 참고 — 지금 시점 Bonferroni\n  보정 유의 __NSIGBONF__건).<br>\n  <b>② 유니버스 <span style="color:var(--good)">완료</span></b> — __NUNI__종목 진입일 기록, 기준일별 유니버스 관문 작동.\n  다만 위에 적은 대로 과거 구간의 편향은 제거되지 않습니다.<br>\n  <b>③ vintage <span style="color:var(--good)">완료</span></b> — 원시 팩트 2,181행을 접수번호별로 보존,\n  진짜 수정 5행 검출, 시점별 조회 함수 작동.<br>\n  <b>④ 거래비용 <span style="color:var(--good)">완료</span></b> — 거래대금 측정, 충격 모형, 유동성 제약 산출.\n  스프레드만 가정치이고 그 이유를 위에 적었습니다.\n</div>\n\n</section>\n'

# ★ 「퀀트 기반」 탭 맨 앞에 붙는 히어로 카드 — 별도 파일에서 읽는다(위 경고 참고: 이 거대한
#   리터럴 안에서 직접 편집하지 않는다). 경고 상자 앞, 섹션 번호가 없는 도입부다.
_hero = open('/home/claude/quant_hero.html', encoding='utf-8').read()
_tripod = open('/home/claude/quant_tripod.html', encoding='utf-8').read()
_lev_ref = open('/home/claude/quant_leverage_ref.html', encoding='utf-8').read()
# ★ 2026-09-08 (LEI v1): 매크로 카드 — 9ad층(s9ad_macro_regime.py) → build_macro_card.py가 만든다.
#   파일이 없으면(9ad층이 안 돌았으면) 「미수집」 안내 한 줄로 대신한다 — 숫자를 지어내지 않는다.
_macro_p = '/home/claude/quant_macro.html'
_macro = (open(_macro_p, encoding='utf-8').read() if __import__('os').path.exists(_macro_p) else
          '<div class="card" style="margin:0 0 22px;padding:18px 22px;color:var(--text-muted)">매크로 카드 미생성 — python3 s9ad_macro_regime.py && python3 build_macro_card.py</div>\n')
_hero_anchor = '<section class="pane" id="pane-quant" hidden>\n\n<div class="warn">'
assert QUEUE_HTML.count(_hero_anchor) == 1, '퀀트 탭 경고 상자 앵커를 찾지 못했다'
QUEUE_HTML = QUEUE_HTML.replace(
    _hero_anchor,
    '<section class="pane" id="pane-quant" hidden>\n\n' + _hero + '\n' + _tripod + '\n' + _macro + _lev_ref + '\n<div class="warn">', 1)

QUEUE_HTML = (QUEUE_HTML
    .replace('__GAP__', str(OPS['gap12']))
    .replace('__BAND__', str(OPS['band'])))

_tot = sum(v['n'] for v in OPS['data'].values())
_auto = sum(v['auto'] for v in OPS['data'].values())
_hi = sum(1 for v in OPS['data'].values() if v['tag_risk'][0] == '높음')
_open = sum(len(v['open_items']) for v in OPS['data'].values())
QUEUE_HTML = (QUEUE_HTML
    .replace('__AUTO__', str(_auto)).replace('__TOT__', str(_tot))
    .replace('__MAN__', str(_tot - _auto))
    .replace('__AUTOPCT__', f"{_auto / _tot * 100:.1f}")
    .replace('__HI__', str(_hi)).replace('__OPEN__', str(_open))
    .replace('__CHK__', '117'))

# Drive 동기화 타일 — 2026-09-07에 출처를 갈아 끼웠다.
# ★ 전에는 ops_data.json의 drive_sync를 읽었고, 그건 drive_sync_log.csv에서 왔다. 그 CSV는
#   예약 작업이 쓰기로 돼 있었는데 예약 작업은 이 워크스페이스에 파일을 못 남긴다 —
#   즉 **영원히 없는 파일**이었다. 타일은 늘 「점검 전」이면서 "아직 한 번도 안 돌았다,
#   정상 대기 상태"라는 틀린 안내를 달고 있었다. 이제 9t층(s9t_drive_sync.py)이 계산한
#   결과를 직접 읽는다. 9t층은 이 파일보다 먼저 돈다(run_pipeline.sh 93행 → 104행).
_dsync_path = '/home/claude/pipeline/out/drive_sync_latest.json'
_ds = json.load(open(_dsync_path, encoding='utf-8')) if os.path.exists(_dsync_path) else None
if _ds and _ds.get('files'):
    _bad = [e for e in _ds['files'] if e['status'] != '일치']
    if _bad:
        _oldest = max((e['days'] for e in _bad if e.get('days') is not None), default=None)
        _drive_date = (f"어긋남 {len(_bad)}건" + (f" · 최장 {_oldest}일째" if _oldest is not None else ""))
        _drive_color = 'var(--critical)'
    else:
        _drive_date = '전부 일치'
        _drive_color = 'var(--good)'
    _drive_note = ' · '.join(
        f"{e['file']}: {e['status']}" + (f"({e['days']}일)" if e.get('days') is not None else '')
        for e in _ds['files'])
    _drive_note += (' — 파이프라인은 어긋남을 알려 줄 수만 있고 Drive에 쓸 수는 없다. '
                    '올리는 법: Drive에서 그 파일 우클릭 → 파일 버전 관리 → 새 버전 업로드 → '
                    '바탕화면 AI투자시스템\\06_데이터·대장 의 같은 이름 파일 선택. '
                    '(파일 ID가 유지돼 Apps Script를 안 건드려도 된다. 지우고 새로 올리면 '
                    'ID가 바뀌고 같은 이름이 둘이 되는 순간 시트가 멈춘다.)')
else:
    _drive_date = '점검 전'
    _drive_note = ('9t층이 아직 안 돌았다 — python3 s9t_drive_sync.py')
    _drive_color = 'var(--text-muted)'
QUEUE_HTML = (QUEUE_HTML
    .replace('__DRIVEDATE__', _drive_date).replace('__DRIVENOTE__', _drive_note)
    .replace('__DRIVECOLOR__', _drive_color))

# ── 태그 정지 「계산으로 찾은 것」 (2026-09-07 신설) ───────────────────────────
# ★ 왜 만들었나: 9m층(s9m_tag_stall.py)이 패널 값에서 **계산으로** 태그 정지 종목을
#   찾아 tag_stall.json에 저장하는데, **그 파일을 아무도 안 읽고 있었다.** 화면의
#   「태그 함정」 표는 build_ops.py에 손으로 적어 둔 딕셔너리에서만 나왔다.
#   그래서 계산이 찾은 10종목 중 5종목(CCJ·CRCL·LLY·QCOM·SOFI)이 어디에도 안 떴다 —
#   그중 CCJ·SOFI는 같은 날 채점을 보류한 바로 그 두 종목이고, CCJ의 영업이익 태그가
#   5분기째 멈췄다는 사실이 계산돼 있는데도 화면엔 없었다.
#
# ★ 그렇다고 손목록을 지우지 않는다. 9m층 스스로 auto_missed로 기록해 뒀듯이
#   **계산이 못 잡는 것이 실제로 있다**(GLW·HOOD·NVTS). 둘 다 필요하므로 나란히 놓고
#   어느 쪽에서 나왔는지를 표에 적는다.
#
# ★ 등급(높음/중간/낮음)은 **건드리지 않는다.** 계산 결과에 위험 등급을 새로 매기는 것은
#   「표시만 한다, 새 판단은 안 만든다」를 어기는 일이다. 여기서는 사실만 옮긴다.
_ts_path = '/home/claude/pipeline/out/tag_stall.json'
_ts = json.load(open(_ts_path, encoding='utf-8')) if os.path.exists(_ts_path) else None
if _ts and _ts.get('found'):
    # 「손목록에 있다」는 등급이 아니라 **사람이 뭐라도 적어 뒀는가**로 본다.
    # 등급으로 가르면 JNJ(낮음 · 「영업이익 태그가 2015-03-29에서 멈춤」)처럼
    # 이미 적혀 있는 종목이 「계산에서만 나옴」으로 잘못 표시된다.
    _DEFAULT_NOTE = '실측표에서 특이사항 없음'
    _hand = {t for t, v in OPS['data'].items() if v['tag_risk'][1] != _DEFAULT_NOTE}
    _rows_ts, _only_calc = [], []
    for t in sorted(_ts['found']):
        v = _ts['found'][t]
        _in_hand = t in _hand
        if not _in_hand:
            _only_calc.append(t)
        for fl in v['flags']:
            _state = ('값이 아예 없음' if fl['kind'] == 'absent'
                      else f"{fl['last']}에서 멈춤")
            _behind = (f"{fl['behind_q']:.0f}분기" if fl.get('behind_q') else '—')
            _cls = '' if _in_hand else ' class="mismatch"'
            _src = '수기 목록에도 있음' if _in_hand else '<b>계산에서만 나옴</b>'
            _rows_ts.append(
                f'<tr{_cls}>'
                f'<td style="text-align:left"><b>{t}</b></td>'
                f'<td style="text-align:left">{fl["ko"]}</td>'
                f'<td style="text-align:left">{_state}</td>'
                f'<td class="num">{_behind}</td>'
                f'<td class="num">{v["newest"]}</td>'
                f'<td style="text-align:left">{_src}</td></tr>')
    _missed = _ts.get('auto_missed') or []
    TAGSTALL_HTML = f'''
<h2>2b. 태그 정지 — 손목록이 아니라 <b>값으로</b> 찾은 것 ({len(_ts["found"])}종목)</h2>
<div class="card scroll">
  <table>
    <thead><tr><th style="text-align:left">티커</th><th style="text-align:left">항목</th>
      <th style="text-align:left">상태</th><th>뒤진 정도</th><th>패널 최신</th>
      <th style="text-align:left">출처</th></tr></thead>
    <tbody>{''.join(_rows_ts)}</tbody>
  </table>
  <div class="cap">
    <b>위 2번 표는 사람이 손으로 적은 목록이고, 이 표는 패널 값에서 계산한 것입니다.</b>
    상태코드가 아니라 <b>값이 몇 분기째 안 바뀌었는가</b>로 판정하므로,
    API가 200을 돌려주면서 옛 값을 주는 경우를 잡습니다.<br>
    <b style="color:var(--s2)">굵게 표시된 {len(_only_calc)}종목({' · '.join(_only_calc) or '없음'})은
    수기 목록에 없던 종목입니다.</b> 2026-09-07까지 이 계산 결과가 저장만 되고
    화면 어디에도 안 나오고 있었습니다 — 그래서 CCJ의 영업이익 태그가 5분기째 멈춘 사실이
    채점 보류 사유를 적을 때 참고되지 못했습니다.<br>
    <b>그렇다고 손목록이 필요 없는 것은 아닙니다.</b> 이 계산은
    <b>{' · '.join(_missed) or '없음'}</b>를 못 잡습니다(9m층이 <code>auto_missed</code>로
    스스로 기록해 둔 값입니다). 비표준 태그를 써야 하는 종목은 값이 멈추는 게 아니라
    <b>애초에 다른 이름으로 들어오기</b> 때문에 값만 봐서는 안 보입니다.
    <b>둘 다 있어야 합니다.</b>
  </div>
</div>'''
else:
    TAGSTALL_HTML = ('<div class="pend">9m층 산출물(tag_stall.json)이 없습니다 — '
                     'python3 s9m_tag_stall.py</div>')
QUEUE_HTML = QUEUE_HTML.replace('__TAGSTALL__', TAGSTALL_HTML)

# ── 허용 경과일 표 (2026-09-07) ───────────────────────────────────────────────
#   「며칠째」 옆에 「며칠까지가 정상인가」와 「넘기면 무엇이 틀어지는가」를 같이 놓는다.
#   숫자는 sla.json에서 읽고 여기서 새로 정하지 않는다.
_SLA_HEAD = '\n<h2>2c. 허용 경과일 — 「며칠째」가 괜찮은 건지 판단하는 기준</h2>\n<div class="card scroll">\n  <table>\n    <thead><tr><th style="text-align:left">무엇</th><th>허용</th>\n      <th style="text-align:left">넘기면</th><th style="text-align:left">코드 자리</th></tr></thead>\n    <tbody>'
_SLA_TAIL = '</tbody>\n  </table>\n  <div class="cap">\n    <b>허용일을 넘겼다고 값이 틀린 것은 아닙니다</b> — 그 값으로 <b>무엇을 말할 수 있는지</b>가\n    달라진다는 뜻입니다. 화면 곳곳의 「며칠째」는 이 표와 같이 읽어야 뜻이 생깁니다.<br>\n    이 표의 숫자는 <code>sla.json</code> 한 곳에 있고 <b>코드 상수와 다르면 검증이 깨집니다</b>\n    (독립 검증 ⑱). 정책은 한 곳에 두되 판정 구현은 여러 곳에 남깁니다 —\n    구현까지 합치면 검사가 자기 자신을 대조하게 되기 때문입니다.<br>\n    <b style="color:var(--s2)">이 표를 만들면서 세 번째 사본이 드러났습니다</b> —\n    워크북 재검토 90일이 <code>extract_manifest.py</code>와\n    <code>s9i_rebuild_queue.py</code> 두 곳에 따로 선언돼 있었습니다.\n  </div>\n</div>'
_sla_rows = []
for _i in json.load(open('/home/claude/sla.json', encoding='utf-8'))['항목']:
    _locs = [_i['코드']] + (_i.get('같은_값을_쓰는_곳') or [])
    _sla_rows.append(
        '<tr><td style="text-align:left"><b>' + _i['이름'] + '</b></td>'
        '<td class="num">' + str(_i['허용일']) + (_i.get('단위') or '일') + '</td>'
        '<td style="text-align:left" class="why">' + _i['넘기면'] + '</td>'
        '<td style="text-align:left" class="why">'
        + ' · '.join('<code>' + l['파일'] + '</code>의 ' + l['상수'] for l in _locs)
        + '</td></tr>')
QUEUE_HTML = QUEUE_HTML.replace(
    '__SLATABLE__', _SLA_HEAD + ''.join(_sla_rows) + _SLA_TAIL)

# 데이터 확보 큐 타일 (2026-09-07 신설) — 9v층 산출물을 그대로 읽는다.
# ★ 왜 화면에 세우나: 「무엇을 구하면 무엇이 풀리는가」가 네 파일(unscored_reasons ·
#   workbook_exclusions · run_shrink_reasons · constraints_ledger)에 흩어져 있어서,
#   같은 날 PLTR 공시일 5건을 실제로 구하기 전까지 그 사실이 JSON 안에만 있었다.
#   구했더니 PLTR이 7.6으로 채점 복귀했다 — 대기열로 세울 값어치가 있는 일이다.
#   이 타일은 새 판단을 만들지 않는다. 사람이 이미 적어 둔 조건의 개수와 최장 경과일만 센다.
_dq_path = '/home/claude/pipeline/out/data_queue.json'
_dq = json.load(open(_dq_path, encoding='utf-8')) if os.path.exists(_dq_path) else None
if _dq:
    _dq_n = _dq.get('건수', 0)
    _dq_ages = [i['경과일'] for i in _dq.get('항목', []) if i.get('경과일') is not None]
    _dq_old = max(_dq_ages) if _dq_ages else None
    _dq_val = f"대기 {_dq_n}건"
    _dq_color = 'var(--good)' if _dq_n == 0 else (
        'var(--warning)' if (_dq_old or 0) < 30 else 'var(--serious)')
    _dq_note = ' · '.join(f"{k} {v}" for k, v in _dq.get('종류별', {}).items())
    if _dq_old is not None:
        _dq_note += f" · 최장 {_dq_old}일째"
    _dq_note += (' — 전부 「무엇을 구하면 풀리는지」가 적혀 있는 항목입니다. '
                 '구해서 원천에서 지우면 이 큐에서도 그날로 빠지고 '
                 'data_queue_resolved.csv에 기록만 남습니다.')
    if _dq.get('이번회차_해제'):
        _dq_note += f" 이번 회차에 {_dq['이번회차_해제']}건 풀렸습니다."
else:
    _dq_val, _dq_color = '점검 전', 'var(--text-muted)'
    _dq_note = '9v층이 아직 안 돌았다 — python3 s9v_data_queue.py'
QUEUE_HTML = (QUEUE_HTML
    .replace('__DQVAL__', _dq_val).replace('__DQNOTE__', _dq_note)
    .replace('__DQCOLOR__', _dq_color))

# 재채점 진폭 타일 (2026-09-07 신설) — 9w층 산출물을 그대로 읽는다.
# ★ 왜 필요한가: 이 대시보드가 세는 숫자는 전부 「만드는 과정이 옳은가」다.
#   「판정이 맞았는가」를 재는 것은 prediction_accuracy.csv 하나인데, 채점 후
#   90거래일이 지나야 첫 줄이 생긴다(가장 오래된 채점 기준으로 2027년 1월).
#   그때까지 볼 수 있는 대체 지표가 **같은 종목을 다시 채점했을 때의 점수 이동폭**이다.
# ★ 색을 위험도로 칠하지 않는다. 진폭이 큰 것이 나쁜지(루브릭 불안정) 좋은지
#   (잘못을 바로잡음) 이 층은 판정하지 않는다 — PLTR 9.0→7.6은 좋은 쪽이었다.
_sh_path = '/home/claude/pipeline/out/score_history_latest.json'
_sh = json.load(open(_sh_path, encoding='utf-8')) if os.path.exists(_sh_path) else None
if _sh and _sh.get('누적'):
    _cum = _sh['누적']
    _sh_val = f"중앙값 {_cum['중앙값']}"
    _sh_note = (f"점수 변경 {_cum['건수']}건 · {_cum['종목수']}종목 · 최대 {_cum['최대']} — "
                '같은 종목을 다시 채점했을 때 점수가 움직인 폭입니다. '
                '<b>큰 진폭이 곧 나쁜 것은 아닙니다</b> — 잘못 잰 값을 바로잡아도 커집니다. '
                '판정이 실제로 맞았는지는 채점 90거래일 뒤 「예측정확도」가 답합니다.')
elif _sh:
    _sh_val = '표본 없음'
    _sh_note = ('아직 재채점으로 점수가 바뀐 기록이 없습니다. '
                '<b>흔들린 적이 없는 것이 아니라 아직 다시 채점하지 않은 것</b>입니다 — '
                '이 값을 「루브릭이 안정적이다」로 읽으면 안 됩니다.')
else:
    _sh_val, _sh_note = '점검 전', '9w층이 아직 안 돌았다 — python3 s9w_score_history.py'
_sh_color = 'var(--text-secondary)'
QUEUE_HTML = (QUEUE_HTML
    .replace('__SHVAL__', _sh_val).replace('__SHNOTE__', _sh_note)
    .replace('__SHCOLOR__', _sh_color))

# 예측정확도 누적 타일 (2026-09-10 신설) — 9e층 prediction_history_multi.json.
# ★ 정답/오답을 판정하지 않는다(같은 원칙이 s9e_snapshot_signal.py의 _multi_history()에도
#   적혀 있다) — 검증 이력이 2건 이상 쌓인 종목의 원시 이력을 사람이 직접 훑어보라고
#   나열만 한다. "3연속 틀림" 같은 자동 경보를 만들려면 판정 카테고리별 "맞은 걸로 칠
#   수익률 범위"라는 새 루브릭이 필요한데, 그건 새 판단을 만드는 것이라 여기서 안 한다.
_ph_path = '/home/claude/pipeline/out/prediction_history_multi.json'
_ph = json.load(open(_ph_path, encoding='utf-8')) if os.path.exists(_ph_path) else None
if _ph:
    _ph_val = f"{len(_ph)}종목"
    _ph_lines = []
    for _t in sorted(_ph)[:5]:
        _hist = ' → '.join(f"{h['verdict']} {h['realized_return_pct']}%" for h in _ph[_t])
        _ph_lines.append(f"{_t}: {_hist}")
    _ph_note = ('검증 이력이 2건 이상 쌓인 종목입니다(정답 판정 없음 — 그대로 나열만). '
                + ' · '.join(_ph_lines) + ('' if len(_ph) <= 5 else f" 외 {len(_ph)-5}종목"))
elif _ph == {}:
    _ph_val = '아직 없음'
    _ph_note = ('채점 후 90거래일이 지나야 검증 1건이 쌓이고, 같은 종목이 두 번째로 검증돼야 '
                '여기 뜹니다. <b>이력이 없는 것이 정상입니다</b> — 가장 이른 시점은 2027년 1월경.')
else:
    _ph_val, _ph_note = '점검 전', '9e층이 아직 안 돌았다 — python3 s9e_snapshot_signal.py'
_ph_color = 'var(--text-secondary)'
QUEUE_HTML = (QUEUE_HTML
    .replace('__PHVAL__', _ph_val).replace('__PHNOTE__', _ph_note)
    .replace('__PHCOLOR__', _ph_color))

# 판정 성과표 타일 (2026-09-11 신설) — 9aj층 judgment_scorecard.json.
# ★ 사람 판정에 팩터와 같은 검증 잣대(EW 기준선 대비 초과·코호트·독립표본)를 붙인 층. 만기 전에는
#   "만기 0건"이 정상이고, 만기 뒤에도 독립 표본이 문턱 미만이면 "검정불가"가 정직한 결론이다 —
#   타일은 그걸 그대로 적는다. 유의성을 주장하지 않는다.
_js_path = '/home/claude/pipeline/out/judgment_scorecard.json'
_js = json.load(open(_js_path, encoding='utf-8')) if os.path.exists(_js_path) else None
if _js:
    _mat = _js.get('matured') or {}
    _hh = str(_js.get('headline_horizon', 63))
    _n63 = _mat.get(_hh, 0)
    if not _n63:
        _js_val = f"만기 0 / {_js.get('n_log', 0)}건"
        _js_note = (f"채점 스냅샷 {_js.get('n_log', 0)}건 중 {_hh}거래일 만기가 아직 없습니다 — <b>0건이 정상</b>"
                    f"(가장 이른 만기 2026-12 초). 기준선은 유니버스 동일가중(EW), 참고 SPY"
                    f"{' (미수집)' if not _js.get('bench') else ''}. 만기가 오면 판정별 초과수익·적중률·독립표본을 여기 적습니다.")
    else:
        _bv = ((_js.get('cohorts') or {}).get(_hh) or {}).get('by_verdict') or {}
        _sp = ((_js.get('cohorts') or {}).get(_hh) or {}).get('verdict_spread')
        _parts = [f"{k}: {v['mean_ex_ew']*100:+.1f}%p (n{v['n']}/독립{v['n_indep']}{'' if v['testable'] else '·검정불가'})"
                  for k, v in _bv.items()]
        _js_val = f"만기 {_n63} / {_js.get('n_log', 0)}건"
        _js_note = (f"{_hh}거래일 · EW 대비 초과수익 코호트: " + ' · '.join(_parts)
                    + (f" · 스프레드(상위−하위) {_sp['spread']*100:+.1f}%p{'' if _sp['testable'] else ' (검정불가)'}" if _sp else '')
                    + " — 유의성을 주장하지 않습니다.")
else:
    _js_val, _js_note = '점검 전', '9aj층이 아직 안 돌았다 — python3 s9aj_judgment_scorecard.py'
_js_color = 'var(--text-secondary)'
QUEUE_HTML = (QUEUE_HTML
    .replace('__JSVAL__', _js_val).replace('__JSNOTE__', _js_note)
    .replace('__JSCOLOR__', _js_color))

# 채점 신선도 타일 (2026-09-07 저녁 신설) — 9w층 산출물.
# ★ 워크북에는 90/180일 만료가 있는데 판정점수에는 만료 개념이 아예 없었다.
#   1차 신호는 날짜가 아니라 **채점 이후 새 분기를 공시했는가**(패널 known_date에서 유도).
_jf = (_sh or {}).get('신선도') or {}
if _jf:
    _rev_n, _exp_n = len(_jf.get('재검토후보') or []), len(_jf.get('만료임박') or [])
    _jf_val = ('전부 신선' if not (_rev_n + _exp_n)
               else f"재검토 {_rev_n} · 만료임박 {_exp_n}")
    _jf_color = ('var(--good)' if not (_rev_n + _exp_n)
                 else 'var(--critical)' if _exp_n else 'var(--warning)')
    _det = _jf.get('상세') or {}
    _jf_note = (f"재검토 {_jf.get('재검토일')}일 · 만료 {_jf.get('만료일')}일(sla.json) — "
                '<b>날짜보다 앞서는 신호는 「채점 이후 새 분기를 공시했는가」</b>입니다. '
                '공시가 나면 경과일과 무관하게 바로 만료임박으로 뜹니다. '
                '워크북은 목표주가 하나가 낡지만 <b>채점은 판정·건전성·매력도가 그 위에 얹혀</b> 있습니다.')
    if _det:
        _jf_note += ' · ' + ' · '.join(f"{t}: {v['why']}" for t, v in list(_det.items())[:3])
else:
    _jf_val, _jf_color = '점검 전', 'var(--text-muted)'
    _jf_note = '9w층이 아직 안 돌았다 — python3 s9w_score_history.py'
QUEUE_HTML = (QUEUE_HTML
    .replace('__JFVAL__', _jf_val).replace('__JFNOTE__', _jf_note)
    .replace('__JFCOLOR__', _jf_color))

# 루브릭 민감도 타일 (2026-09-07 저녁 신설) — 「이 숫자를 바꾸면 무엇이 얼마나 움직이나」.
# ★ 이 시스템의 판정은 상수 몇 개에 걸려 있는데, 그 값을 바꾸면 몇 종목이 움직이는지
#   한 번도 잰 적이 없었다. 폭만 적는다 — 어느 값이 옳은지는 판정하지 않는다.
import os as _os
_rs_path = '/home/claude/pipeline/out/rubric_sensitivity.json'
if _os.path.exists(_rs_path):
    _rs = json.load(open(_rs_path, encoding='utf-8'))
    _top = max(_rs['항목'], key=lambda r: r['움직임'])
    _flat = [r['이름'] for r in _rs['항목'] if r['움직임'] == 0]
    _rs_val = f"최대 {_top['움직임']}{_top['단위']}"
    _rs_color = 'var(--text-primary)'
    _mi = next((r for r in _rs['항목'] if r['상수'] == 'MIN_ITEMS'), None)
    _mi_txt = ''
    if _mi:
        _up = next((x for x in _mi['결과'] if x['값'] == str(int(_mi['현재']) + 1)), None)
        if _up:
            _mi_txt = (f" · 채점 항목 문턱을 {_mi['현재']}→{int(_mi['현재']) + 1}로 올리면 "
                       f"<b>{_up['차이']:+d}종목</b>")
    _rs_note = (f"가장 크게 움직이는 것: {_top['이름']}{_mi_txt}. "
                '<b>점수를 바꾸지 않습니다</b> — 폭만 적습니다. '
                + (f"지금 데이터에서 안 움직이는 상수 {len(_flat)}종({' · '.join(_flat)})은 "
                   '경계에서 멀다는 뜻이지 죽은 값이라는 뜻이 아닙니다(극단값 탐침으로 확인).'
                   if _flat else ''))
else:
    _rs_val, _rs_color = '점검 전', 'var(--text-muted)'
    _rs_note = '민감도 층이 아직 안 돌았다 — python3 rubric_sensitivity.py'
QUEUE_HTML = (QUEUE_HTML
    .replace('__RSVAL__', _rs_val).replace('__RSNOTE__', _rs_note)
    .replace('__RSCOLOR__', _rs_color))

# 사람이 되돌려 준 것 타일 (2026-09-07 저녁 신설) — 9z층 산출물.
# ★ 「혁신은 새 기술이 아니라 새 습관」. 사람이 손으로 쓰도록 만들어 둔 자리가 둘인데
#   둘 다 파일이 없다 — 이 시스템은 지금까지 한 방향으로만 흘렀다. 재촉하지 않는다.
#   안 적는 것도 선택이다. 다만 그 사실을 화면에 둔다.
_hl_path = '/home/claude/pipeline/out/human_loop.json'
if _os.path.exists(_hl_path):
    _hl = json.load(open(_hl_path, encoding='utf-8'))
    _n = _hl.get('사람이_적은_것', 0)
    _hl_val = f"{_n}건"
    _hl_color = 'var(--text-muted)' if not _n else 'var(--good)'
    _slots = ' · '.join(f"{h['무엇']} {h['상태']}" for h in _hl.get('사람이_쓰는_자리', []))
    _cols = _hl.get('공란열') or {}
    _hl_note = (f"손으로 쓰는 자리: {_slots}. "
                '세션이 대신 적은 것(채점표·보류 사유)은 여기 안 셉니다 — '
                '섞으면 66행 채점표가 사람의 참여처럼 읽힙니다. '
                + (f"<b>공란 {len(_cols)}열의 이유는 서로 다릅니다</b> — "
                   + ' / '.join(f"{c}: {v['왜'] or v['원천상태']}" for c, v in _cols.items())
                   if _cols else '공란 열 없음.'))
else:
    _hl_val, _hl_color = '점검 전', 'var(--text-muted)'
    _hl_note = '9z층이 아직 안 돌았다 — python3 s9z_human_loop.py'
QUEUE_HTML = (QUEUE_HTML
    .replace('__HLVAL__', _hl_val).replace('__HLNOTE__', _hl_note)
    .replace('__HLCOLOR__', _hl_color))

# 재현성 타일 (2026-09-08 신설) — reproducibility_test.py 산출물.
# ★ 파일은 2026-08-말부터 있었는데(재현 가능성 검사 자체는 예전에 만듦) 대시보드
#   어디에도 이 결과가 안 떴다 — 검사는 돌지만 사람이 볼 자리가 없었다.
#   퀀트 탭(백테스트·IC)은 「결과가 결정적인가」를 전제로 깔고 있는데, 그 전제를
#   실제로 확인한 결과가 이거다. 상태를 안 쌓는 층만 두 번 돌려 산출물을 비교한다.
_rp_path = '/home/claude/pipeline/out/reproducibility.json'
if _os.path.exists(_rp_path):
    _rp = json.load(open(_rp_path, encoding='utf-8'))
    _rp_diff = _rp.get('달라진_파일') or []
    _rp_shaky = _rp.get('흔들_수_있는_호출') or []
    _rp_n = _rp.get('대조_파일수', 0)
    _rp_layers = len(_rp.get('대상층') or {})
    if _rp_diff:
        _rp_val = f"⚠ {len(_rp_diff)}개 달라짐"
        _rp_color = 'var(--critical)'
    else:
        _rp_val = f"{_rp_n}개 파일 동일"
        _rp_color = 'var(--good)'
    _rp_note = (f"{_rp_layers}개 층(상태를 안 쌓는 것만) 연속 두 번 실행 · "
                f"같은 입력이면 같은 산출물이 나오는지 대조 — "
                + (f"<b>{' · '.join(_rp_diff)}가 두 번째 실행에서 달라졌습니다.</b>"
                   if _rp_diff else '전부 바이트 단위로 동일했습니다.')
                + (f" · 흔들릴 수 있는 호출 {len(_rp_shaky)}건 별도 표시" if _rp_shaky else ''))
else:
    _rp_val, _rp_color = '점검 전', 'var(--text-muted)'
    _rp_note = '재현 가능성 검사가 아직 안 돌았다 — python3 reproducibility_test.py'
QUEUE_HTML = (QUEUE_HTML
    .replace('__RPVAL__', _rp_val).replace('__RPNOTE__', _rp_note)
    .replace('__RPCOLOR__', _rp_color))

# 레포 동기화 타일 (2026-09-08 신설, Phase 1-A) — repo_sync_state.json.
# ★ 다른 타일과 다르게 이 파일은 파이프라인 층이 자동으로 만들지 않는다. Cowork 세션이
#   device-bridge로 실제 동기화를 시도할 때마다 손으로 갱신한다. 그리고 이 세션은 GitHub
#   fetch 권한이 없어(git fetch 실패 확인) 원격 상태를 절대 검증 못 한다 — 그래서 이 타일은
#   "레포에 실제로 반영됐다"라고 절대 주장하지 않고, "세션이 마지막으로 뭘 했다고 보고했는가"만
#   보여준다. 커밋·push 확인은 항상 GitHub에서 사람이 직접.
_rsy_path = '/home/claude/repo_sync_state.json'
if _os.path.exists(_rsy_path):
    _rsy = json.load(open(_rsy_path, encoding='utf-8'))
    _rsy_a = _rsy.get('최근_시도') or {}
    _rsy_date = _rsy_a.get('일시', '—')
    _rsy_xfer = _rsy_a.get('device_bridge_전송', '')
    _rsy_commit = _rsy_a.get('git_add_commit', '')
    _rsy_push = _rsy_a.get('git_push', '')
    _rsy_xfer_ok = _rsy_xfer.startswith('완료')
    _rsy_commit_ok = _rsy_commit.startswith('완료')
    if _rsy_xfer_ok and _rsy_commit_ok:
        _rsy_val = f"{_rsy_date} 전송+커밋"
        _rsy_color = 'var(--good)'
    elif _rsy_xfer_ok:
        _rsy_val = f"{_rsy_date} 전송만"
        _rsy_color = 'var(--warning)'
    else:
        _rsy_val = f"{_rsy_date} 미완료"
        _rsy_color = 'var(--critical)'
    _rsy_note = (f"파일 전송: {_rsy_xfer or '기록 없음'} · 커밋: {_rsy_commit or '기록 없음'} · "
                 f"push: {_rsy_push or '기록 없음'} — "
                 "<b>이 세션은 GitHub fetch 권한이 없어 원격 상태를 검증할 수 없다. "
                 "실제 반영 여부는 항상 github.com에서 직접 확인.</b>")
else:
    _rsy_val, _rsy_color = '점검 전', 'var(--text-muted)'
    _rsy_note = '아직 동기화를 시도한 기록이 없다'
QUEUE_HTML = (QUEUE_HTML
    .replace('__RSYVAL__', _rsy_val).replace('__RSYNOTE__', _rsy_note)
    .replace('__RSYCOLOR__', _rsy_color))

# 코덱스 코드감사 타일 (2026-09-09 신설, 2026-09-09 개정 — Codex 본인의 설계 검토 피드백
# 반영: 날짜 기반 신선도 → 스냅샷 해시 일치, 스키마·타입·enum 검사, 4상태) — codex_audit_state.json.
# ★ 호출 계층 구분: 이 타일을 만드는 **Cowork 생성 세션**은 Codex를 실행할 권한이 없다(확인:
#   which codex·codex --version·env|grep openai·pip show openai 전부 없음). 실제 감사는
#   **사용자의 승인형 Codex 실행 세션**(git push를 계속 실행해 온 그 Windows Codex CLI)이
#   build_codex_handoff.py가 만든 번들을 받아 돌리고, 그 결과를 사용자가 Cowork 세션에
#   보고해야만 이 파일이 갱신된다. 그래서 이 타일도 "코덱스가 실제로 뭐라고 했는가"가
#   아니라 "사용자가 그렇게 보고했는가"만 보여준다.
_cx_path = '/home/claude/codex_audit_state.json'
if _os.path.exists(_cx_path):
    _cx = json.load(open(_cx_path, encoding='utf-8'))
    # ★ 2026-09-09 코덱스 재감사 warning 수정 (원칙 8) — 예전엔 여기서 필수 키의 존재와
    #   발견사항의 severity/file/설명 타입만 직접 확인하고, schema_version·request_id·
    #   generated_at·model·prompt_version의 타입이나 input_sha256이 진짜 dict인지,
    #   발견사항의 정수 line 필드, 종합판정 enum까지는 안 봤다. 그 결과 예를 들어
    #   종합판정이 오타난 값이어도(원칙_준수도 위반_발견도 아님) "최신 · 경고 0건"처럼
    #   정상처럼 보이는 화면을 만들 수 있었다. verify_pipeline.py도 같은 항목을 각자
    #   다시 검사하고 있었는데(같은 감사가 두 곳 다에서 지적함), 여기서 drift가 나던
    #   자리라 codex_snapshot_lib.validate_envelope() 하나로 합친다.
    from codex_snapshot_lib import validate_envelope as _cx_validate
    _cx_v = _cx_validate(_cx)   # 전부(필수 키·스칼라 타입·input_sha256·result 키·enum·line)
    _cx_result = _cx.get('result') or {}
    _cx_findings = _cx_result.get('발견사항')
    from codex_snapshot_lib import compute_snapshot as _cx_compute_snapshot
    _cx_now_snapshot, _ = _cx_compute_snapshot()
    _cx_fresh = _cx.get('source_snapshot') == _cx_now_snapshot
    _cx_date = (_cx.get('generated_at') or '—')[:10]
    _cx_critical = sum(1 for f in (_cx_findings or []) if f.get('severity') == 'critical')

    if not _cx_v['ok']:
        _cx_val, _cx_color = '결과 형식 오류', 'var(--critical)'
        _cx_note = ("codex_audit_state.json이 기대한 envelope 스키마(필수 키·타입·enum·"
                     "line 필드·종합판정 enum)를 지키지 않는다 — 값을 억지로 해석하지 않고 "
                     "형식 오류로만 표시한다. 요청문.md의 스키마와 대조해 다시 저장 필요.")
    elif not _cx_fresh:
        _cx_val, _cx_color = f"{_cx_date} 코드 변경으로 만료", 'var(--warning)'
        _cx_note = (f"감사 당시 source_snapshot이 지금 코드와 다르다 — 그 뒤로 코드가 바뀌었다는 "
                    "뜻(날짜와 무관한 판정). python3 build_codex_handoff.py로 재감사 번들 생성 필요. "
                    "<b>Cowork 세션은 Codex를 실행할 수 없다 — 사용자가 보고한 결과다.</b>")
    elif _cx_result.get('종합판정') == '원칙_준수' and not _cx_findings:
        _cx_val, _cx_color = f"{_cx_date} 최신 · 준수", 'var(--good)'
        _cx_note = (f"대상 {len(_cx_result.get('대상_파일') or [])}개 파일, 발견사항 없음 · "
                    "<b>Cowork 세션은 Codex를 실행할 수 없다 — 사용자가 보고한 결과다.</b>")
    else:
        _cx_val, _cx_color = (f"{_cx_date} 최신 · 위반 {_cx_critical}건" if _cx_critical else
                              f"{_cx_date} 최신 · 경고 {len(_cx_findings)}건",
                              'var(--critical)' if _cx_critical else 'var(--warning)')
        _cx_note = (f"대상 {len(_cx_result.get('대상_파일') or [])}개 파일 · "
                    # ★ 2026-09-10: "description" 관대 허용은 라운드4 재감사가 원칙 8 위반으로
                    #   지적해 되돌렸다(codex_snapshot_lib.py 주석 참고) — "설명" 키만 엄격히 읽는다.
                    + (' / '.join(f"{f.get('severity','?')}: {f.get('file','?')} — {f.get('설명','')}"
                                  for f in _cx_findings[:3]) or '발견사항 없음')
                    + " — <b>Cowork 세션은 Codex를 실행할 수 없다 — 사용자가 보고한 결과다.</b>")
else:
    _cx_val, _cx_color = '점검 전', 'var(--text-muted)'
    _cx_note = ('아직 코덱스 코드 감사가 없다 — python3 build_codex_handoff.py로 번들을 만들고 '
                '사용자 Codex 실행 세션에서 돌린 뒤 결과를 보고')
QUEUE_HTML = (QUEUE_HTML
    .replace('__CXVAL__', _cx_val).replace('__CXNOTE__', _cx_note)
    .replace('__CXCOLOR__', _cx_color))

# 골든 질문 타일 (2026-09-07 저녁 신설) — 9ab층 산출물.
# ★ 사람이 실제로 물은 질문과 그 답이 나오는 자리를 고정한다. 답은 고정하지 않는다 —
#   매번 그 자리에서 다시 계산한다. 답을 박아 두면 그 순간부터 낡는다.
_gq_path = '/home/claude/pipeline/out/golden_questions.json'
if _os.path.exists(_gq_path):
    _gq = json.load(open(_gq_path, encoding='utf-8'))
    _qs = _gq.get('질문') or []
    _gq_val = f"{len(_qs)}개"
    _gq_color = 'var(--text-primary)'
    _top = next((q for q in _qs if q['id'] == 'remaining'), None)
    _gq_note = ((f"<b>남은 태스크가 없을까?</b> → {_top['지금_답']}<br>" if _top else '')
                + '나머지 질문: '
                + ' · '.join(q['질문'] for q in _qs if q['id'] != 'remaining')
                + '. 답은 매번 자리에서 다시 계산합니다 — 박아 두면 그 순간부터 낡습니다.')
else:
    _gq_val, _gq_color = '점검 전', 'var(--text-muted)'
    _gq_note = '9ab층이 아직 안 돌았다 — python3 s9ab_golden_questions.py'
QUEUE_HTML = (QUEUE_HTML
    .replace('__GQVAL__', _gq_val).replace('__GQNOTE__', _gq_note)
    .replace('__GQCOLOR__', _gq_color))

# 시세 신선도 타일 (2026-09-06 신설) — 「현재가여력」의 **분모가 며칠 묵었는가**를 화면에 세운다.
# ★ 왜 필요한가: 워크북이 언제 기준인지는 「밸류신선도」로 보이게 만들었는데, 정작 여력의
#   분모(최신 종가)가 며칠 된 값인지는 셀 안에만 있고 한눈에 보이는 자리가 없었다. 수집이
#   예약작업에서 세션으로 내려온 뒤로는 **사람이 "지금 받아야 하나"를 판단해야 하므로**
#   그 신호가 화면에 있어야 한다. 값을 지어내지 않고 prices_latest.csv를 그대로 센다.
_pl_path = '/home/claude/pipeline/out/prices_latest.csv'
if os.path.exists(_pl_path):
    import datetime as _pdt
    _pl_rows = list(csv.DictReader(open(_pl_path, encoding='utf-8-sig')))
    _pl_ages = sorted((_pdt.date.today() - _pdt.date.fromisoformat(r['date'])).days for r in _pl_rows)
    _px_med = _pl_ages[len(_pl_ages) // 2]
    _px_age = f"중앙값 {_px_med}일"
    # ★ 색 기준을 여기서 정하지 않는다 — sla.json의 허용일(price_stale)을 쓴다.
    #   전에는 2일/6일이 이 줄에 박혀 있었고, 실제 정책(7일)과 미묘하게 달랐다.
    _px_lim = _sla_days('price_stale', 7)
    _px_over = sum(1 for a in _pl_ages if a > _px_lim)
    _px_color = ('var(--good)' if _px_med <= _px_lim // 3 else
                 'var(--warning)' if _px_med <= _px_lim else 'var(--critical)')
    _px_note = (f"{len(_pl_rows)}종목 · 최소 {_pl_ages[0]}일 · 최대 {_pl_ages[-1]}일 · "
                f"<b>허용 {_px_lim}일</b>(sla.json) · 넘긴 종목 {_px_over}개 — "
                f"넘기면 그 종목은 기준일에 「없던 종목」이 되어 z·모멘텀에서 통째로 빠집니다. "
                f"수집은 세션에서 한다: python3 av_collect.py --plan --budget 15")
else:
    _px_age, _px_color = '없음', 'var(--text-muted)'
    _px_note = 'prices_latest.csv가 없다 — 파이프라인 1층을 아직 안 돌렸다는 뜻'
QUEUE_HTML = (QUEUE_HTML
    .replace('__PXAGE__', _px_age).replace('__PXNOTE__', _px_note)
    .replace('__PXCOLOR__', _px_color))

# 판정·가이드 분리 / 틀렸던 것 타일 (2026-09-06 신설)
# ★ 왜 이 둘이 「데이터 검수」 탭에 있어야 하나: 이 탭은 "신호를 의심할 때 보는 곳"이다.
#   의심의 첫 질문은 「이 숫자가 어디서 왔나」이고, 두 번째는 「전에 틀린 적은 없나」다.
#   앞의 답이 9k층(가이드가 판정에 안 샜다), 뒤의 답이 9l층(틀렸던 것과 그것을 막는 검사)이다.
#   값은 그 층들이 남긴 파일을 그대로 읽는다 — 여기서 다시 계산하지 않는다.
_db_path = '/home/claude/pipeline/out/decision_boundary.json'
if os.path.exists(_db_path):
    _db = json.load(open(_db_path, encoding='utf-8'))
    _nH, _nR, _nG = (len(_db['roles'][k]) for k in 'HRG')
    _leaks = len(_db['leaks'])
    _db_val = '샌 열 없음' if not _leaks else f'{_leaks}열 샘'
    _db_color = 'var(--good)' if not _leaks else 'var(--critical)'
    _untested = _db.get('guide_cols_untested_empty') or []
    _db_note = (f"가이드 {_nG}열을 비워도 사람 판단 {_nH}열·규칙 {_nR}열이 그대로다"
                + (f" · 다만 {len(_untested)}열은 값이 비어 있어 아직 검사가 못 닿는다"
                   if _untested else ""))
else:
    _db_val, _db_color = '미검사', 'var(--text-muted)'
    _db_note = '9k층을 아직 안 돌렸다'
_lg_path = '/home/claude/pipeline/out/ledgers.json'
if os.path.exists(_lg_path):
    _lg = json.load(open(_lg_path, encoding='utf-8'))
    _g, _tot = _lg['defects']['guarded'], _lg['defects']['total']
    _un = _lg['defects']['unguarded']
    _df_val = f"{_g} / {_tot}"
    _df_color = 'var(--good)' if not _un else 'var(--warning)'
    _df_note = (f"실제로 틀렸던 {_tot}건 중 지금 검사가 막는 것이 {_g}건"
                + (f" · 아직 안 막힌 것: {', '.join(_un)}" if _un else " · 전부 막힘"))
    # ★ 2026-09-07 신설 — 「이게 내일 없어지면 무엇이 멈추나」.
    #   제약 대장의 재검토조건은 **좋아지는 쪽**만 묻는다(언제 이 제약이 풀리나).
    #   나빠지는 쪽을 묻는 칸이 없어서, 하루 사이에 네 개가 터지고 나서야 알았다.
    #   이 타일은 그중 **대안이 아예 없는 것**의 수를 띄운다. 0이 목표가 아니다 —
    #   0으로 만들 수 없는 의존도 있다. 목표는 그 수가 화면에 **보이는** 것이다.
    _na = _lg['constraints'].get('no_alt', [])
    _titles = {c['id']: c['제목'] for c in _lg['constraints']['items']}
    _nav_val = f"{len(_na)} / {_lg['constraints']['fixed']}"
    _nav_color = 'var(--good)' if not _na else 'var(--warning)'
    _nav_note = (f"바꿀 수 없는 의존 {_lg['constraints']['fixed']}개 중 "
                 + (f"대안이 아예 없는 것 {len(_na)}개: "
                    + ' · '.join(_titles.get(i, i) for i in _na)
                    + " — 이게 막히면 그 검사·기능이 통째로 멈춘다. 다만 조용히는 아니다."
                    if _na else "전부 대안이 이름으로 적혀 있다"))
else:
    _df_val, _df_color, _df_note = '미검사', 'var(--text-muted)', '9l층을 아직 안 돌렸다'
    _nav_val, _nav_color, _nav_note = '미검사', 'var(--text-muted)', '9l층을 아직 안 돌렸다'
QUEUE_HTML = (QUEUE_HTML
    .replace('__DBVAL__', _db_val).replace('__DBNOTE__', _db_note)
    .replace('__DBCOLOR__', _db_color)
    .replace('__DFVAL__', _df_val).replace('__DFNOTE__', _df_note)
    .replace('__DFCOLOR__', _df_color)
    .replace('__NAVVAL__', _nav_val).replace('__NAVNOTE__', _nav_note)
    .replace('__NAVCOLOR__', _nav_color))

QUEUE_HTML = (QUEUE_HTML
    .replace('__VOLQ3__', f"{OPS['vol_q3']:.1f}")
    .replace('__VOLTIE__', ' · '.join(OPS['vol_tie']) or '없음')
    .replace('__ALTCUT__', ' · '.join(OPS['altcut'])))

import csv as _csv
UNI = list(_csv.DictReader(open('/home/claude/pipeline/out/universe.csv', encoding='utf-8-sig')))
UMETA = json.load(open('/home/claude/pipeline/out/universe_meta.json', encoding='utf-8'))
_VALL = list(_csv.DictReader(open('/home/claude/pipeline/out/vintage.csv', encoding='utf-8-sig')))
VINT = [r for r in _VALL if r['kind']]
_keys = {(r['ticker'], r['concept'], r['period_end']) for r in VINT}
VINTALL = [r for r in _VALL if (r['ticker'], r['concept'], r['period_end']) in _keys]
VMETA = json.load(open('/home/claude/pipeline/out/vintage_meta.json', encoding='utf-8'))
COST = list(_csv.DictReader(open('/home/claude/pipeline/out/costs.csv', encoding='utf-8-sig')))
CMETA = json.load(open('/home/claude/pipeline/out/costs_meta.json', encoding='utf-8'))
COVJ = json.load(open('/home/claude/pipeline/out/coverage.json', encoding='utf-8'))
_obs = sorted(int(r['px_obs']) for r in UNI if int(r['px_obs']) > 0)
QUEUE_HTML = (QUEUE_HTML
    .replace('__NUNI__', str(len(UNI)))
    .replace('__FIRSTW__', UMETA['first_watch'])
    .replace('__KNOWN__', str(COVJ['known_pct']))
    .replace('__LAGMED__', '36')
    .replace('__MEDOBS__', str(_obs[len(_obs)//2]))
    .replace('__NREST__', str(VMETA['restatements']))
    .replace('__NSOFT__', str(VMETA['soft_diffs']))
    .replace('__GAPDAYS__', str(UMETA['price_gap_days'])))

# ★ 2026-09-08 — 섹션 1·3과 하단 「남은 것」 상자가 30종목 시절(2026-08-29) 문구로 얼어붙어
#   있었다. universe_meta.json의 survivorship·px_obs·no_price를 그대로 옮겨 적게 바꾼다 —
#   손으로 다시 세지 않으므로 유니버스가 늘 때마다 이 카드도 같이 움직인다.
_px_earliest = min((r['px_first'] for r in UNI if r['px_first']), default='—')
_px_have = len(_obs)
_px_none = UMETA.get('no_price') or []
_px_none_list = ' · '.join(_px_none) if _px_none else '없음'
_sample_status = ('진행 중' if _obs and _obs[len(_obs)//2] >= 500 and not _px_none
                   else '진행 중' if _obs else '미완')
_ic_meta_path = '/home/claude/pipeline/out/ic_meta.json'
_n_sig_bonf = (json.load(open(_ic_meta_path, encoding='utf-8')).get('n_sig_bonferroni', '—')
               if os.path.exists(_ic_meta_path) else '—')
QUEUE_HTML = (QUEUE_HTML
    .replace('__SURVTXT__', UMETA.get('survivorship', ''))
    .replace('__PXEARLIEST__', _px_earliest)
    .replace('__PXHAVE__', str(_px_have))
    .replace('__PXMED__', str(_obs[len(_obs)//2]) if _obs else '0')
    .replace('__PXMIN__', str(_obs[0]) if _obs else '0')
    .replace('__PXMAX__', str(_obs[-1]) if _obs else '0')
    .replace('__PXNONE__', str(len(_px_none)))
    .replace('__PXNONELIST__', _px_none_list)
    .replace('__SAMPLESTATUS__', _sample_status)
    .replace('__NSIGBONF__', str(_n_sig_bonf)))

# ★ 추가 섹션은 별도 HTML 파일에서 읽는다.
#   전에 이 블록을 파이썬 문자열 안에서 편집하다 인코딩을 망가뜨렸다(모지바케 751건).
#   파일로 빼면 그 사고가 구조적으로 불가능해진다.
_extra = open('/home/claude/quant_extra.html', encoding='utf-8').read()
# 섹션 7은 「다음에 할 일」 상자 **앞**에 들어가야 한다. 상자는 항상 마지막이다.
_ic = open('/home/claude/quant_ic.html', encoding='utf-8').read()
# ★ 2026-09-07 — 9x층이 만든 채점 근거 표. score5·5b만 갖고 있던 섹션을 42종목으로 넓혔다.
#   파일이 없으면(9x층 미실행) 조용히 건너뛴다 — 파이프라인을 안 깨우기 위해서다.
if os.path.exists('/home/claude/quant_evidence.html'):
    _ic += open('/home/claude/quant_evidence.html', encoding='utf-8').read()
# ★ 9y층 층 의존 지도 — 「코드를 읽어야만 알 수 있던 것」을 표로 옮긴 자리.
if os.path.exists('/home/claude/quant_layergraph.html'):
    _ic += open('/home/claude/quant_layergraph.html', encoding='utf-8').read()
_ic += open('/home/claude/quant_score5.html', encoding='utf-8').read()
_ic += open('/home/claude/quant_score5b.html', encoding='utf-8').read()
_ic += open('/home/claude/quant_hardening.html', encoding='utf-8').read()
_ic += open('/home/claude/quant_sheet.html', encoding='utf-8').read()
_ic += open('/home/claude/quant_price.html', encoding='utf-8').read()
_ic += open('/home/claude/quant_backtest.html', encoding='utf-8').read()
_anchor = '<div class="pend">'
assert _extra.count(_anchor) == 1, '다음 할 일 상자를 찾지 못했다'
_extra = _extra.replace(_anchor, _ic + '\n' + _anchor, 1)
QUEUE_HTML = QUEUE_HTML.replace('</section>\n', _extra + '\n</section>\n')[::1] \
    if False else QUEUE_HTML.rsplit('</section>', 1)[0] + _extra + '\n</section>\n'

anchor2 = '<div class="disc">'
assert html.count(anchor2) == 1
html = html.replace(anchor2, QUEUE_HTML + '\n' + anchor2, 1)

# ─────────────────────────────────────────── 4. 정정: 남아 있던 옛 숫자들
#   20종목 시절 문구가 세 군데 남아 있었다. 25종목으로 늘린 뒤 고치지 않았다.
# ★ 검사 건수를 손으로 적지 않는다. 이 자리에 표식만 남기고,
#   파이프라인이 다 돈 뒤 stamp_checks.py가 **그 회차 실제 로그**에서 채운다.
html = html.replace('검증 81건 전부 통과(NG 0)이며 <b>미해결 9건을',
                    '<span id="chkTally">검사 집계 대기</span>이며 <b>미해결 9건을')
html = html.replace("{center:'20종목', centerSub:'6개 섹터'}",
                    "{center:'25종목', centerSub:'6개 섹터'}")
html = html.replace('<b>20종목 중에서도 최상위권으로 비싸고</b>',
                    '<b>25종목 중에서도 최상위권으로 비싸고</b>')
html = html.replace('<title>통합 포트폴리오 대시보드 — 20종목</title>',
                    '<title>통합 포트폴리오 대시보드 — 30종목</title>')
html = html.replace('<h1>통합 포트폴리오 대시보드 — 25종목</h1>',
                    '<h1>통합 포트폴리오 대시보드 — 30종목</h1>')
html = html.replace(
  '최종 갱신 2026-08-28 · JNJ·MRVL·GLW·COHR·COIN 5종목 편입(티커만으로 SEC 원문 판독) · '
  '재무건전성 등급·가격 모멘텀·애널리스트 여력 3개 축 신설 · 통화 USD (MUFG는 엔화 기준을 USD 환산)',
  '최종 갱신 2026-08-29 · <b>MDT·PTC·AVAV·ATI·QCOM 5종목 편입 → 30종목</b> · '
  '퀀트 기반 4종 신설(유니버스 진입·퇴출 · 공시일 point-in-time · 리스테이트먼트 vintage · 거래비용) · '
  '<b style="color:var(--critical)">신규 4종목은 주가 수집이 승인 대기라 팩터가 비어 있습니다</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산)')
html = html.replace('25종목 인덱스', '30종목 인덱스')
# ★ 섹터 수를 글자로 박지 않는다 — 섹터를 신설하면 그 문구가 바로 거짓이 된다.
#   도넛은 SECTORS 배열에서 그리므로 그 길이를 쓰면 된다.
html = html.replace("{center:'25종목', centerSub:'6개 섹터'}",
                    "{center:'30종목', centerSub:SECTORS.length+'개 섹터'}")

# ─────────────────────────────────────────── 4c. 정정: 30 → 35 → 37종목 + 오늘 갱신
#   9/1에 ETN·LHX·LLY·OKLO·TWST 5종목이 파이프라인에 편입돼 30 → 35종목이 됐는데,
#   위 4번 블록(20→30종목 시절 정정)을 고친 뒤로 <title>·<h1>·인덱스 표제·도넛 라벨을
#   35종목으로 다시 정정하지 않아 화면에 "30종목"이 그대로 남아 있었다.
#   최종 갱신 배너도 08-29에 멈춰 있었다 — 9/1 신규5, 9/2 국내5(B6)·트라이팟·
#   레버리지 참고카드·계보 정정까지 전부 배너 밖이었다.
#   ★ 2026-09-02(추가분) — NRIX·PSNL이 SEC 채점(35→37)에, ABBN·IPSEY·ARQQ가 가격전용
#   (10→13)에 더해져 전체가 45 → 50종목이 됐다. 아래를 다시 한 단계 더 정정한다.
html = html.replace('<title>통합 포트폴리오 대시보드 — 30종목</title>',
                    '<title>통합 포트폴리오 대시보드 — 50종목</title>')
html = html.replace('<h1>통합 포트폴리오 대시보드 — 30종목</h1>',
                    '<h1>통합 포트폴리오 대시보드 — 50종목</h1>')
html = html.replace(
  '최종 갱신 2026-08-29 · <b>MDT·PTC·AVAV·ATI·QCOM 5종목 편입 → 30종목</b> · '
  '퀀트 기반 4종 신설(유니버스 진입·퇴출 · 공시일 point-in-time · 리스테이트먼트 vintage · 거래비용) · '
  '<b style="color:var(--critical)">신규 4종목은 주가 수집이 승인 대기라 팩터가 비어 있습니다</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산)',
  '최종 갱신 2026-09-02 · <b>ETN·LHX·LLY·OKLO·TWST 5종목 편입(9/1) → SEC 채점 35종목</b>, '
  '<b>NRIX·PSNL 2종목 추가 편입(9/2) → SEC 채점 37종목</b> · '
  '국내 주식 5종목(현대오토에버·포스코DX·로보스타·HD한국조선해양·한화에어로스페이스) 가격전용 편입, '
  '바구니 B6(국내) 신설 → 가격전용 10종목, <b>ABBN·IPSEY·ARQQ 3종목 추가 편입(9/2) → '
  '가격전용 13종목 · 전체 50종목 인덱스 표에 통합</b> · '
  '퀀트 탭에 시장 레짐 트라이팟 · 레버리지 ETF 로테이션(참고용, 미계산) · '
  '횡단면 모멘텀 계보도 추가 · 통화 USD (MUFG는 엔화 기준을 USD 환산)')
html = html.replace('30종목 인덱스', '37종목 인덱스')
# ★ 도넛·시뮬레이터는 의도적으로 SEC 채점 37종목만 다룬다(아래 4d 설명 참고) — 표제 전체가
#   50종목으로 바뀐 뒤에도 이 도넛만은 범위를 센터 라벨에 직접 밝혀 오해를 막는다.
html = html.replace("{center:'30종목', centerSub:SECTORS.length+'개 섹터'}",
                    "{center:'37종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}")
# ★ 5번 표를 50종목 통합 표로 바꾼다(구분 열로 SEC 채점/가격전용을 나눈다) — 아래 4d에서
#   따로 만들던 5b번(45종목) 표를 없애고 이 표 하나로 합쳤다(사용자 선택: "5번+5b번 통합").
# ★ 2026-09-03 발견·수정: 바로 위 줄(586)이 이미 '30종목'→'37종목'으로 h2 짧은 형태를 바꿔놓은
#   뒤라, 이 dedicated replace의 old_string이 '35종목'을 찾고 있어 실제로는 한 번도 매치된 적이
#   없었다(무음 실패 — .replace()는 매치 없으면 에러 없이 그냥 원본을 반환한다). 그 결과 h2가
#   괄호 설명 없는 짧은 형태("5. 39종목 인덱스")로 계속 남아 있었고, 이번 세션에도 그 상태 위에
#   629행의 일반 치환이 "44종목 인덱스"로만 다시 덮어써 똑같이 짧은 형태였다(Playwright로 실제
#   렌더 화면을 봐서 발견함). old_string을 실제 상태('37종목')에 맞춰 고쳐 이 줄부터 아래 612·
#   632행까지 체인이 실제로 동작하게 한다 — 같은 실수를 조용히 반복하지 않는다.
html = html.replace('<h2>5. 37종목 인덱스</h2>',
                    '<h2>5. 50종목 인덱스 (SEC 채점 37 + 가격전용 13 — 「구분」 열로 구별)</h2>')
assert '<h2>5. 50종목 인덱스 (SEC 채점 37 + 가격전용 13 — 「구분」 열로 구별)</h2>' in html, \
    'h2 dedicated replace(50종목)가 무음 실패했다 — old_string이 실제 텍스트와 어긋났다'
# ★ 2026-09-03 — OII·CRCL이 SEC 채점(37→39)에, 5801·6268·6674(일본, 관심종목)가 가격전용
#   (13→16)에 더해져 전체가 50 → 55종목이 됐다. 위 블록들을 다시 한 단계 정정한다 —
#   같은 실수(정정을 누락해 화면에 옛 숫자가 남는 것)를 반복하지 않는다.
html = html.replace('<title>통합 포트폴리오 대시보드 — 50종목</title>',
                    '<title>통합 포트폴리오 대시보드 — 55종목</title>')
html = html.replace('<h1>통합 포트폴리오 대시보드 — 50종목</h1>',
                    '<h1>통합 포트폴리오 대시보드 — 55종목</h1>')
html = html.replace(
  '최종 갱신 2026-09-02 · <b>ETN·LHX·LLY·OKLO·TWST 5종목 편입(9/1) → SEC 채점 35종목</b>, '
  '<b>NRIX·PSNL 2종목 추가 편입(9/2) → SEC 채점 37종목</b> · '
  '국내 주식 5종목(현대오토에버·포스코DX·로보스타·HD한국조선해양·한화에어로스페이스) 가격전용 편입, '
  '바구니 B6(국내) 신설 → 가격전용 10종목, <b>ABBN·IPSEY·ARQQ 3종목 추가 편입(9/2) → '
  '가격전용 13종목 · 전체 50종목 인덱스 표에 통합</b> · '
  '퀀트 탭에 시장 레짐 트라이팟 · 레버리지 ETF 로테이션(참고용, 미계산) · '
  '횡단면 모멘텀 계보도 추가 · 통화 USD (MUFG는 엔화 기준을 USD 환산)',
  '최종 갱신 2026-09-03 · <b>OII·CRCL 2종목 정식채점 편입 → SEC 채점 39종목</b>, '
  '<b>5801·6268·6674(일본 3종목) 관심종목 편입 → 가격전용 16종목 · 전체 55종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)')
html = html.replace('37종목 인덱스', '39종목 인덱스')
html = html.replace("{center:'37종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}",
                    "{center:'39종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}")
html = html.replace('<h2>5. 50종목 인덱스 (SEC 채점 37 + 가격전용 13 — 「구분」 열로 구별)</h2>',
                    '<h2>5. 55종목 인덱스 (SEC 채점 39 + 가격전용 16 — 「구분」 열로 구별)</h2>')
assert '<h2>5. 55종목 인덱스 (SEC 채점 39 + 가격전용 16 — 「구분」 열로 구별)</h2>' in html, \
    'h2 dedicated replace(55종목)가 무음 실패했다 — old_string이 실제 텍스트와 어긋났다'

# ★ 2026-09-03(같은 날 후속) — 같은 날 OII·CRCL(2종목) 다음에 INSM·AMZN·GOOGL·TSLA·RVMD
#   (신규8, 5종목)도 SEC 채점(39→44)에 더해져 전체가 55 → 60종목이 됐다. 위와 같은 이유로
#   같은 실수를 반복하지 않기 위해 한 단계 더 정정한다.
html = html.replace('<title>통합 포트폴리오 대시보드 — 55종목</title>',
                    '<title>통합 포트폴리오 대시보드 — 60종목</title>')
html = html.replace('<h1>통합 포트폴리오 대시보드 — 55종목</h1>',
                    '<h1>통합 포트폴리오 대시보드 — 60종목</h1>')
html = html.replace(
  '최종 갱신 2026-09-03 · <b>OII·CRCL 2종목 정식채점 편입 → SEC 채점 39종목</b>, '
  '<b>5801·6268·6674(일본 3종목) 관심종목 편입 → 가격전용 16종목 · 전체 55종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)',
  '최종 갱신 2026-09-03 · <b>OII·CRCL 2종목 + INSM·AMZN·GOOGL·TSLA·RVMD 5종목(신규8) '
  '정식채점 편입 → SEC 채점 44종목</b> · 가격전용 16종목(변동 없음) · <b>전체 60종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)')
html = html.replace('39종목 인덱스', '44종목 인덱스')
html = html.replace("{center:'39종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}",
                    "{center:'44종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}")
html = html.replace('<h2>5. 55종목 인덱스 (SEC 채점 39 + 가격전용 16 — 「구분」 열로 구별)</h2>',
                    '<h2>5. 60종목 인덱스 (SEC 채점 44 + 가격전용 16 — 「구분」 열로 구별)</h2>')
assert '<h2>5. 60종목 인덱스 (SEC 채점 44 + 가격전용 16 — 「구분」 열로 구별)</h2>' in html, \
    'h2 dedicated replace(60종목)가 무음 실패했다 — old_string이 실제 텍스트와 어긋났다'

# ★ 2026-09-04 — 신규9(BEAM·TEM·CRWD·RKLB·QBTS·RGTI·JPM 7종목)가 SEC 채점(44→51)에 더해지고,
#   가격전용 관심종목은 ABBN·IPSEY·OXIG 3종목이 개별 심층분석 완료로 빠져(watchlist_researched_
#   manifest.json 참고 — sheet_export.csv 자체 편입은 아니다) 16 → 13종목이 됐다. 전체는
#   60 → 64종목. 위와 같은 이유로 같은 실수를 반복하지 않기 위해 한 단계 더 정정한다.
html = html.replace('<title>통합 포트폴리오 대시보드 — 60종목</title>',
                    '<title>통합 포트폴리오 대시보드 — 64종목</title>')
html = html.replace('<h1>통합 포트폴리오 대시보드 — 60종목</h1>',
                    '<h1>통합 포트폴리오 대시보드 — 64종목</h1>')
html = html.replace(
  '최종 갱신 2026-09-03 · <b>OII·CRCL 2종목 + INSM·AMZN·GOOGL·TSLA·RVMD 5종목(신규8) '
  '정식채점 편입 → SEC 채점 44종목</b> · 가격전용 16종목(변동 없음) · <b>전체 60종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)',
  '최종 갱신 2026-09-04 · <b>BEAM·TEM·CRWD·RKLB·QBTS·RGTI·JPM 7종목(신규9) '
  '정식채점 편입 → SEC 채점 51종목</b> · 가격전용 13종목(ABBN·IPSEY·OXIG 개별 심층분석 전환으로 감소) · '
  '<b>전체 64종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)')
html = html.replace('44종목 인덱스', '51종목 인덱스')
html = html.replace("{center:'44종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}",
                    "{center:'51종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}")
html = html.replace('<h2>5. 60종목 인덱스 (SEC 채점 44 + 가격전용 16 — 「구분」 열로 구별)</h2>',
                    '<h2>5. 64종목 인덱스 (SEC 채점 51 + 가격전용 13 — 「구분」 열로 구별)</h2>')
assert '<h2>5. 64종목 인덱스 (SEC 채점 51 + 가격전용 13 — 「구분」 열로 구별)</h2>' in html, \
    'h2 dedicated replace(64종목)가 무음 실패했다 — old_string이 실제 텍스트와 어긋났다'

# ★ 2026-09-04(같은 날 후속) — ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL(신규10, 8종목)이
#   SEC 채점(51→59)에 더해지고, 삼성중공업(010140)이 가격전용 관심종목에 추가돼(13→14)
#   전체가 64 → 73종목이 됐다. 위와 같은 이유로 같은 실수를 반복하지 않기 위해 한 단계 더 정정한다.
html = html.replace('<title>통합 포트폴리오 대시보드 — 64종목</title>',
                    '<title>통합 포트폴리오 대시보드 — 73종목</title>')
html = html.replace('<h1>통합 포트폴리오 대시보드 — 64종목</h1>',
                    '<h1>통합 포트폴리오 대시보드 — 73종목</h1>')
html = html.replace(
  '최종 갱신 2026-09-04 · <b>BEAM·TEM·CRWD·RKLB·QBTS·RGTI·JPM 7종목(신규9) '
  '정식채점 편입 → SEC 채점 51종목</b> · 가격전용 13종목(ABBN·IPSEY·OXIG 개별 심층분석 전환으로 감소) · '
  '<b>전체 64종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)',
  '최종 갱신 2026-09-04 · <b>ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL 8종목(신규10) '
  '정식채점 편입 → SEC 채점 59종목</b> · 삼성중공업(010140) 관심종목 편입 → 가격전용 14종목 · '
  '<b>전체 73종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)')
html = html.replace('51종목 인덱스', '59종목 인덱스')
html = html.replace("{center:'51종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}",
                    "{center:'59종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}")
html = html.replace('<h2>5. 64종목 인덱스 (SEC 채점 51 + 가격전용 13 — 「구분」 열로 구별)</h2>',
                    '<h2>5. 73종목 인덱스 (SEC 채점 59 + 가격전용 14 — 「구분」 열로 구별)</h2>')
assert '<h2>5. 73종목 인덱스 (SEC 채점 59 + 가격전용 14 — 「구분」 열로 구별)</h2>' in html, \
    'h2 dedicated replace(73종목)가 무음 실패했다 — old_string이 실제 텍스트와 어긋났다'

# ★ 2026-09-05 — 사용자가 investing.com·회사 IR 홈페이지 URL 4개를 채팅으로 직접 제공, WebFetch
#   프로비넌스 제약이 풀려 아지노모토(2802)·하모닉드라이브시스템즈(6324)의 리서치가 완료됐다
#   (둘 다 회사 공식 決算短信 1차 공시 원문 확보, 건전성 5/5항목 산출). 두 종목 다 가격전용
#   관심종목으로 편입 — SEC 채점은 그대로 59, 가격전용만 14 → 16, 전체 73 → 75가 됐다.
html = html.replace('<title>통합 포트폴리오 대시보드 — 73종목</title>',
                    '<title>통합 포트폴리오 대시보드 — 75종목</title>')
html = html.replace('<h1>통합 포트폴리오 대시보드 — 73종목</h1>',
                    '<h1>통합 포트폴리오 대시보드 — 75종목</h1>')
html = html.replace(
  '최종 갱신 2026-09-04 · <b>ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL 8종목(신규10) '
  '정식채점 편입 → SEC 채점 59종목</b> · 삼성중공업(010140) 관심종목 편입 → 가격전용 14종목 · '
  '<b>전체 73종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)',
  '최종 갱신 2026-09-05 · <b>아지노모토(2802)·하모닉드라이브시스템즈(6324) 관심종목 편입 '
  '→ 가격전용 16종목</b>(SEC 채점은 59종목 그대로) · '
  '<b>전체 75종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)')
html = html.replace('<h2>5. 73종목 인덱스 (SEC 채점 59 + 가격전용 14 — 「구분」 열로 구별)</h2>',
                    '<h2>5. 75종목 인덱스 (SEC 채점 59 + 가격전용 16 — 「구분」 열로 구별)</h2>')
assert '<h2>5. 75종목 인덱스 (SEC 채점 59 + 가격전용 16 — 「구분」 열로 구별)</h2>' in html, \
    'h2 dedicated replace(75종목)가 무음 실패했다 — old_string이 실제 텍스트와 어긋났다'

# ★ 2026-09-07 — 신규11 10종목(CCJ·XOM·ENPH·MP·NTSK·SOFI·AVGO·ABT·PATH·TENB) 편입.
#   SEC 채점 유니버스 59 → 69, 가격전용은 16 그대로, 전체 75 → 85.
#   그중 CCJ·SOFI와 (재계산으로 드러난) PLTR 3종목은 **채점 보류**라 인덱스 행은 있고
#   점수·판정 칸만 비어 있다 — 사유는 unscored_reasons.json에 있고 화면 툴팁에도 나간다.
html = html.replace('<title>통합 포트폴리오 대시보드 — 75종목</title>',
                    '<title>통합 포트폴리오 대시보드 — 85종목</title>')
html = html.replace('<h1>통합 포트폴리오 대시보드 — 75종목</h1>',
                    '<h1>통합 포트폴리오 대시보드 — 85종목</h1>')
html = html.replace(
  '최종 갱신 2026-09-05 · <b>아지노모토(2802)·하모닉드라이브시스템즈(6324) 관심종목 편입 '
  '→ 가격전용 16종목</b>(SEC 채점은 59종목 그대로) · '
  '<b>전체 75종목 인덱스 표에 통합</b> · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, 관심종목 중 일본계는 JPY 원표시)',
  '최종 갱신 2026-09-07 · <b>CCJ·XOM·ENPH·MP·NTSK·SOFI·AVGO·ABT·PATH·TENB 10종목(신규11) '
  '편입 → SEC 채점 69종목</b>(가격전용 16종목 그대로) · '
  '<b>전체 85종목 인덱스 표에 통합</b> · '
  '이 중 CCJ·SOFI·PLTR 3종목은 채점 보류(사유 기록) — 점수·판정 칸이 비어 있습니다 · '
  '신규 10종목은 시세 미수집(Alpha Vantage 무료 한도 소진)이라 현재가·밸류에이션이 공란입니다 · '
  '통화 USD (MUFG는 엔화 기준을 USD 환산, CCJ는 CAD 재무제표라 여력 미계산, 관심종목 중 일본계는 JPY 원표시)')
html = html.replace('<h2>5. 75종목 인덱스 (SEC 채점 59 + 가격전용 16 — 「구분」 열로 구별)</h2>',
                    '<h2>5. 85종목 인덱스 (SEC 채점 69 + 가격전용 16 — 「구분」 열로 구별)</h2>')
assert '<h2>5. 85종목 인덱스 (SEC 채점 69 + 가격전용 16 — 「구분」 열로 구별)</h2>' in html, \
    'h2 dedicated replace(85종목)가 무음 실패했다 — old_string이 실제 텍스트와 어긋났다'
html = html.replace('59종목 인덱스', '69종목 인덱스')
html = html.replace("{center:'59종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}",
                    "{center:'69종목', centerSub:'SEC채점 · '+SECTORS.length+'개 섹터'}")

# ─────────────────────────────────────────── 4d. 75종목 데이터 (SEC 채점 59 + 가격전용 16)
#   2026-09-02 — "미국·일본·국내까지 45종목이 한눈에 보이는 구조는 어려울까?" 요청으로 추가했고,
#   이어서 "45종목이 통합 대시보드 자체에 붙으려면?" 질문에 사용자가 "5번+5b번 표를 하나로
#   통합"을 선택해 별도 5b 표를 없애고 5번 인덱스 표 자체를 45종목으로 합쳤다(아래 PAIRS45).
#   같은 날 NRIX·PSNL(SEC 채점) + ABBN·IPSEY·ARQQ(가격전용) 5종목이 더 늘어 45 → 50종목이
#   됐다 — 변수명 _ALL45·PAIRS45·unified45.html은 최초 도입 당시 이름을 그대로 쓴다(식별자일
#   뿐 화면에 노출되지 않는다).
#   새 계산은 하나도 없다 — sheet_export.csv(37행, 9층 산출물)와 watchlist_priceonly.csv
#   (13행, 바구니 층 산출물)를 그대로 합쳐서 보여줄 뿐이다. 점수·건전성·판정은 가격전용
#   13종목에는 구조적으로 없다(SEC 비대상이라 5항목 루브릭에 쓸 재무 원문이 없다) — 0점이나
#   임의 등급으로 채우지 않고 빈칸 + 이유 툴팁으로 남긴다. 배분 시뮬레이터(슬라이더·도넛)는
#   일부러 37종목 그대로 둔다 — 점수 없는 종목을 섞으면 점수를 지어내야 하기 때문이다.
# ★ 2026-09-04: 신규10 8종목(SEC) + 삼성중공업(가격전용) 추가로 51/13 → 59/14.
# ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324) 가격전용 편입으로 14 → 16(SEC는 그대로 59).
_SEC_ROWS = list(csv.DictReader(open('/home/claude/sheet_export.csv', encoding='utf-8-sig')))
_PO_ROWS = list(csv.DictReader(open('/home/claude/watchlist_priceonly.csv', encoding='utf-8-sig')))
# ★ 2026-09-07: 신규11 10종목 편입으로 59 → 69.
assert len(_SEC_ROWS) == 69, f'sheet_export.csv 69행이어야 하는데 {len(_SEC_ROWS)}행'
assert len(_PO_ROWS) == 16, f'watchlist_priceonly.csv 16행이어야 하는데 {len(_PO_ROWS)}행'

_EXCH = {
    'TYO': ('JP', '일본', '도쿄증권거래소'),
    'LON': ('GB', '영국', '런던증권거래소'),
    'KRX': ('KR', '한국', '코스피'),
    'KOSDAQ': ('KR', '한국', '코스닥'),
    # ★ 2026-09-02 추가 — ABBN(SIX)·IPSEY(OTC)·ARQQ(NASDAQ). SEC 채점 종목(위 _ALL45 루프에서
    #   전부 country='US'로 고정)과 같은 원칙으로 「상장 시장」을 국가로 쓴다 — ARQQ는 케이맨제도
    #   법인·IPSEY는 프랑스 Ipsen의 ADR이지만 둘 다 미국 시장(NASDAQ/OTC)에서 USD로 거래되므로
    #   '미국'으로 분류한다(회사 본적지가 아니라 거래 시장 기준 — MUFG를 US로 두는 것과 동일).
    'NASDAQ': ('US', '미국', '나스닥'),
    'OTC': ('US', '미국', '미국 장외시장(OTC)'),
    'SIX': ('CH', '스위스', 'SIX 스위스 증권거래소'),
    # ★ 2026-10-08 — 홍콩·상해 가격전용 편입(tools/add_ticker.py --exchange HKG/SHA). 상장 시장 기준.
    'HKG': ('HK', '홍콩', '홍콩증권거래소'),
    'SHA': ('CN', '중국', '상해증권거래소'),
}
_MUFG_WHY = ('은행 지주회사 구조상 산업기업용 5항목 건전성 루브릭 중 다수가 왜곡·산출불가 — '
             '억지로 채우면 투자적격 G-SIB이 F등급으로 나오는 오도된 결과가 된다(v3.3 조사 결과)')

_ALL45 = []
for r in _SEC_ROWS:
    t = r['티커']
    exch = 'SEC 정기보고(10-Q/10-K)' if t != 'MUFG' else 'SEC 정기보고(20-F/6-K) · 일본계 ADR'
    _ALL45.append(dict(
        t=t, n=r['종목명'], grp='sec', country='US', countryLabel='미국', exch=exch,
        basket=r['바구니'],
        price=(f"{float(r['기준종가']):,.2f}" if r['기준종가'] else None), ccy='USD',
        priceDate=r['가격일'] or '', score=(float(r['투자점수']) if r['투자점수'] else None),
        grade=(r['건전성등급'] or ''), verdict=r['판정'],
        whyBlank=(_MUFG_WHY if t == 'MUFG' and not r['건전성등급'] else ''),
        priceNote=''))
for r in _PO_ROWS:
    t = r['ticker']
    cc, cl, exch = _EXCH.get(r['exchange'], ('?', r['exchange'], r['exchange']))
    # ── 애널리스트 컨센서스 목표주가(task #118, 2026-09-02 웹검색 리서치) ──
    # 여력(%) = 목표주가/기준가 - 1. 두 값 다 있을 때만 계산한다 — 기준가가 없는 OXIG는
    # 목표주가만 참고용으로 보여주고 %는 만들지 않는다(없는 분모로 나누지 않는다). 로보스타는
    # 목표주가 자체가 없다(정규 컨센서스 부재, watchlist_priceonly.csv에 사유 기록됨).
    _ref = float(r['ref_price']) if r['ref_price'] else None
    _tgt = float(r['target_price']) if r['target_price'] else None
    _up = (round((_tgt / _ref - 1) * 100, 1) if (_ref and _tgt) else None)
    _fmt = '{:,.2f}' if r['currency'] == 'GBP' else '{:,.0f}'  # GBP는 소수점 있는 값(31.49)으로 조사됨
    if _tgt is not None:
        _tnote = f"목표주가 {r['currency']} {_fmt.format(_tgt)} ({r['target_price_date']}) · {r['target_price_note']}"
        if _up is not None:
            _tnote += f" · 기준가 {r['currency']} {_fmt.format(_ref)}({r['ref_price_date']}) 대비 여력 {_up:+.1f}% " \
                      "— 두 값의 기준일이 다를 수 있다(목표주가는 리서치 발표일, 기준가는 스냅샷 조회일)"
    else:
        _tnote = r['target_price_note']  # 빈칸 사유 그대로
    _ALL45.append(dict(
        t=t, n=(r['name_ko'] or r['name']), grp='priceonly', country=cc, countryLabel=cl,
        exch=exch, basket=r['basket_name'],
        price=(f"{float(r['ref_price']):,.0f}" if r['ref_price'] else None), ccy=r['currency'],
        priceDate=r['ref_price_date'] or '', score=None, grade='', verdict='',
        whyBlank='SEC 정기보고 비대상 — 5항목 투자점수 루브릭에 쓸 재무 원문 자체가 없다',
        priceNote=r['ref_price_note'],
        target=(_fmt.format(_tgt) if _tgt is not None else None), up=_up, targetNote=_tnote))

# ★ 2026-09-04: 신규10 8종목 + 삼성중공업 추가로 64→73.
# ★ 2026-09-05: 아지노모토·하모닉드라이브시스템즈 추가로 73→75.
assert len(_ALL45) == 85, f'85종목이어야 하는데 {len(_ALL45)}종목'
assert len({r["t"] for r in _ALL45}) == 85, '티커 중복 — SEC 채점과 가격전용에 같은 티커가 있다'

_shell45 = open('/home/claude/unified45.html', encoding='utf-8').read()
_shell45 = _shell45.replace('__ALLROWS_JSON__', json.dumps(_ALL45, ensure_ascii=False))
_anchor45 = '<h2>6. 이 포트폴리오의 구조적 집중 — 6개 축</h2>'
assert html.count(_anchor45) == 1, '75종목 통합표를 넣을 앵커(6번 절)를 찾지 못했다'
html = html.replace(_anchor45, _shell45 + _anchor45, 1)

# ─────────────────── 4b. 개요 인덱스 표에도 군집 열 + 필터를 연동한다.
#    표를 하나 더 만들지 않는다. 같은 표가 두 기준으로 접히는 게 요점이다.
PAIRS = [
 ('<th style="text-align:left">섹터</th>\n      <th>점수</th>',
  '<th style="text-align:left">섹터</th><th style="text-align:left">군집</th>\n      <th>점수</th>'),

 ("    var tb=document.querySelector('#tIndex tbody'); tb.innerHTML='';\n"
  "    ST.forEach(function(s,i){",
  "    var tb=document.querySelector('#tIndex tbody'); tb.innerHTML='';\n"
  "    var shown=0;\n"
  "    ST.forEach(function(s,i){\n"
  "      if(typeof pass==='function' && !pass(s.t)) return;\n"
  "      shown++;"),

 ("'<td style=\"text-align:left\"><i class=\"swatch\" style=\"background:var('+sec.c+');"
  "display:inline-block;vertical-align:middle;margin-right:6px\"></i>'+sec.n+'</td>'+",
  "'<td style=\"text-align:left\"><i class=\"swatch\" style=\"background:var('+sec.c+');"
  "display:inline-block;vertical-align:middle;margin-right:6px\"></i>'+sec.n+'</td>'+\n"
  "        '<td style=\"text-align:left\"><span class=\"chip\" style=\"border-color:var('"
  "+CLCOL[OPS.cluster_of[s.t]]+');color:var('+CLCOL[OPS.cluster_of[s.t]]+')\">'"
  "+CLNAME[OPS.cluster_of[s.t]]+'</span></td>'+"),

 ("      tb.appendChild(tr);\n    });\n  }",
  "      tb.appendChild(tr);\n    });\n"
  "    if(!shown) tb.innerHTML='<tr><td colspan=\"13\" style=\"text-align:left;"
  "color:var(--text-muted)\">이 분류에 해당하는 종목이 없습니다.</td></tr>';\n  }"),
]
for old, new in PAIRS:
    assert html.count(old) == 1, ('4b 앵커 실패', old[:60], html.count(old))
    html = html.replace(old, new, 1)

# ─────────────────────────────────────────── 4e. 5번 표를 50종목 통합 표로 만든다
#   PST(가격전용 16건, ALL45에서 뽑는다)를 ST 39건 뒤에 이어 붙인다. 「구분」 열을
#   맨 앞에 새로 넣어 SEC 채점/가격전용을 구별한다 — 점수·건전성·50일선·비중은
#   가격전용 종목에 구조적으로 없으므로 지어내지 않고 빈칸(툴팁에 이유)으로 둔다.
#   여력(analyst upside)만 예외다 — task #118(2026-09-02)에서 애널리스트 컨센서스
#   목표주가를 9/10종목 리서치해 watchlist_priceonly.csv에 반영했고, 기준가가 있는
#   9종목은 목표주가/기준가-1로 여력(%)을 계산해 보여준다(OXIG는 기준가가 이 정적
#   스냅샷에 없어 목표주가만 텍스트로, 로보스타는 컨센서스 자체가 없어 빈칸이다).
#   ★ 같은 날 추가된 ABBN·IPSEY·ARQQ 3종목은 이 리서치 대상이 아니었으므로(당시 리서치는
#   기존 10종목 한정) 목표주가·여력 모두 빈칸이었다(ABBN·IPSEY는 이후 2026-09-04에 관심종목에서
#   제거됨). ★ 2026-09-04: 삼성중공업(010140)이 심층분석과 함께 목표주가를 갖고 추가돼
#   커버리지는 「9/14종목」이었다. ★ 2026-09-05: 아지노모토·하모닉드라이브시스템즈 둘 다
#   목표주가를 갖고 추가돼 커버리지는 「11/16종목」이다(로보스타·ARQQ·5801·6268·6674
#   5종목은 각자 사유로 의도적 공란).
#   pass()에 의한 「묶는 기준」 필터는 그대로 적용된다 — 가격전용 종목은 OPS.mysec/
#   cluster_of/등급/점수 키가 없으므로 특정 섹터·군집·등급·구간을 골랐을 때는 자연히
#   빠지고, 「전체」(FKEY===null)일 때만 표시된다. 강제로 끼워 맞추지 않는다.
PAIRS2 = [
 ('<th>티커</th><th style="text-align:left">기업</th><th style="text-align:left">섹터</th><th style="text-align:left">군집</th>',
  '<th style="text-align:left">구분</th><th>티커</th><th style="text-align:left">기업</th>'
  '<th style="text-align:left">섹터</th><th style="text-align:left">군집</th>'),

 ("      var tr=document.createElement('tr');\n"
  "      tr.innerHTML=\n"
  "        '<td>'+(s.f? '<a class=\"tk\" href=\"'+s.f+'\">'+s.t+'</a>' : '<b>'+s.t+'</b>')+'</td>'+",
  "      var tr=document.createElement('tr');\n"
  "      tr.innerHTML=\n"
  "        '<td style=\"text-align:left\"><span class=\"chip\" style=\"border-color:var(--s1);"
  "color:var(--s1)\">SEC 채점</span></td>'+\n"
  "        '<td>'+(s.f? '<a class=\"tk\" href=\"'+s.f+'\">'+s.t+'</a>' : '<b>'+s.t+'</b>')+'</td>'+"),

 ("      tb.appendChild(tr);\n"
  "    });\n"
  "    if(!shown) tb.innerHTML='<tr><td colspan=\"13\" style=\"text-align:left;"
  "color:var(--text-muted)\">이 분류에 해당하는 종목이 없습니다.</td></tr>';\n  }",
  "      tb.appendChild(tr);\n"
  "    });\n"
  "    var PST = (typeof ALL45!=='undefined') ? ALL45.filter(function(r){return r.grp==='priceonly';}) : [];\n"
  "    PST.forEach(function(r){\n"
  "      if(typeof pass==='function' && !pass(r.t)) return;\n"
  "      shown++;\n"
  "      var tr2=document.createElement('tr');\n"
  "      var dash='<span style=\"color:var(--text-muted)\">—</span>';\n"
  "      var priceCell = r.price===null\n"
  "        ? '<span style=\"color:var(--text-muted)\" title=\"'+esc(r.priceNote||'')+'\">—</span>'\n"
  "        : (r.ccy+' '+r.price+' · '+(r.priceDate||'—'));\n"
  "      var upCell = (r.up!==null && r.up!==undefined)\n"
  "        ? '<span style=\"color:var('+(r.up<0?'--critical':'--good')+')\">'+(r.up>0?'+':'')+r.up.toFixed(1)+'%</span>'\n"
  "        : (r.target ? '<span style=\"color:var(--text-muted)\">'+r.ccy+' '+r.target+'</span>' : dash);\n"
  "      tr2.innerHTML=\n"
  "        '<td style=\"text-align:left\"><span class=\"chip mid\">가격전용</span></td>'+\n"
  "        '<td><b>'+r.t+'</b></td>'+\n"
  "        '<td style=\"text-align:left\">'+esc(r.n)+'</td>'+\n"
  "        '<td style=\"text-align:left\">'+esc(r.basket)+' · '+esc(r.countryLabel)+'</td>'+\n"
  "        '<td style=\"text-align:left\">'+dash+'</td>'+\n"
  "        '<td class=\"num\" title=\"'+esc(r.whyBlank)+'\">'+dash+'</td>'+\n"
  "        '<td class=\"num\">'+dash+'</td>'+\n"
  "        '<td class=\"num\" title=\"'+esc(r.whyBlank)+'\">'+dash+'</td>'+\n"
  "        '<td class=\"num\">'+dash+'</td>'+\n"
  "        '<td class=\"num\" title=\"'+esc(r.targetNote||'')+'\">'+upCell+'</td>'+\n"
  "        '<td style=\"text-align:left\"><span style=\"color:var(--text-muted)\">가격전용 · "
  "미채점(SEC 비대상)</span></td>'+\n"
  "        '<td style=\"text-align:left\">'+priceCell+'</td>'+\n"
  "        '<td style=\"text-align:left\">'+esc(r.exch)+'</td>'+\n"
  "        '<td class=\"num\">'+dash+'</td>';\n"
  "      tb.appendChild(tr2);\n"
  "    });\n"
  "    if(!shown) tb.innerHTML='<tr><td colspan=\"14\" style=\"text-align:left;"
  "color:var(--text-muted)\">이 분류에 해당하는 종목이 없습니다.</td></tr>';\n  }"),
]
for old, new in PAIRS2:
    assert html.count(old) == 1, ('4e 앵커 실패', old[:70], html.count(old))
    html = html.replace(old, new, 1)

# ─────────────────────────────────────────── 5. JS
JS = """
  // ══════════════════════════════════════════ 운영 · 검수 (2026-08-28 추가)
  var OPS = __OPSJSON__;
  var UNI = __UNIJSON__, VINT = __VINTJSON__, COST = __COSTJSON__, VINTALL = __VINTALLJSON__, PXQ = __PXQJSON__;
  var SECNAME={semi:'반도체',soft:'소비자·소프트웨어',heal:'헬스케어',
               fin:'금융',infra:'AI 인프라',power:'전력·에너지',aero:'항공우주·방위'};
  var SECCOL={semi:'--s1',soft:'--s2',heal:'--s3',fin:'--s4',infra:'--s5',power:'--s6',aero:'--s7'};
  var CLNAME={}; for(var k in OPS.cluster_info) CLNAME[k]=OPS.cluster_info[k][0];
  var CLCOL={A:'--s1',B:'--s3',C:'--s4',S:'--s5',X:'--s6'};

  // ── 건전성 등급 · 투자점수 구간 (2026-09-02 추가 — ST는 「4층 화면 주입」이 이미 만들어 둔
  //   사람이 매긴 값이다. 여기서 새로 계산하지 않고 구간으로 묶기만 한다.)
  var STBY={}; ST.forEach(function(s){ STBY[s.t]=s; });
  // ★ 등급 빈칸은 두 가지 다른 이유가 섞여 있다 — ①신규 편입이라 아직 채점 자체를
  //   안 한 경우, ②MUFG처럼 채점은 했지만 업종 특성상(은행) 5항목 루브릭이 안 맞아
  //   등급만 비워 둔 경우. 「미채점」이라고만 하면 ②를 오도하므로 이름을 구분한다.
  var GRADENAME={A:'A등급',B:'B등급',C:'C등급',D:'D등급',F:'F등급','':'등급없음'};
  var GRADECOL={A:'--good',B:'--good',C:'--warning',D:'--serious',F:'--critical','':'--text-muted'};
  var SCORENAME={hi:'7.0 이상 (우량)',mid2:'6.0~6.9',mid1:'5.0~5.9',lo:'5.0 미만 (투기)',unscored:'미채점'};
  var SCORECOL={hi:'--good',mid2:'--s1',mid1:'--warning',lo:'--critical',unscored:'--text-muted'};
  function gradeOf(t){ var s=STBY[t]; return (s && s.g) ? s.g : ''; }
  function scoreKeyOf(t){
    var s=STBY[t];
    if(!s || s.v==='미채점') return 'unscored';
    if(s.sc>=7) return 'hi'; if(s.sc>=6) return 'mid2'; if(s.sc>=5) return 'mid1'; return 'lo';
  }
  // ★ 매매기간성향(2026-09-02) — pipeline/s3b_horizon.py가 모멘텀·저변동 z-score만으로
  //   기계적으로 붙인 라벨(ST의 hz 필드, s4_view.py가 이미 채워 둠). characterOf_()(Code.gs)의
  //   "성격"(장기/공격적/관망)과는 다른 축이니 이름이 겹치지 않게 붙였다 — 온톨로지.md 참고.
  //   가격전용 16종목은 이 팩터 자체가 없어 ST에 없으므로 자동으로 「판단보류」로 잡힌다.
  var HZNAME={'단기추세형':'단기추세형','장기보유형':'장기보유형','중립':'중립','판단보류':'판단보류'};
  var HZCOL={'단기추세형':'--warning','장기보유형':'--good','중립':'--text-muted','판단보류':'--text-muted'};
  function horizonOf(t){ var s=STBY[t]; return (s && s.hz) ? s.hz : '판단보류'; }

  var FMODE='sector', FKEY=null;
  function grpOf(t){
    if(FMODE==='sector') return OPS.mysec[t];
    if(FMODE==='cluster') return OPS.cluster_of[t];
    if(FMODE==='grade') return gradeOf(t);
    if(FMODE==='score') return scoreKeyOf(t);
    return horizonOf(t);
  }
  function grpName(k){
    if(FMODE==='sector') return SECNAME[k];
    if(FMODE==='cluster') return CLNAME[k];
    if(FMODE==='grade') return GRADENAME[k];
    if(FMODE==='score') return SCORENAME[k];
    return HZNAME[k];
  }
  function grpCol(k){
    if(FMODE==='sector') return SECCOL[k];
    if(FMODE==='cluster') return CLCOL[k];
    if(FMODE==='grade') return GRADECOL[k];
    if(FMODE==='score') return SCORECOL[k];
    return HZCOL[k];
  }
  // ★ !FKEY로 쓰면 FKEY==='' (등급없음처럼 빈 문자열이 유효한 키인 경우)일 때
  //   빈 문자열이 falsy라 "필터 없음"과 혼동돼 전체가 통과해 버린다. null로만 비교한다.
  function pass(t){ return FKEY===null || grpOf(t)===FKEY; }
  function esc(s){ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;'); }
  function td(h,c){ return '<td'+(c?' class="'+c+'"':'')+'>'+h+'</td>'; }
  function tdl(h,c){ return '<td style="text-align:left"'+(c?' class="'+c+'"':'')+'>'+h+'</td>'; }
  function tag(t){ var k=grpOf(t);
    return '<span class="chip" style="border-color:var('+grpCol(k)+');color:var('+grpCol(k)+')">'
      +esc(grpName(k))+'</span>'; }

  // ── 필터 UI
  function buildFilter(){
    // ★ 섹터 목록을 박아 두면 섹터를 추가할 때 그 섹터가 필터에서 **조용히 사라진다.**
    //   실제로 그랬다 — 항공우주·방위를 신설했더니 ATI·AVAV가 어느 칩으로도 안 잡혔다.
    //   목록도 개수도 데이터에서 뽑는다.
    var ALLKEYS = { sector: null, cluster: ['A','B','C','S','X'],
                    grade: ['A','B','C','D','F',''], score: ['hi','mid2','mid1','lo','unscored'],
                    horizon: ['단기추세형','장기보유형','중립','판단보류'] };
    var keys = FMODE==='sector'
      ? Object.keys(SECNAME).filter(function(k){
          for(var t in OPS.mysec) if(OPS.mysec[t]===k) return true; return false; })
      : ALLKEYS[FMODE].filter(function(k){
          for(var t in OPS.mysec) if(grpOf(t)===k) return true; return false; });
    var FLBL={sector:'섹터 ',cluster:'군집 ',grade:'등급 ',score:'구간 ',horizon:'매매기간 '};
    document.getElementById('fLbl').textContent = FLBL[FMODE] + keys.length;
    var h='';
    keys.forEach(function(k){
      var n=0; for(var t in OPS.mysec) if(grpOf(t)===k) n++;
      h+='<button data-key="'+k+'" aria-pressed="'+(FKEY===k)+'">'+grpName(k)+' '+n+'</button>';
    });
    document.getElementById('fBtns').innerHTML=h;
    document.getElementById('fBtns').querySelectorAll('button').forEach(function(b){
      b.onclick=function(){ FKEY = (FKEY===b.dataset.key ? null : b.dataset.key); renderAll(); };
    });
    var note;
    if(FMODE==='sector'){
      note='<b>지금 보고 있는 것은 제 판단입니다.</b> 섹터는 제가 사업 내용을 읽고 배정한 것이고, '
        +'실측 동조와 일치하지 않습니다. 같은 섹터 쌍의 평균 상관은 0.378, 다른 섹터 쌍은 0.192로 '
        +'차이가 +0.187 있으니 신호가 아주 없지는 않지만, <b>가장 큰 덩어리를 설명하지 못합니다</b> — '
        +'「실측 군집」으로 바꿔 보십시오.';
    } else if(FMODE==='cluster'){
      note='<b>지금 보고 있는 것은 47개 일간 수익률이 만든 구조입니다.</b> '
        +'<b>군집 A 13종목(내부 평균 상관 0.601)이 제 섹터 구분에서 「AI 인프라」·「반도체」·「전력·에너지」 '
        +'세 칸에 흩어져 있습니다.</b> 섹터별로 화면을 나눴다면 이 13종목이 한 덩어리라는 사실이 '
        +'세 화면으로 쪼개져 안 보였을 겁니다. <b>다만 표본이 짧아 라벨은 바뀔 수 있습니다.</b>';
    } else if(FMODE==='grade'){
      note='<b>「사업질·건전성·성장·수익성·밸류에이션」 5항목 루브릭에서 나온 등급입니다.</b> '
        +'<b>등급없음</b>에는 이유가 다른 두 종류가 섞여 있습니다 — 신규 편입이라 <b>아직 채점 자체를 '
        +'안 한 종목</b>과, MUFG처럼 <b>채점은 했지만 업종 특성(은행) 때문에 5항목 루브릭이 맞지 않아 '
        +'등급만 비워 둔 종목</b>입니다. 후자는 투자점수는 있으니 「투자점수 구간」에서 확인하십시오.';
    } else if(FMODE==='score'){
      note='<b>투자점수(10점 만점)를 4구간으로 나눴을 뿐, 새 계산은 아닙니다.</b> '
        +'점수가 낮다는 것은 「할인」이 아니라 <b>영구적 자본 손실 위험이 크다</b>는 뜻입니다 — '
        +'맨 위 경고를 참고하십시오. <b>미채점</b>은 신규 편입이라 아직 점수 자체가 없는 종목입니다.';
    } else {
      note='<b>모멘텀·저변동 z-score만으로 기계적으로 붙인 라벨입니다 — 매매 추천이 아닙니다.</b> '
        +'<b>단기추세형</b>은 최근 가격 방향성이 뚜렷하고 변동성도 상위권인 종목, '
        +'<b>장기보유형</b>은 가격이 조용하고(변동성 하위권) 건전성등급이 A·B인 종목입니다. '
        +'같은 시트에 있는 「성격」(장기·공격적·관망, 판정·건전성 기반)과는 <b>다른 축</b>이니 '
        +'혼동하지 마십시오 — 이건 지금 가격이 움직이는 방식, 그건 재무가 안정적인지를 봅니다. '
        +'<b>판단보류</b>는 모멘텀·저변동 팩터가 없는 종목입니다(가격전용 16종목 전부 + '
        +'가격 미확보인 채점종목 OII·CRCL — 둘 다 Alpha Vantage 쿼터 소진으로 이번 세션엔 '
        +'주가 자체가 없어 팩터를 못 만듭니다, 지어내지 않습니다).';
    }
    document.getElementById('filtNote').innerHTML=note;
  }
  document.querySelectorAll('#filt [data-mode]').forEach(function(b){
    b.onclick=function(){
      FMODE=b.dataset.mode; FKEY=null;
      document.querySelectorAll('#filt [data-mode]').forEach(function(x){
        x.setAttribute('aria-pressed', x.dataset.mode===FMODE); });
      buildFilter(); renderAll();
    };
  });
  document.getElementById('fClear').onclick=function(){ FKEY=null; buildFilter(); renderAll(); };

  // ── Controls 패널 접기/펼치기 (QuickSight 참고 — 기본 펼침, 상태는 저장하지 않음)
  (function(){
    var t=document.getElementById('cbToggle'), b=document.getElementById('cbBody');
    if(!t||!b) return;
    t.onclick=function(){
      var open=t.getAttribute('aria-expanded')==='true';
      t.setAttribute('aria-expanded', open?'false':'true');
      b.classList.toggle('cb-hidden', open);
    };
  })();

  // ── 탭
  var TAB_HINT = {
    ov:    '매주 제일 먼저 보는 탭 — 배분·집중도를 한눈에 봅니다',
    queue: '이번 주에 뭘 확인할지 순서일 뿐 — 매매 신호가 아닙니다',
    audit: '평소엔 안 봐도 됩니다 — 신호가 의심스러울 때만 여십시오',
    quant: '아직 매매 판단에는 안 씁니다 — 백테스트 준비 상태 점검용'
  };
  document.querySelectorAll('.tabbar [data-pane]').forEach(function(b){
    b.onclick=function(){
      document.querySelectorAll('.tabbar [data-pane]').forEach(function(x){
        x.setAttribute('aria-selected', x===b); });
      ['ov','queue','audit','quant'].forEach(function(p){
        document.getElementById('pane-'+p).hidden = (p!==b.dataset.pane); });
      var h=document.getElementById('tabHint');
      if(h && TAB_HINT[b.dataset.pane]) h.textContent = TAB_HINT[b.dataset.pane];
      if(b.dataset.pane==='ov') setTimeout(function(){ try{ refresh(); }catch(e){} }, 0);
    };
  });

  // ── 큐 렌더
  function qbar(q){
    var mx=100, seg=[['--s1',q.E],['--s2',q.P],['--s4',q.D]];
    var h='<div class="qbar" title="이벤트 '+q.E+' · 가격 '+q.P+' · 데이터 '+q.D+'">';
    seg.forEach(function(s){ if(s[1]>0) h+='<i style="width:'+(s[1]/mx*100)+'%;background:var('+s[0]+')"></i>'; });
    return h+'</div>';
  }
  function renderQueue(){
    var cut=OPS.cut, rows=OPS.queue.filter(function(q){ return cut.indexOf(q.t)>=0 && pass(q.t); });
    var tb=document.querySelector('#tQueue tbody');
    if(!rows.length){ tb.innerHTML='<tr><td colspan="8" style="text-align:left;color:var(--text-muted)">'
      +'이 분류에는 이번 주 큐에 오른 종목이 없습니다. 그 자체가 정보입니다.</td></tr>'; }
    else tb.innerHTML=rows.map(function(q){
      var r=OPS.queue.findIndex(function(x){return x.t===q.t;})+1;
      return '<tr class="qrow">'+td('<span class="qrank">'+r+'</span>')
        +tdl('<b>'+q.t+'</b>')+tdl(tag(q.t))
        +td('<b class="num">'+q.score+'</b>')+tdl(qbar(q))
        +tdl(esc(q.Ew),'why')+tdl(esc(q.Pw),'why')+tdl(esc(q.Dw),'why')+'</tr>';
    }).join('');

    var tb2=document.querySelector('#tQueueAll tbody');
    tb2.innerHTML=OPS.queue.filter(function(q){return pass(q.t);}).map(function(q,i){
      var r=OPS.queue.findIndex(function(x){return x.t===q.t;})+1;
      var e=OPS.event[q.t], p=OPS.price[q.t];
      var dl=e.d_to_deadline;
      var dls='<span'+(dl<0?' style="color:var(--critical)"':(dl<20?' style="color:var(--warning)"':''))
        +'>'+e.deadline+'</span>';
      return '<tr>'+td(r)+tdl('<b>'+q.t+'</b>')
        +tdl('<span class="chip" style="border-color:var('+SECCOL[OPS.mysec[q.t]]+');color:var('+SECCOL[OPS.mysec[q.t]]+')">'+SECNAME[OPS.mysec[q.t]]+'</span>')
        +tdl('<span class="chip" style="border-color:var('+CLCOL[OPS.cluster_of[q.t]]+');color:var('+CLCOL[OPS.cluster_of[q.t]]+')">'+CLNAME[OPS.cluster_of[q.t]]+'</span>')
        +td('<b class="num">'+q.score+'</b>')+td(q.E,'num')+td(q.P,'num')+td(q.D,'num')
        +td(e.next_end,'num')+td(dls,'num')
        +td(p?fmt(p.disp,1)+'%':'—','num')+td(p?fmt(p.ret20,1)+'%':'—','num')
        +td(p?p.vol.toFixed(0)+'%':'—','num')+'</tr>';
    }).join('');
  }
  function fmt(v,d){ return (v>=0?'+':'')+v.toFixed(d); }

  // ── 검수 렌더
  function renderAudit(){
    var D=OPS.data;
    // KPI 타일도 필터를 따라간다. 필터를 걸었는데 타일만 전체 값이면
    // 지금 보고 있는 표와 숫자가 안 맞아 오히려 헷갈린다.
    var sel=Object.keys(D).filter(pass);
    var kt=0, ka=0, khi=0, kop=0;
    sel.forEach(function(t){ kt+=D[t].n; ka+=D[t].auto;
      if(D[t].tag_risk[0]==='높음') khi++; kop+=D[t].open_items.length; });
    var scope = FKEY ? grpName(FKEY)+' '+sel.length+'종목' : '전체 25종목';
    document.getElementById('kAuto').innerHTML =
      ka+' <span style="font-size:13px;color:var(--text-muted)">/ '+kt+'</span>';
    document.getElementById('kAutoN').textContent =
      'SEC XBRL 자동 '+(kt?(ka/kt*100).toFixed(1):'0')+'% · 나머지 '+(kt-ka)+'행은 원문 수기 판독 · '+scope;
    document.getElementById('kHi').textContent = khi;
    document.getElementById('kHiN').textContent = '자동화가 조용히 틀릴 수 있는 종목 · '+scope;
    document.getElementById('kOpen').textContent = kop;
    document.getElementById('kOpenN').textContent = '답을 못 찾은 채 남겨 둔 것 · '+scope;

    var tb=document.querySelector('#tAudit tbody');
    tb.innerHTML=Object.keys(D).filter(pass).sort(function(a,b){
      return (D[b].missing.length+ (D[b].tag_risk[0]==='높음'?3:D[b].tag_risk[0]==='중간'?2:0))
           - (D[a].missing.length+ (D[a].tag_risk[0]==='높음'?3:D[a].tag_risk[0]==='중간'?2:0))
           || a.localeCompare(b);
    }).map(function(t){
      var d=D[t], ap=d.auto_pct;
      var cov='<div class="cov" title="자동 '+d.auto+' · 수기 '+d.manual+'">'
        +'<i style="width:'+ap+'%;background:var(--s1)"></i>'
        +'<i style="width:'+(100-ap)+'%;background:var(--s2)"></i></div>';
      var rk=d.tag_risk[0];
      var cls=rk==='높음'?'hi':rk==='중간'?'mid':'lo';
      var e=OPS.event[t];
      var oi = d.oi_derived
        ? '<span class="chip mid" title="'+esc(d.oi_derived)+'">계산치</span>'
        : '<span style="color:var(--text-muted)">보고치</span>';
      var per = e.last_periodic ? '' : '<span class="chip hi">인용없음</span>';
      var gapc = e.q_gap
        ? '<span class="chip mid" title="분기 확정 마지막 기간 '+e.last_q+'">'+e.last+' 누계</span>'
        : '<span style="color:var(--text-muted)">'+e.last+' 분기</span>';
      var ma = d.ma_status==='일치' ? '<span style="color:var(--good)">일치</span>'
             : d.ma_status==='미검증' ? '<span class="chip lo">미검증</span>'
             : d.ma_status==='가격 없음' ? '<span style="color:var(--text-muted)">—</span>'
             : '<span class="chip hi">'+esc(d.ma_status)+'</span>';
      var win = d.win_shift===null ? '—'
              : d.win_shift===0 ? '<span style="color:var(--text-muted)">정상</span>'
              : '<span class="chip mid">'+d.win_shift+'일 밀림</span>';
      return '<tr'+(rk==='높음'?' class="mismatch"':'')+'>'+tdl('<b>'+t+'</b>')+tdl(tag(t))
        +td(d.n,'num')+tdl(cov)+td(ap.toFixed(0)+'%','num')
        +td(d.latest,'num')
        +td(d.missing.length?'<b style="color:var(--critical)">'+d.missing.length+'</b>':'0','num')
        +td(oi,'num')+td(gapc+' '+per,'num')
        +tdl('<span class="chip '+cls+'">'+rk+'</span>')
        +td(d.open_items.length?'<b style="color:var(--warning)">'+d.open_items.length+'</b>':'—','num')
        +td(ma,'num')+td(win,'num')
        +'</tr>';
    }).join('');

    var tg=document.querySelector('#tTag tbody');
    var ord={'높음':0,'중간':1,'낮음':2};
    tg.innerHTML=Object.keys(D).filter(pass)
      .sort(function(a,b){ return ord[D[a].tag_risk[0]]-ord[D[b].tag_risk[0]] || a.localeCompare(b); })
      .map(function(t){ var r=D[t].tag_risk, cls=r[0]==='높음'?'hi':r[0]==='중간'?'mid':'lo';
        return '<tr'+(r[0]==='높음'?' class="mismatch"':'')+'>'+tdl('<b>'+t+'</b>')
          +td('<span class="chip '+cls+'">'+r[0]+'</span>')+tdl(esc(r[1]),'why')+'</tr>'; }).join('');

    var STAKE={
      'GLW':'세그먼트 성장 기여도 계산 · <b>건전성 등급 B↔A</b>',
      'COHR':'우선주 배당 부담 크기 — 보통주 EPS 희석 폭',
      'AAPL':'건전성 루브릭 ④ 항목이 N/A로 처리됨',
      'CRSP':'건전성 루브릭 ④ 항목이 N/A로 처리됨',
      'PANW':'PER 기준 밸류에이션 판정 — [3rd] 값을 못 쓴다',
      'LEU':'매출 수준 자체 — EV/매출 배수가 통째로 흔들린다',
      'JNJ':'패널 정렬 · 전년 동기 비교의 기준일',
      'MRVL':'패널 정렬 · 전년 동기 비교의 기준일',
      'MUFG':'50일선 이격도 — 이 종목만 다른 기준 위에 있다',
      'BE':'최신 분기 숫자 전체 — 감사·주석 없는 보도자료 값이다',
      'ON':'최신 기간 숫자의 근거 — 10-Q 인용을 기록하지 않았다',
      'VRT':'최신 분기 숫자의 근거 — 8-K 단독 출처',
      'IONQ':'최신 기간이 분기인지 누계인지 — 성장률 해석이 통째로 갈린다',
      'SPCX':'최신 기간이 분기인지 누계인지 — 대조할 분기 계열이 없다',
      'HOOD':'최신 기간을 누계로만 보유 — 분기 단위 비교 불가',
      'PLUG':'최신 기간을 누계로만 보유 — 분기 단위 비교 불가'
    };
    var op=document.querySelector('#tOpen tbody'), oh='';
    Object.keys(D).filter(pass).sort().forEach(function(t){
      D[t].open_items.forEach(function(x,i){
        oh+='<tr>'+tdl(i===0?'<b>'+t+'</b>':'')+tdl(esc(x),'why')
          +tdl(STAKE[t]||'—','why')+'</tr>'; });
    });
    op.innerHTML=oh||'<tr><td colspan="3" style="text-align:left;color:var(--text-muted)">이 분류에는 미해결 항목이 없습니다.</td></tr>';

    var mi=document.querySelector('#tMis tbody');
    mi.innerHTML=['A','B','C','S','X'].map(function(k){
      var info=OPS.cluster_info[k], mem=OPS.cluster[k];
      var secs={}; mem.forEach(function(t){ secs[SECNAME[OPS.mysec[t]]]=(secs[SECNAME[OPS.mysec[t]]]||0)+1; });
      var ks=Object.keys(secs);
      var desc=ks.map(function(s){ return s+' '+secs[s]; }).join(' · ');
      var split=ks.length>1, real=(k!=='S'&&k!=='X');
      var say;
      if(!real){
        // 단독·미분류는 군집이 아니다. 여기에 「섹터로 흩어져 있다」를 쓰면
        // 묶이지 않았다는 사실을 불일치로 잘못 읽게 된다.
        say = (k==='S' ? '어느 군집에도 묶이지 않았다 — 섹터 분산을 따질 대상이 아니다'
                       : '가격 시계열이 없어 군집에 넣지 못했다 (비상장)') + ' · ' + desc;
      } else if(split){
        say = '<b style="color:var(--s2)">내 섹터 구분으로는 '+ks.length+'개 칸에 흩어져 있다</b> — '+desc;
      } else {
        say = desc + ' — 섹터 구분과 일치';
      }
      return '<tr'+(split&&real?' class="mismatch"':'')+'>'
        +tdl('<b>'+info[0]+'</b><div class="why">'+mem.join(' · ')+'</div>')
        +td(info[1],'num')+td(info[2]!==null?info[2].toFixed(3):'—','num')
        +tdl(say,'why')+'</tr>';
    }).join('');
  }

  function renderQuant(){
    var u=document.querySelector('#tUni tbody');
    u.innerHTML=UNI.filter(function(r){return pass(r.ticker);}).map(function(r){
      var noP = +r.px_obs===0;
      return '<tr'+(noP?' class="mismatch"':'')+'>'+tdl('<b>'+r.ticker+'</b>')+tdl(tag(r.ticker))
        +td(r.watch_added,'num')+td(r.fin_quarters,'num')+td(r.fin_first,'num')
        +td(noP?'<b style="color:var(--critical)">0</b>':r.px_obs,'num')
        +td(r.px_first||'—','num')
        +tdl(esc(r.note||(noP?'가격 수집 대기 — 승인 필요':'')),'why')+'</tr>';
    }).join('');

    var v=document.querySelector('#tVint tbody');
    var KN={restatement:'<span class="chip hi">수정</span>',amendment:'<span class="chip hi">수정신고</span>',
            rounding:'<span class="chip lo">반올림</span>',presentation:'<span class="chip mid">표시차이</span>'};
    var seen={};
    // 같은 (종목·항목·기간)의 최초 공시일 — vintage seq 0의 접수일
    var FIRSTFILE={};
    VINTALL.forEach(function(r){
      var kk=r.ticker+r.concept+r.period_end;
      if(+r.seq===0 && r.filed_date && !FIRSTFILE[kk]) FIRSTFILE[kk]=r.filed_date;
    });
    v.innerHTML=VINT.filter(function(r){return pass(r.ticker);}).map(function(r){
      var k=r.ticker+r.concept+r.period_end;
      var first=!seen[k]; seen[k]=1;
      var d=parseFloat(r.delta_pct||'0');
      return '<tr'+(r.is_restatement==='1'?' class="mismatch"':'')+'>'
        +tdl('<b>'+r.ticker+'</b>')+tdl(r.concept)+td(r.period_end,'num')
        +tdl(KN[r.kind]||r.kind)+td(FIRSTFILE[k]||'미상','num')+td(r.filed_date||'미상','num')
        +td('<b style="color:var('+(Math.abs(d)>20?'--critical':'--warning')+')">'+(d>0?'+':'')+d.toFixed(1)+'%</b>','num')+'</tr>';
    }).join('')||'<tr><td colspan="7" style="text-align:left;color:var(--text-muted)">이 분류에는 수정 사례가 없습니다.</td></tr>';

    var SRCN={long:'브라우저 (stockanalysis)',av100:'Alpha Vantage',"50d":'브라우저 50일'};
    var pxb=document.querySelector('#tPx tbody');
    pxb.innerHTML=UNI.filter(function(r){return pass(r.ticker);})
      .sort(function(a,b){return (+b.px_obs)-(+a.px_obs)||a.ticker.localeCompare(b.ticker);})
      .map(function(r){
      var t=r.ticker, q=PXQ.adj_quality[t]||'', src=PXQ.price_source[t]||'';
      var n=+r.px_obs;
      var drag=PXQ.dividend_drag_pct_49d[t];
      return '<tr'+(q==='price_only'&&drag!==undefined?' class="mismatch"':'')+'>'
        +tdl('<b>'+t+'</b>')
        +td('<b style="color:var('+(n>200?'--good':n>=100?'--warning':'--critical')+')">'+n+'</b>','num')
        +tdl('<span class="chip lo">'+(SRCN[src]||src)+'</span>')
        +tdl(q==='adjusted'?'<span class="chip" style="border-color:var(--good);color:var(--good)">배당 반영</span>'
                           :'<span class="chip mid">가격수익률</span>')
        +td(r.px_first||'—','num')+td(r.px_last||'—','num')
        +tdl(drag!==undefined&&drag>0.005
             ? '<b style="color:var(--s2)">배당 '+drag.toFixed(2)+'%p 누락</b> (49일 실측)'
             : (q==='price_only'?'무배당 — 영향 없음':''),'why')+'</tr>';
    }).join('');

    var c=document.querySelector('#tCost tbody');
    c.innerHTML=COST.filter(function(r){return pass(r.ticker);})
      .sort(function(a,b){return (+a.adv_usd)-(+b.adv_usd);}).map(function(r){
      var p=parseFloat(r.participation_10M||'0')*100;
      return '<tr'+(p>10?' class="mismatch"':'')+'>'+tdl('<b>'+r.ticker+'</b>')
        +td('$'+(+r.adv_usd/1e6).toFixed(1)+'M','num')
        +td((+r.sigma_annual_pct).toFixed(0)+'%','num')
        +td((+r.cost_bps_100K - (+r.cost_bps_100K)).toFixed(0)==='0'
            ? (r.adv_usd>=1e9?'0.5':r.adv_usd>=3e8?'1.0':r.adv_usd>=1e8?'2.0':'4.0')+'bp':'—','num')
        +td((+r.cost_bps_100K).toFixed(1),'num')+td((+r.cost_bps_1M).toFixed(1),'num')
        +td((+r.cost_bps_10M).toFixed(1),'num')
        +td('<span style="color:var('+(p>10?'--critical':p>5?'--warning':'--text-secondary')+')">'+p.toFixed(1)+'%</span>','num')+'</tr>';
    }).join('');
  }
  function renderAll(){ renderQueue(); renderAudit(); renderQuant(); try{ renderTable(); }catch(e){} }
  buildFilter(); renderAll();
"""
JS = (JS.replace('__OPSJSON__', json.dumps(OPS, ensure_ascii=False))
        .replace('__UNIJSON__', json.dumps(UNI, ensure_ascii=False))
        .replace('__VINTJSON__', json.dumps(VINT, ensure_ascii=False))
        .replace('__COSTJSON__', json.dumps(COST, ensure_ascii=False))
        .replace('__VINTALLJSON__', json.dumps(VINTALL, ensure_ascii=False))
        .replace('__PXQJSON__', json.dumps(dict(
            adj_quality=COVJ.get('adj_quality', {}),
            price_source=COVJ.get('price_source', {}),
            dividend_drag_pct_49d=COVJ.get('dividend_drag_pct_49d', {})), ensure_ascii=False)))

# ★ 삽입 위치 주의 — 기존 초기화(refresh)보다 **앞**이어야 한다.
#   renderTable이 이제 OPS·CLNAME·CLCOL·pass를 참조하므로, 뒤에 붙이면
#   기존 refresh()가 먼저 돌면서 undefined 참조로 페이지 전체가 죽는다.
ANCHOR = '  buildSliders(); refresh();'
assert html.count(ANCHOR) == 1
html = html.replace(ANCHOR, JS + '\n' + ANCHOR, 1)

open(SRC, 'w', encoding='utf-8').write(html)
print('탭 4개 · 필터 5모드(섹터·군집·등급·점수구간·매매기간성향) 적용 완료 →', SRC)
print('길이', len(html), 'bytes')


