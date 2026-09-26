# -*- coding: utf-8 -*-
"""라이브 카드 — 게시된 화면이 열릴 때 스스로 Drive의 시트 산출물을 읽어 카드를 다시 그린다 (2026-09-26 신설).

★ 왜 이 파일이 생겼나
  시트→대시보드 구간은 지금까지 「⑧⑨ 내보내기 → Drive → 사람/Claude가 받아 주입 → 재게시」였다.
  예약작업 세션은 바탕화면도 비공개 레포도 1MB 정본도 못 만지므로 그 구간을 자동화할 수 없었다.
  이 파일은 그 구간 자체를 없앤다 — 화면이 열릴 때 보는 사람의 Google Drive 연결(아티팩트 mcp 능력)로
  positions_export.csv · gas_run_log.csv · sheet_export.csv 를 읽어 실제 보유·경고·시트 루틴·기준일 줄을 그린다.
  Drive의 세 파일은 GAS v5.15가 매 회차(2시간) 최신으로 유지한다 → 화면은 시트만큼 신선하다.

★ 무엇을 하고 무엇을 안 하나
  · 한다: 정본 HTML에 표식(LIVE_BLOCK)으로 감싼 스크립트 한 덩이를 넣는다(멱등). 기존 정적 카드
    (POSITIONS_CARD·POSWARN_CARD·LOOP_CARD)에 id를 붙여, 라이브 값이 오면 그 자리를 다시 그린다.
  · 안 한다: 새 계산 없음 — 시트가 낸 값을 그대로 놓는다(동일가중 대비 %p만 이 화면에서 뺀다, 기존과 같음).
    라이브가 안 되면(Drive 미연결·동의 거부·오류) 정적 카드를 그대로 두고 상단 줄에 그 사실만 적는다 —
    게시 시점 값을 새것처럼 꾸미지 않는다.
  · 「어느 판인가」를 항상 보인다: 시트 실행시각(as_of)·가격일·지표 커밋일·관심종목 반영본·Drive 읽은 시각.

사용:  python3 live_cards.py --inject <src.html> <out.html>
게시:  Artifact 도구에 capabilities={"mcp":{"servers":[{"server":"Google Drive","tools":["search_files","download_file_content"]}]}}
"""
import argparse, io, os, re, sys

BEGIN, END = '<!-- LIVE_BLOCK:BEGIN -->', '<!-- LIVE_BLOCK:END -->'
CARD_IDS = {'POSITIONS_CARD': 'liveCardPositions', 'POSWARN_CARD': 'liveCardWarn', 'LOOP_CARD': 'liveCardLoop'}

