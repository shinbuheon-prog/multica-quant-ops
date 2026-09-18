# -*- coding: utf-8 -*-
"""portfolio-dashboard.html에 5번째 탭 "종목별 상세"를 붙인다 (Investing.com 스타일 1단계).

build_ops_dash.py가 만든 4탭 구조(ov/queue/audit/quant) 위에 얹는다 -- 기존 탭은 한 글자도
안 건드린다. 데이터는 s9g_ticker_detail.py가 만든 ticker_detail.json을 그대로 인라인한다
(새 숫자를 여기서 계산하지 않는다).
"""
import json, re

SRC = '/home/claude/portfolio-dashboard.html'
DETAIL = json.load(open('/home/claude/pipeline/out/ticker_detail.json', encoding='utf-8'))

html = open(SRC, encoding='utf-8').read()
assert '<section class="pane" id="pane-quant"' in html and 'TAB_HINT' in html, (
    'build_ops_dash.py를 먼저 돌려야 한다 -- 4탭 구조가 아직 없다')
assert 'id="pane-detail"' not in html, '이미 종목별 상세 탭이 붙어 있다 -- 중복 실행 방지'

# ─────────────────────────────────────────── 1. CSS (기존 .tile/.card/.chip 재사용, 최소만 추가)
CSS = """
  /* ── 종목별 상세 (2026-09-03 추가) ── */
  .dtoolbar { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin:0 0 12px; }
  .dtoolbar input[type=search] { font-family:inherit; font-size:12.5px; padding:6px 11px;
    border:1px solid var(--border); border-radius:8px; background:var(--surface-1);
    color:var(--text-primary); min-width:180px; }
  .dgrid { display:grid; grid-template-columns:repeat(auto-fill,minmax(268px,1fr)); gap:10px; }
  .dcard { background:var(--surface-1); border:1px solid var(--border); border-radius:12px;
    padding:13px 15px; display:flex; flex-direction:column; gap:6px; }
  .dcard .dhead { display:flex; justify-content:space-between; align-items:baseline; gap:6px; }
  .dcard .dtk { font-size:14px; font-weight:720; }
  .dcard .dnm { font-size:11.5px; color:var(--text-muted); }
  .dcard .drow { display:flex; justify-content:space-between; gap:8px; font-size:11.5px;
    color:var(--text-secondary); }
  .dcard .drow b { color:var(--text-primary); font-weight:640; }
  .dbadge { display:inline-block; font-size:10.5px; font-weight:700; padding:1.5px 7px;
    border-radius:999px; border:1px solid var(--border); }
  .dcard .dnote { font-size:11px; color:var(--text-secondary); line-height:1.45;
    border-top:1px solid var(--border); padding-top:6px; margin-top:2px; }
  .dcard.watch { border-style:dashed; }
  .dempty { grid-column:1/-1; text-align:center; color:var(--text-muted); font-size:12.5px; padding:24px; }
"""
html = html.replace("</style>", CSS + "</style>", 1)

# ─────────────────────────────────────────── 2. 탭바에 버튼 추가
NEW_BTN = ('  <button role="tab" data-pane="detail" aria-selected="false" '
           'title="종목 하나하나를 카드로 — 주요통계·재무건전성·가격모멘텀 (1단계, 2026-09-03)">'
           '종목별 상세</button>\n  <span class="hint" id="tabHint">')
assert html.count('  <span class="hint" id="tabHint">') == 1
html = html.replace('  <span class="hint" id="tabHint">', NEW_BTN, 1)

# ─────────────────────────────────────────── 3. 탭 전환 JS -- 하드코딩된 배열 두 곳에 'detail' 추가
assert "['ov','queue','audit','quant']" in html
html = html.replace("['ov','queue','audit','quant']", "['ov','queue','audit','quant','detail']", 1)
assert "quant: '아직 매매 판단에는 안 씁니다 — 백테스트 준비 상태 점검용'" in html
html = html.replace(
    "quant: '아직 매매 판단에는 안 씁니다 — 백테스트 준비 상태 점검용'",
    "quant: '아직 매매 판단에는 안 씁니다 — 백테스트 준비 상태 점검용',\n"
    "    detail: '종목 하나하나의 주요통계·재무건전성·가격모멘텀 — 1단계, 뉴스·기술분석은 다음 단계'",
    1)

# ─────────────────────────────────────────── 4. 종목별 상세 탭 본문 -- pane-quant 닫힘 직후에 삽입
PANE = """
<section class="pane" id="pane-detail" hidden>

<div class="warn">
  <b>1단계(주요통계·재무건전성·가격모멘텀) + 2단계(적정가치)</b>가 반영됐습니다. 뉴스·기술분석(RSI/MACD)·
  애널리스트 의견 세분화는 다음 단계로 남겨 뒀습니다(아래 안내 참고). <b>새 숫자를 지어내지 않았습니다</b> --
  채점종목(51)의 판정·건전성등급·핵심배수는 사람이 SEC 원문을 읽고 손으로 매긴 값을 그대로 옮긴 것이고,
  관심종목(13)은 SEC 정기보고 대상이 아니라서 애초에 같은 방식이 적용되지 않습니다 -- 그 칸은 "SEC 비대상"으로
  정직하게 비워 뒀습니다. 적정가치는 두 갈래입니다 -- 15종목은 종목당 수백 줄짜리 수작업 DCF(정밀도 우선),
  나머지 29종목은 그레이엄 넘버(√22.5×EPS×BVPS) 공식값(성장률·할인율 가정 없음, 보수적) -- 카드마다 어느
  쪽인지 표시했습니다. 적자·자본잠식 9종목은 이 공식 자체가 성립하지 않아, 신규 OII·CRCL·신규8(INSM·AMZN·
  GOOGL·TSLA·RVMD) 7종목은 이번 세션 Alpha Vantage 데이터 자체가 없어 각각 "산출불가"로 정직하게 비워 뒀습니다.
</div>

<div class="dtoolbar">
  <button class="dfilt" data-flt="all" aria-pressed="true">전체 __NTOTAL__</button>
  <button class="dfilt" data-flt="scored" aria-pressed="false">채점종목 __NSCORED__</button>
  <button class="dfilt" data-flt="watchlist" aria-pressed="false">관심종목 __NWATCH__</button>
  <span class="sep" style="width:1px;height:20px;background:var(--border)"></span>
  <input type="search" id="dSearch" placeholder="티커·종목명 검색">
</div>

<div class="dgrid" id="dGrid"></div>

<div class="pend" style="margin-top:16px">
  <b>다음 단계로 남긴 것</b><br><br>
  <b>뉴스 및 분석</b> -- 자동화가 아직 없습니다. Alpha Vantage 뉴스감성 연동 예정.<br>
  <b>기술 분석(RSI·MACD 등)</b> -- 코드가 아직 없습니다. Alpha Vantage 기술지표 API 연동 예정.<br>
  <b>관심종목(13종목 중 미채점분)의 가격 모멘텀</b> -- 50일선 데이터는 Google Sheets(관심종목 시트)에만
  있고 이 파이프라인에는 아직 안 들어옵니다.<br>
  <b>관심종목(13종목 중 미채점분)의 재무건전성·적정가치</b> -- SEC 비대상이라 아직 없습니다. 각사 공식
  공시(한국 DART·일본 EDINET·영국·스위스 등)를 직접 확인해 채점종목과 동일한 절차로 편입하는 작업을
  진행 중입니다(지금까지 13종목 전부 편입 완료 -- 이 안내는 남은 자동화 격차를 뜻합니다).<br>
  <b>애널리스트 투자의견 세분화</b> -- 지금은 숫자 하나(목표가 대비 여력%)뿐입니다. 매수/보유/매도 분포 같은
  세부 항목은 다음 단계입니다.
</div>

</section>
"""
# ★ 2026-09-08 밤 — 심층분석 색인의 「그림 트랙」 카드(build_deep_card.py 산출물)를 검색 도구 위에 끼운다.
#   이 탭이 종목별 심층분석 결과를 보여 주는 곳이므로, 그 진척(커버리지·신선도·두 점수 대조)도 같은 탭 머리에 온다.
#   파일이 없으면 아무것도 안 끼운다 — 카드 없이도 탭은 그대로 돈다.
_deep_p = '/home/claude/deep_card.html'
if __import__('os').path.exists(_deep_p):
    PANE = PANE.replace('<div class="dtoolbar">',
                        open(_deep_p, encoding='utf-8').read() + '\n<div class="dtoolbar">', 1)

PANE = (PANE.replace('__NTOTAL__', str(DETAIL['n_total']))
             .replace('__NSCORED__', str(DETAIL['n_scored']))
             .replace('__NWATCH__', str(DETAIL['n_watchlist'])))
ANCHOR_CLOSE = '<section class="pane" id="pane-quant"'
idx = html.index(ANCHOR_CLOSE)
close_idx = html.index('\n</section>\n', idx) + len('\n</section>\n')
html = html[:close_idx] + PANE + html[close_idx:]