BLOCK = r'''<!-- LIVE_BLOCK:BEGIN -->
<style>
  .livebar{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;margin:8px 0 4px;padding:8px 12px;border-radius:8px;
    border:1px solid var(--border,rgba(127,127,127,.25));background:var(--surface-2,rgba(127,127,127,.06));font-size:11.5px;
    font-variant-numeric:tabular-nums;color:var(--text-primary)}
  .livebar .tag{font-weight:700;letter-spacing:.02em;padding:1px 7px;border-radius:999px;font-size:10.5px}
  .livebar .tag.on{background:var(--ok,#0ca30c);color:#fff}.livebar .tag.off{background:var(--text-muted,#888);color:#fff}
  .livebar .tag.err{background:var(--crit,#d03b3b);color:#fff}
  .livebar b{font-weight:700}.livebar .mut{color:var(--text-muted)}
  .livebar button{font:inherit;font-size:11px;padding:2px 8px;border-radius:6px;border:1px solid var(--border,rgba(127,127,127,.3));background:transparent;color:inherit;cursor:pointer}
  .livebadge{display:inline-block;margin-left:8px;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:700;background:var(--ok,#0ca30c);color:#fff;vertical-align:middle}
</style>
<script>
(function(){
  'use strict';
  var SERVER='Google Drive', FILES=['positions_export.csv','gas_run_log.csv','sheet_export.csv'];
  var bar=document.createElement('div'); bar.className='livebar'; bar.id='liveBar';
  var anchor=document.getElementById('dashStatus');
  if(anchor&&anchor.parentNode) anchor.parentNode.insertBefore(bar,anchor.nextSibling); else document.body.insertBefore(bar,document.body.firstChild);
  function setBar(html){ bar.innerHTML=html; }
  setBar('<span class="tag off">라이브</span><span class="mut">Drive 연결 확인 중 — 아래 카드는 게시 시점 값입니다.</span>');
  function esc(s){ return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];}); }
  function b64utf8(b){ var bin=atob(b), a=new Uint8Array(bin.length); for(var i=0;i<bin.length;i++)a[i]=bin.charCodeAt(i); return new TextDecoder('utf-8').decode(a).replace(/^﻿/,''); }
  function parseCsv(t){ var rows=[],row=[],f='',q=false; for(var i=0;i<t.length;i++){ var c=t[i];
      if(q){ if(c==='"'){ if(t[i+1]==='"'){f+='"';i++;} else q=false; } else f+=c; }
      else if(c==='"') q=true; else if(c===','){row.push(f);f='';} else if(c==='\n'){row.push(f);rows.push(row);row=[];f='';} else if(c!=='\r') f+=c; }
    if(f!==''||row.length){row.push(f);rows.push(row);} return rows; }
  function toObjs(rows){ if(!rows.length)return[]; var h=rows[0].map(function(x){return x.trim();}); return rows.slice(1).filter(function(r){return r.some(function(x){return x.trim()!=='';});}).map(function(r){var o={};h.forEach(function(k,i){o[k]=r[i]==null?'':r[i];});return o;}); }
  function num(x){ var v=parseFloat(String(x).replace(/,/g,'')); return isFinite(v)?v:null; }
  function fmtInt(x){ var v=num(x); return v==null?'—':Math.round(v).toLocaleString('en-US'); }
  function fmtPct(x,d){ var v=num(x); return v==null?'—':v.toFixed(d==null?1:d)+'%'; }
  function fmtGap(g){ var r=Math.round(g*10)/10; return (r===0?'0.0':(r>0?'+':'')+r.toFixed(1))+'%p'; }
  function days(iso,now){ var m=/^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso||'')); if(!m)return null; var d=new Date(+m[1],+m[2]-1,+m[3]); var n=new Date(now.getFullYear(),now.getMonth(),now.getDate()); return Math.round((n-d)/86400000); }
  function hhmm(ms){ var d=new Date(ms); return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')+' '+String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0'); }
  var FIX={needs_reauth:'Google Drive 연결이 만료됨 — claude.ai 설정 → 커넥터에서 다시 연결',server_not_connected:'이 계정에 Google Drive 커넥터가 없음 — claude.ai 설정 → 커넥터에서 추가',
           not_in_manifest:'이 화면에 Drive 접근이 허용되지 않음(거부됨) — 게시 시점 값으로 봅니다',blocked_by_policy:'조직 정책이 Drive 읽기를 막음',approval_required:'조직 정책상 호출마다 승인이 필요해 라이브 불가',
           selection_required:'Google Drive 커넥터가 둘 이상 — 하나를 고르면 라이브가 켜집니다',consent_required:'Drive 접근을 아직 허용하지 않음 — 다시 시도 시 묻습니다'};

  function renderPositions(rows, asof){
    var el=document.getElementById('liveCardPositions'); if(!el)return;
    if(!rows.length){ var t=el.querySelector('div'); if(t)t.insertAdjacentHTML('beforeend',' <span class="livebadge" style="background:var(--warning,#c98500)">라이브 · positions_export에 종목 0행</span>'); return; }
    var nav=num(rows[0].nav), cash=num(rows[0].cash), cashPct=num(rows[0].cash_pct); if(cashPct==null&&nav&&cash!=null)cashPct=cash/nav*100;
    var n=rows.length, eq=(100-(cashPct||0))/n;
    var tr=rows.map(function(r){ var w=num(r.weight_pct), p=num(r.pnl_pct);
      return '<tr><td style="text-align:left"><b>'+esc(r.ticker)+'</b></td><td style="font-variant-numeric:tabular-nums">'+fmtPct(w)+'</td>'+
      '<td style="font-variant-numeric:tabular-nums;color:var(--text-muted)">'+(w==null?'—':fmtGap(w-eq))+'</td><td style="font-variant-numeric:tabular-nums">'+fmtInt(r.market_value)+'</td>'+
      '<td style="font-variant-numeric:tabular-nums;color:'+(p==null?'inherit':(p<0?'var(--critical,var(--crit))':'var(--ok)'))+'">'+(p==null?'—':(p>0?'+':'')+p.toFixed(1)+'%')+'</td>'+
      '<td style="text-align:left;font-size:11px;color:var(--text-muted)">'+esc(r.price_src)+'</td></tr>'; }).join('');
    el.innerHTML='<div style="font-size:12px;color:var(--text-muted);font-weight:640;letter-spacing:.02em;margin-bottom:7px">실제 보유 · 시트(원장 → 보유현황 → 평가)에서 온 값 — 새로 계산하지 않았습니다<span class="livebadge">라이브 · Drive</span></div>'+
      '<div style="font-size:22px;font-weight:800;margin:0 0 6px">지금 무엇을 얼마나 들고 있나</div>'+
      '<div style="font-size:12px;color:var(--text-muted);margin:0 0 14px">'+esc(asof)+' 시트 실행 기준 · 보유 <b>'+n+'종목</b> · NAV <b>'+fmtInt(nav)+'</b> · 현금비중 <b>'+fmtPct(cashPct)+'</b><br>'+
      '아래 도넛·슬라이더는 <b>종목 수로 나눈 가상선</b>(동일가중)입니다. 이 표가 <b>실제</b>입니다.</div>'+
      '<div class="scroll"><table style="width:100%"><thead><tr><th style="text-align:left">티커</th><th>실제 비중</th><th>동일가중('+eq.toFixed(2)+'%) 대비<br><span style="font-weight:500;color:var(--text-muted);font-size:10.5px">현금 제외 '+(100-(cashPct||0)).toFixed(1)+'% ÷ '+n+'종목</span></th><th>평가금액</th><th>수익률</th><th style="text-align:left">가격 출처</th></tr></thead><tbody>'+tr+'</tbody></table></div>'+
      '<div style="font-size:11px;color:var(--text-muted);margin-top:12px">「동일가중 대비」만 이 화면에서 뺀 값입니다. 나머지는 전부 시트 값 그대로 — 출처 <code>positions_export.csv</code>(시트 ⑨, Drive에서 방금 읽음).</div>';
  }
  function renderWarn(rows, asof){
    var el=document.getElementById('liveCardWarn'); if(!el)return;
    var w=rows.filter(function(r){return String(r.warning||'').trim()!=='';});
    var tr=w.length?w.map(function(r){return '<tr><td style="text-align:left"><b>'+esc(r.ticker)+'</b></td><td style="font-variant-numeric:tabular-nums">'+fmtPct(r.weight_pct)+'</td><td style="text-align:left">'+esc(r.warning)+'</td></tr>';}).join('')
      :'<tr><td colspan="3" style="text-align:left;color:var(--text-muted)">열린 경고 없음</td></tr>';
    el.innerHTML='<div style="font-size:12px;color:var(--text-muted);font-weight:640;letter-spacing:.02em;margin-bottom:7px">시트 경고 · 보유현황 「경고」 열 그대로 (킬 기준 · 포지션 상한 · 추세 이탈 · 코어 게이트)<span class="livebadge">라이브 · Drive</span></div>'+
      '<div style="font-size:19px;font-weight:800;margin:0 0 6px">지금 열려 있는 경고 '+w.length+'건</div>'+
      '<div style="font-size:12px;color:var(--text-muted);margin:0 0 12px">이 줄들은 <b>실제로 들고 있는 종목</b>에 대한 것입니다 — <b>행동 대기열</b>입니다. 자동 매도는 하지 않습니다. '+esc(asof)+' 시트 실행 기준</div>'+
      '<div class="scroll"><table style="width:100%"><thead><tr><th style="text-align:left">티커</th><th>비중</th><th style="text-align:left">경고</th></tr></thead><tbody>'+tr+'</tbody></table></div>';
  }
  function lastOf(log, fn, pred){ for(var i=log.length-1;i>=0;i--){ var r=log[i]; if(r['함수']===fn && (!pred||pred(r))) return r; } return null; }
  function renderLoop(log, now){
    var el=document.getElementById('liveCardLoop'); if(!el)return;
    var old=document.getElementById('liveSheetRoutines'); if(old)old.remove();
    var defs=[
      ['전체 순서대로 실행 (runAll · 2시간 트리거)','runChecks',null,1],
      ['GitHub → Drive 지표 동기화 (v5.15 ⓪)','syncFromGithub_',function(r){return /^지표/.test(r['상세']||'');},1],
      ['관심종목 반영 (v5.15.1 반영본 대조)','refreshWatchlist',function(r){return r['결과']==='OK';},7],
      ['보유현황 내보내기 ⑨ (이 화면의 실제 보유)','exportPositions_',null,1],
      ['경고 확인·메일 ⑦','checkAndEmailWarnings',null,1],
      ['원장 스냅샷 (dailySnapshot)','dailySnapshot',null,1]];
    var tr=defs.map(function(d){ var r=lastOf(log,d[1],d[2]); var t=r?String(r['시각']):''; var ag=r?days(t,now):null;
      var st=r?(ag!=null&&ag>d[3]?['밀림','var(--crit,#d03b3b)']:['정상','var(--ok,#0ca30c)']):['기록없음','var(--text-muted)'];
      return '<tr><td style="text-align:left"><b>'+esc(d[0])+'</b><br><span style="font-size:11px;color:var(--text-muted)">'+(r?esc(r['결과']+' · '+r['상세']).slice(0,90):'gas_run_log에 기록 없음')+'</span></td><td>'+esc(t||'—')+'</td><td style="font-variant-numeric:tabular-nums">'+(ag==null?'':ag+'일')+'</td><td style="color:'+st[1]+';font-weight:700">'+st[0]+'</td></tr>'; }).join('');
    var box=document.createElement('div'); box.id='liveSheetRoutines'; box.style.cssText='margin:0 0 14px;padding:12px 14px;border-radius:8px;border:1px solid var(--border,rgba(127,127,127,.25))';
    box.innerHTML='<div style="font-size:12px;font-weight:700;margin-bottom:6px">시트 쪽 루틴 — Drive의 gas_run_log.csv를 방금 읽어 대조<span class="livebadge">라이브</span></div>'+
      '<div class="scroll"><table style="width:100%"><thead><tr><th style="text-align:left">루틴 · 마지막 기록</th><th>마지막</th><th>경과</th><th>상태</th></tr></thead><tbody>'+tr+'</tbody></table></div>'+
      '<div style="font-size:11px;color:var(--text-muted);margin-top:8px">아래 표(파이프라인·예약작업 쪽)는 게시 시점 값입니다 — 그쪽 파일은 이 화면이 못 읽습니다. 「기록없음」은 정상이 아닙니다.</div>';
    var intro=el.querySelector('.scroll'); if(intro) el.insertBefore(box,intro); else el.appendChild(box);
  }
  function summary(log, sheet, pos, readAt){
    var runAll=lastOf(log,'runChecks'), sync=lastOf(log,'syncFromGithub_',function(r){return /^지표/.test(r['상세']||'');}), wl=lastOf(log,'refreshWatchlist',function(r){return r['결과']==='OK';});
    var px=''; sheet.forEach(function(r){ var d=String(r['가격일']||''); if(d>px)px=d; });
    var commit=sync?(/커밋 (\d{4}-\d{2}-\d{2})/.exec(sync['상세']||'')||[])[1]:null; var wls=wl?(/(\d{4}-\d{2}-\d{2})T/.exec(wl['상세']||'')||[])[1]:null;
    var asof=pos.length?pos[0].as_of:(runAll?runAll['시각']:'');
    setBar('<span class="tag on">라이브</span>'+
      '<span>시트 실행 <b>'+esc(asof||'—')+'</b></span><span>가격일 <b>'+esc(px||'—')+'</b> <span class="mut">('+sheet.length+'행)</span></span>'+
      '<span>지표 커밋 <b>'+esc(commit||'확인불가')+'</b></span><span>관심종목 반영 <b>'+esc(wls||(wl?'확인불가':'기록없음'))+'</b></span>'+
      '<span class="mut">Drive 읽음 '+hhmm(readAt)+'</span><button type="button" id="liveReload">다시 읽기</button>');
    var b=document.getElementById('liveReload'); if(b)b.onclick=function(){ run(true); };
    return asof;
  }
  var mcp=null;
  function fail(code,msg){ var fix=FIX[code]||('Drive 읽기 실패('+esc(code)+') — 게시 시점 값으로 봅니다'); setBar('<span class="tag err">라이브 아님</span><span>'+fix+'</span><span class="mut">'+esc(msg||'')+'</span><button type="button" id="liveReload">다시 시도</button>'); var b=document.getElementById('liveReload'); if(b)b.onclick=function(){run(true);}; }
  function run(force){
    setBar('<span class="tag off">라이브</span><span class="mut">Drive에서 읽는 중…</span>');
    var q=FILES.map(function(f){return "title = '"+f+"'";}).join(' or ');
    mcp.callTool(SERVER,'search_files',{query:q,excludeContentSnippets:true},{cache:{staleTime:force?0:120000,refresh:!!force}}).then(function(res){
      var files=(res.payload&&res.payload.files)||[]; var byT={}; files.forEach(function(f){ if(!byT[f.title]||f.modifiedTime>byT[f.title].modifiedTime) byT[f.title]=f; });
      var missing=FILES.filter(function(f){return !byT[f];});
      return Promise.all(FILES.map(function(f){ if(!byT[f])return null; return mcp.callTool(SERVER,'download_file_content',{fileId:byT[f].id},{cache:{staleTime:force?0:300000,refresh:!!force}}).then(function(r){ return toObjs(parseCsv(b64utf8(r.payload.content))); }); })).then(function(arr){
        var now=new Date(), readAt=Date.now();
        var pos=arr[0]||[], log=arr[1]||[], sheet=arr[2]||[];
        var asof=summary(log,sheet,pos,readAt);
        if(arr[0])renderPositions(pos,asof); if(arr[0])renderWarn(pos,asof); if(arr[1])renderLoop(log,now);
        if(missing.length) bar.insertAdjacentHTML('beforeend','<span class="tag err">Drive에 없음: '+esc(missing.join(', '))+'</span>');
      });
    }).catch(function(e){ fail(e&&e.code, e&&e.message); });
  }
  function boot(){ if(!(window.claude&&typeof window.claude.use==='function')){ setBar('<span class="tag off">라이브 아님</span><span class="mut">게시 시점 값 — 이 화면은 claude.ai 밖에서 열렸습니다.</span>'); return; }
    window.claude.use('mcp').then(function(m){ if(!m){ setBar('<span class="tag off">라이브 아님</span><span class="mut">이 보기에서는 Drive를 읽을 수 없습니다 — 게시 시점 값입니다.</span>'); return; } mcp=m; run(false); }); }
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded',boot); else boot();
})();
</script>
<!-- LIVE_BLOCK:END -->
'''