# ─────────────────────────────────────────── 5. 렌더 JS -- buildFilter(); renderAll(); 뒤에 얹는다
DETAIL_JS = """
  // ── 종목별 상세 렌더 (2026-09-03 추가) ──
  var DETAIL = __DETAILJSON__;
  var DFLT = 'all';
  function dEsc(x){ return String(x==null?'':x).replace(/[&<>"']/g,function(c){
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
  function dFmtNum(v,d){ return (v===null||v===undefined)?'—':(+v).toFixed(d==null?1:d); }
  var HEALTH_COLOR = {A:'--good',B:'--s1',C:'--warning',D:'--serious',F:'--critical'};
  function scoreColor(s){
    if(s===null||s===undefined) return '--text-muted';
    return s>=7?'--good':s>=5?'--s1':s>=3.5?'--warning':'--critical';
  }
  function dCard(t,v){
    var isWatch = v.type==='watchlist';
    var name = isWatch ? (v.name_ko||v.name) : v.name;
    var basket = v.basket || '';
    var body = '';
    if(!isWatch){
      var hg = v.health_grade;
      var hcol = hg && HEALTH_COLOR[hg] ? HEALTH_COLOR[hg] : '--text-muted';
      body += '<div class="drow"><span>판정</span><b>'+dEsc(v.verdict||'—')+'</b></div>';
      body += '<div class="drow"><span>투자점수</span><b style="color:var('+scoreColor(v.score)+')">'
        +dFmtNum(v.score)+' / 10</b></div>';
      body += '<div class="drow"><span>재무건전성</span>'
        +(hg ? '<span class="dbadge" style="color:var('+hcol+');border-color:var('+hcol+')">'
              +dEsc(hg)+' ('+dFmtNum(v.health_points,0)+'점)</span>'
              : '<span class="dbadge">SEC 비대상</span>')+'</div>';
      if(v.key_multiple) body += '<div class="drow"><span>핵심배수</span><b style="text-align:right">'
        +dEsc(v.key_multiple)+'</b></div>';
      body += '<div class="drow"><span>기준가</span><b>'+dFmtNum(v.price,2)+' ('+dEsc(v.price_date||'—')+')</b></div>';
      // 2026-09-08 — 스킬 심층분석(deep_analysis_index.csv). 투자점수와 산식이 다르므로 나란히 두되 섞지 않는다.
      if(v.deep_analysis){
        var daStale = v.deep_analysis.indexOf('⚠만료')===0;
        body += '<div class="drow"><span>스킬 심층분석</span><b style="text-align:right;color:var('+(daStale?'--warning':'--text-primary')+')">'
          +(v.skill_score?'스킬 '+dEsc(v.skill_score)+'/10 · ':'')+dEsc(v.deep_analysis)+'</b></div>';
      }
      var val = v.valuation;
      if(val && val.method==='manual_dcf'){
        body += '<div class="drow"><span>적정가치</span><span class="dbadge" style="color:var(--good);border-color:var(--good)">수작업 DCF 있음</span></div>';
      } else if(val && val.method==='graham_formula'){
        if(val.fair_value!=null){
          var vup = val.upside_pct;
          var vupCol = vup==null ? '--text-muted' : (vup>=0 ? '--s1' : '--s2');
          body += '<div class="drow"><span>적정가치(공식형)</span><b>'+dFmtNum(val.fair_value,2)
            +(vup!=null?' <span style="color:var('+vupCol+')">('+(vup>0?'+':'')+vup+'%)</span>':'')+'</b></div>';
        } else {
          body += '<div class="drow"><span>적정가치(공식형)</span><span class="dbadge">산출불가</span></div>';
        }
      }
      /* ★ 2026-09-05: 워크북 목표주가 + 신선도 배지. 값은 워크북 그대로, 여력은 여기서 계산하지
         않는다 — 현재가 대비 여력은 통화·시점이 맞아야 성립하므로 2단계(시세 오버레이) 몫이다. */
      var wv = v.workbook_valuation;
      if(wv && wv.target_price!=null){
        var wcur = (wv.currency==='$'||wv.currency==='¥') ? wv.currency : '';
        var wsuf = (wv.currency==='원'||wv.currency==='엔') ? wv.currency : '';
        var wdec = (wv.currency==='$') ? 2 : 0;
        body += '<div class="drow"><span>목표주가(워크북)</span><b>'+wcur+dFmtNum(wv.target_price,wdec)+wsuf
          +(wv.horizon_m!=null?' <span style="color:var(--text-muted)">· '+wv.horizon_m+'개월</span>':'')+'</b></div>';
        if(wv.upside_now){
          var upTxt = wv.upside_now, upPos = upTxt.indexOf('+')===0;
          body += '<div class="drow"><span>현재가 여력</span><b style="color:var('+(upPos?'--s1':'--s2')+')">'
            +dEsc(upTxt)+'</b></div>';
        }
        if(wv.price_drift) body += '<div class="drow"><span>기준가 대비 시세</span><b>'+dEsc(wv.price_drift)+'</b></div>';
        var stg = wv.stage||'', badgeCol = (stg==='신선'||stg==='') ? '--text-muted' : '--warn';
        var fresh = (wv.price_ref_date||'—')+' 기준'+(wv.age_days!=null?' · '+wv.age_days+'일':'');
        if(stg && stg!=='신선') fresh = '⚠ '+stg+' · '+fresh;
        if(wv.price_comparable===false) fresh += ' · 통화불일치';
        body += '<div class="drow"><span>밸류신선도</span><span class="dbadge" style="color:var('+badgeCol
          +');border-color:var('+badgeCol+')">'+dEsc(fresh)+'</span></div>';
      }
      var notes = [];
      if(wv && wv.event) notes.push('밸류 이벤트: '+wv.event);
      if(wv && wv.price_comparable===false) notes.push('워크북 통화와 시세 피드 통화가 달라 현재가 대비 여력은 계산하지 않습니다(환산하지 않음) — price_keys.json 참고');
      if(val && val.method==='graham_formula') notes.push('적정가치는 그레이엄 넘버(√22.5×EPS×BVPS) — 성장률·할인율 가정 없는 보수적 공식값, 수작업 DCF와 다른 산식');
      if(v.recent_opinion) notes.push('최근의견: '+v.recent_opinion);
      if(v.recent_change) notes.push('최근변화: '+v.recent_change);
      if(v.filing_alert) notes.push('공시신호: '+v.filing_alert);
      if(v.weekly_watch) notes.push('주간관측: '+v.weekly_watch);
      if(v.prediction_check) notes.push('예측정확도: '+v.prediction_check);
      if(notes.length) body += '<div class="dnote">'+dEsc(notes.join(' · '))+'</div>';
    } else {
      body += '<div class="drow"><span>거래소</span><b>'+dEsc(v.exchange||'—')+'</b></div>';
      if(v.researched && v.health_grade){
        var whg = v.health_grade, whcol = HEALTH_COLOR[whg] ? HEALTH_COLOR[whg] : '--text-muted';
        body += '<div class="drow"><span>재무건전성</span><span class="dbadge" style="color:var('+whcol+');border-color:var('+whcol+')">'
          +dEsc(whg)+' ('+dFmtNum(v.health_points,0)+'점, '+dEsc(v.health_items_scored||'')+')</span></div>';
      } else {
        body += '<div class="drow"><span>재무건전성·투자점수</span><span class="dbadge">SEC 비대상</span></div>';
      }
      body += '<div class="drow"><span>기준가</span><b>'+dFmtNum(v.price,0)+' ('+dEsc(v.price_date||'—')+')</b></div>';
      if(v.target_price!=null){
        var up = v.target_upside_pct;
        var upCol = up==null ? '--text-muted' : (up>=0 ? '--s1' : '--s2');
        body += '<div class="drow"><span>목표가(애널리스트)</span><b>'+dFmtNum(v.target_price,0)
          +(up!=null?' <span style="color:var('+upCol+')">('+(up>0?'+':'')+up+'%)</span>':'')+'</b></div>';
      }
      if(v.researched && v.researched_valuation){
        var rv = v.researched_valuation, rup = rv.upside_pct;
        if(rv.fair_value!=null){
          var rupCol = rup==null ? '--text-muted' : (rup>=0 ? '--s1' : '--s2');
          body += '<div class="drow"><span>적정가치(공식형)</span><b>'+dFmtNum(rv.fair_value,0)
            +(rup!=null?' <span style="color:var('+rupCol+')">('+(rup>0?'+':'')+rup+'%)</span>':'')+'</b></div>';
        } else {
          body += '<div class="drow"><span>적정가치(공식형)</span><span class="dbadge">산출불가</span></div>';
        }
      }
      /* ★ 2026-09-05: 관심종목(원화·엔화 워크북 14종목 + ARQQ)도 같은 배지를 단다.
         애널리스트 목표가와 워크북 목표주가는 다른 값이므로 라벨을 분리해 나란히 보여준다. */
      var wv2 = v.workbook_valuation;
      if(wv2 && wv2.target_price!=null){
        var w2cur = (wv2.currency==='$'||wv2.currency==='¥') ? wv2.currency : '';
        var w2suf = (wv2.currency==='원'||wv2.currency==='엔') ? wv2.currency : '';
        var w2dec = (wv2.currency==='$') ? 2 : 0;
        body += '<div class="drow"><span>목표주가(워크북)</span><b>'+w2cur+dFmtNum(wv2.target_price,w2dec)+w2suf
          +(wv2.horizon_m!=null?' <span style="color:var(--text-muted)">· '+wv2.horizon_m+'개월</span>':'')+'</b></div>';
        if(wv2.upside_now){
          var up2 = wv2.upside_now, up2Pos = up2.indexOf('+')===0;
          body += '<div class="drow"><span>현재가 여력</span><b style="color:var('+(up2Pos?'--s1':'--s2')+')">'
            +dEsc(up2)+'</b></div>';
        }
        if(wv2.price_drift) body += '<div class="drow"><span>기준가 대비 시세</span><b>'+dEsc(wv2.price_drift)+'</b></div>';
        var stg2 = wv2.stage||'', bc2 = (stg2==='신선'||stg2==='') ? '--text-muted' : '--warn';
        var fr2 = (wv2.price_ref_date||'—')+' 기준'+(wv2.age_days!=null?' · '+wv2.age_days+'일':'');
        if(stg2 && stg2!=='신선') fr2 = '⚠ '+stg2+' · '+fr2;
        if(wv2.price_comparable===false) fr2 += ' · 통화불일치';
        body += '<div class="drow"><span>밸류신선도</span><span class="dbadge" style="color:var('+bc2
          +');border-color:var('+bc2+')">'+dEsc(fr2)+'</span></div>';
      }
      var wnotes = [];
      if(wv2 && wv2.event) wnotes.push('밸류 이벤트: '+wv2.event);
      if(v.researched) wnotes.push('심층분석 완료('+(v.researched_on||'')+') — '+(v.research_method||''));
      if(v.note) wnotes.push(v.note);
      if(wnotes.length) body += '<div class="dnote">'+dEsc(wnotes.join(' · '))+'</div>';
    }
    return '<div class="dcard'+(isWatch?' watch':'')+'" data-type="'+v.type+'" '
      +'data-q="'+dEsc((t+' '+name+' '+(v.name_ko||'')).toLowerCase())+'">'
      +'<div class="dhead"><span class="dtk">'+dEsc(t)+'</span><span class="dnm">'+dEsc(basket)+'</span></div>'
      +'<div class="dnm">'+dEsc(name)+'</div>'+body+'</div>';
  }
  function renderDetail(){
    var grid = document.getElementById('dGrid');
    if(!grid) return;
    var q = (document.getElementById('dSearch').value||'').toLowerCase().trim();
    var cards = Object.keys(DETAIL.tickers).sort().map(function(t){
      return {t:t, v:DETAIL.tickers[t]};
    }).filter(function(x){
      if(DFLT!=='all' && x.v.type!==DFLT) return false;
      if(q && (x.t+' '+(x.v.name||'')+' '+(x.v.name_ko||'')).toLowerCase().indexOf(q)<0) return false;
      return true;
    });
    grid.innerHTML = cards.length ? cards.map(function(x){ return dCard(x.t,x.v); }).join('')
      : '<div class="dempty">검색·필터 조건에 맞는 종목이 없습니다.</div>';
  }
  document.querySelectorAll('.dfilt').forEach(function(b){
    b.onclick = function(){
      document.querySelectorAll('.dfilt').forEach(function(x){ x.setAttribute('aria-pressed', x===b); });
      DFLT = b.dataset.flt; renderDetail();
    };
  });
  var dSearchEl = document.getElementById('dSearch');
  if(dSearchEl) dSearchEl.addEventListener('input', renderDetail);
  renderDetail();
"""
DETAIL_JS = DETAIL_JS.replace('__DETAILJSON__', json.dumps(DETAIL, ensure_ascii=False))

ANCHOR2 = "  buildSliders(); refresh();\n})();"
n = html.count(ANCHOR2)
assert n == 1, 'buildSliders(); refresh(); 앵커를 못 찾음(또는 중복) -- build_ops_dash.py 구조가 바뀌었을 수 있음'
# 메인 IIFE가 끝나기(})();) 직전, 마지막 초기화 호출 뒤에 붙인다.
idx2 = html.index(ANCHOR2)
html = html[:idx2] + "  buildSliders(); refresh();\n" + DETAIL_JS + "\n})();" + html[idx2+len(ANCHOR2):]

open(SRC, 'w', encoding='utf-8').write(html)
print(f'종목별 상세 탭 추가 완료 -- {DETAIL["n_total"]}종목 (채점 {DETAIL["n_scored"]} · 관심종목 {DETAIL["n_watchlist"]}) → {SRC}')
print('길이', len(html), 'bytes')