def inject(src):
    s = src
    # 1) 카드 id — 표식 바로 다음 <div class="card" 에 id를 붙인다(이미 있으면 그대로)
    for mark, cid in CARD_IDS.items():
        b = s.find(f'<!-- {mark}:BEGIN -->')
        if b < 0: continue
        d = s.find('<div class="card"', b)
        if d < 0: continue
        if f'id="{cid}"' in s[b:d+400]: continue
        s = s[:d] + f'<div class="card" id="{cid}"' + s[d+len('<div class="card"'):]
    # 2) 라이브 블록 — 있으면 갈아 끼우고 없으면 </body> 앞에
    i, j = s.find(BEGIN), s.find(END)
    if i >= 0 and j > i:
        s = s[:i] + BLOCK.strip() + s[j+len(END):]
    else:
        k = s.rfind('</body>')
        s = s[:k] + BLOCK + s[k:] if k >= 0 else s + BLOCK
    return s

def check(s):
    ok = True
    for mark, cid in CARD_IDS.items():
        n = s.count(f'id="{cid}"'); print(('  OK ' if n == 1 else '  NG ') + f'{mark} → id={cid} ×{n}'); ok &= n == 1
    n = s.count(BEGIN); print(('  OK ' if n == 1 else '  NG ') + f'LIVE_BLOCK ×{n}'); ok &= n == 1
    return ok

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--inject', action='store_true'); ap.add_argument('src'); ap.add_argument('out')
    a = ap.parse_args()
    s = io.open(a.src, encoding='utf-8').read()
    out = inject(s)
    try:  # 다른 주입기와 같은 규칙 — DASH_STATUS.injections에 무엇을 언제 붙였는지 남긴다(있으면 갱신)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dash_stamp import stamp
        out, _ = stamp(out, 'live_cards', '라이브 카드(실제 보유·경고·시트 루틴·기준일 줄) — 열릴 때 Drive 직접 읽기')
    except Exception as e:
        print('  주의 dash_stamp 실패 —', e)
    io.open(a.out, 'w', encoding='utf-8').write(out)
    print(f'→ {a.out}'); sys.exit(0 if check(out) else 1)
