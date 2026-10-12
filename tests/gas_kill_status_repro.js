// GAS 킬상태 판정 — 「발동」 부분 일치가 미발동 · 확인 대기 등을 킬로 세는지 본다(2026-10-12, v7.1).
// tests/test_gas_v71.py가 node로 부른다. 인자: <전체 교체판 gs> [--strict]
//   통째로 실은 v7.0 / v7.1 위에서 **진짜** shannonRefresh(섀넌리밸런싱 「지금 조치」) · shannonReview_(섀넌검토 「킬 상태」 · 수량 ·
//   머리 「킬 보류 n」) · runChecks(검증 「섀넌 대상 종목이 … 킬 발동이 아니다」) · paintSignals_(지표 킬상태 글자색)를 돌린다.
//   상태마다 한 종목씩, 킬상태 칸은 9an층(s9an_signals.kill_cell)이 쓰는 모양 「<머리> — K1 <상태>」 그대로다.
//   기본: 표만 찍는다(종료코드 0). --strict: 「킬은 머리가 정확히 발동일 때만」을 검사한다(틀리면 종료코드 1).
const fs=require('fs');
const SRC=fs.readFileSync(process.argv[2],'utf8'), STRICT=process.argv.includes('--strict');
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};

// ── 가짜 Apps Script (tests/gas_v67_check.js와 같은 모양 + 글자색 · 굵기) ──
class Sheet{
  constructor(name){this.name=name;this.v=[];this.fmt={};this.color={};this.weight={};}
  cell(r,c){while(this.v.length<r)this.v.push([]);const row=this.v[r-1];while(row.length<c)row.push('');return row;}
  width(){return Math.max(1,...this.v.map(r=>r.length));}
  getLastRow(){for(let i=this.v.length;i>0;i--)if(this.v[i-1].some(x=>x!==''&&x!==null))return i;return 0;}
  getLastColumn(){return this.width();}
  getMaxRows(){return Math.max(this.v.length,1000);} getMaxColumns(){return Math.max(this.width(),26);}
  getDataRange(){const n=this.getLastRow(),w=this.width();return this.getRange(1,1,Math.max(n,1),w);}
  getRange(r,c,nr,nc){
    if(typeof r==='string'){const m=/^([A-Z])(\d+)$/.exec(r);c=m[1].charCodeAt(0)-64;r=+m[2];}
    nr=nr||1;nc=nc||1;const sh=this;
    const each=(a,f)=>a.forEach((row,i)=>row.forEach((x,j)=>f(r+i,c+j,x)));
    const rg={
      getValues:()=>{const out=[];for(let i=0;i<nr;i++){const row=sh.v[r-1+i]||[];out.push(Array.from({length:nc},(_,j)=>row[c-1+j]===undefined?'':row[c-1+j]));}return out;},
      getValue:()=>rg.getValues()[0][0],
      setValues:a=>{if(a.length!==nr||a.some(x=>x.length!==nc))throw new Error('setValues 크기 '+a.length+'x'+(a[0]||[]).length+' ≠ '+nr+'x'+nc);
        each(a,(i,j,x)=>{sh.cell(i,j)[j-1]=x;});return rg;},
      setValue:x=>{sh.cell(r,c)[c-1]=x;return rg;},
      setFontWeight:()=>rg,setFontSize:()=>rg,setFontColor:()=>rg,setDataValidation:()=>rg,setNote:()=>rg,setNumberFormat:()=>rg,
      setFontColors:a=>{each(a,(i,j,x)=>{sh.color[i+':'+j]=x;});return rg;},
      setFontWeights:a=>{each(a,(i,j,x)=>{sh.weight[i+':'+j]=x;});return rg;},
      setBackgrounds:()=>rg,
      setBackground:b=>{for(let i=0;i<nr;i++)sh.fmt[(r+i)+':'+c]=b;return rg;}
    };return rg;}
  clear(){this.v=[];}
  setFrozenRows(){}
  appendRow(a){this.v.splice(this.getLastRow(),0,a.slice());}
  insertRowsBefore(r,n){this.v.splice(r-1,0,...Array.from({length:n},()=>[]));}
  deleteRows(){}
}
const sheets={};
const SS={getSheetByName:n=>sheets[n]||null,insertSheet:n=>(sheets[n]=new Sheet(n)),getSpreadsheetTimeZone:()=>'Asia/Seoul',toast:()=>{}};
let TODAY='2026-11-02';                                   // 정기일(매월 첫 평일) — 모든 종목이 밴드 기준으로 조정 대상이 된다
const Utilities={formatDate:(d,tz,f)=>f==='yyyy-MM-dd'?TODAY:TODAY+' 10:00'};
const docProps={}, scriptProps={};
const store=o=>({getProperty:k=>k in o?o[k]:null,setProperty:(k,v)=>{o[k]=v;},getProperties:()=>Object.assign({},o),deleteProperty:k=>{delete o[k];}});
const PropertiesService={getDocumentProperties:()=>store(docProps),getScriptProperties:()=>store(scriptProps)};
const SpreadsheetApp={getActiveSpreadsheet:()=>SS,newDataValidation:()=>{const b={requireValueInList:()=>b,setAllowInvalid:()=>b,build:()=>({})};return b;}};
const Logger={log:()=>{}};

// ── 통째로 싣기 — 함수 선언은 끌어올려지고 같은 이름은 마지막이 이긴다(Apps Script와 같다) ──
eval(SRC);
const auditLog=[];
audit_=(fn,res,d)=>auditLog.push([fn,res,String(d)]);
githubPat_=()=>null;
metricsMap_=()=>({map:{}});

// ── 상태마다 한 종목 — 킬상태 칸은 9an층 모양 「<머리> — K1 <상태>」 ──
// 「확인 대기(새 분기 없음)」 · 「발동 아님」은 kill_check 상태 목록 밖이지만 사람이 손으로 쓸 수 있는 글자라 같이 본다.
const CASES=[
  ['KA','발동 — K1 발동',                         true ],
  ['KB','미발동 — K1 미발동',                     false],
  ['KC','확인 대기 — K1 확인 대기',               false],
  ['KD','확인 대기(새 분기 없음) — K1 확인 대기',  false],
  ['KE','근접 — K1 근접 · K2 미발동',             false],
  ['KF','판정불가 — K1 판정불가',                 false],
  ['KG','데이터 부족 — K1 데이터 부족',           false],
  ['KH','발동 아님',                              false],
  ['KI','미발동 — K1 미발동 · K2 정성 · K3 정성', false],   // 2026-10-12 sheet_export_generated.csv에 실제로 있는 모양
  ['KJ','발동 — K1 발동 · K2 미발동',             true ],
];
const put=(name,rows)=>{const s=SS.insertSheet(name);rows.forEach((r,i)=>{s.cell(i+1,r.length);s.v[i]=r.slice();});return s;};
put('시세',[['티커','구글심볼','통화','현재가','조회시각'],['(환율)','','KRW',1300,'']].concat(CASES.map(([t])=>[t,'','USD',100,TODAY+' 09:55'])));
put('지표',[['티커','투자점수','코어상태','관심신호','킬상태']].concat(CASES.map(([t,k],i)=>[t,90-i,'보유','0/8',k])));
put('원장',[['일자','거래ID','구분','티커','수량','단가','수수료','거래환율','메모']].concat(CASES.map(([t],i)=>['2026-09-01','t'+i,'매수',t,10,100,0,1300,''])));
const pos=put('보유현황',[['시작현금',100000000]]);
rebuildPositions();
pos.v.slice(3).forEach(r=>{r[COL['현재가(현지)']]=100;r[COL['적용환율']]=1300;r[COL['평가금액']]=r[COL['보유수량']]*100*1300;});
// 섀넌설정: 목표 50% · 주식 130만 · 슬리브 현금 270만 → 주식 32.5% (−17.5%p) — 매수 쪽 조정 대상
put('섀넌설정',[['전략 원금(원)',50000000,'시작일','2026-10-01','밴드(%p)',5,'월중 긴급(%p)',15,'수수료율(%)',0.25],['※'],
  SHANNON.HEAD_CFG.concat(['상태','배정금액(원)','반영된 거래 수'])].concat(CASES.map(([t],i)=>[i+1,t,50,1,2700000,'','적용',''])));

shannonReview();          // shannonRefresh → shannonReview_
writeMeta_({NAV:1});
runChecks();
paintSignals_();

// ── 표 ──
const out=sheets['섀넌리밸런싱'].v, rv=sheets['섀넌검토'].v, met=sheets['지표'];
const ckLine=sheets['검증'].v.find(r=>String(r[1]).indexOf('섀넌 대상 종목')===0)||['','',''];
const NOW=SH_REVIEW.HEAD.indexOf('킬 상태'), QTY=8;
const rows=CASES.map(([t,k,want],i)=>{
  const o=out.find(r=>r[1]===t)||[], b=rv.find(r=>r[0]===t&&typeof r[1]==='number')||[];
  return {t,k,want,act:String(o[12]||''),killTxt:String(b[NOW]),qty:b[QTY],
          check:new RegExp('(^| / )'+t+' 킬 발동').test(String(ckLine[2])),
          red:met.color[(i+2)+':5']===SIGNAL_PAINT.KILL_FIRED};
});
console.log('# 티커 | 킬상태 칸 | 섀넌리밸런싱 지금 조치 | 섀넌검토 킬 상태 | 섀넌검토 수량 | 검증④ 킬 발동 | 지표 붉은 글씨');
rows.forEach(r=>console.log(['#',r.t,r.k,r.act,r.killTxt,r.qty,r.check?'걸림':'-',r.red?'붉음':'-'].join(' | ')));
const head=String((rv.find(r=>/^규칙상 조정 없음/.test(String(r[0])))||[''])[0]);
console.log('# 섀넌검토 머리: '+head);
console.log('# 검증④: '+ckLine[0]+' · '+ckLine[1]);
console.log('# paintSignals_ 감사: '+(auditLog.filter(a=>a[0]==='paintSignals_').map(a=>a[2]).pop()||''));

if(STRICT){
  const nKill=rows.filter(r=>r.want).length;
  rows.forEach(r=>{
    chk(r.t+' 「'+r.k+'」 섀넌리밸런싱 지금 조치 '+(r.want?'= 매수 보류(킬 발동)':'≠ 매수 보류'), r.want?r.act==='매수 보류(킬 발동)':r.act==='매수');
    chk(r.t+' 섀넌검토 킬 상태 '+(r.want?'= 킬 발동 — 매수 쪽 보류':'= 칸 글자 그대로'), r.want?r.killTxt===SH_REVIEW.KILL_HOLD:r.killTxt===r.k);
    chk(r.t+' 검증④ '+(r.want?'걸림':'안 걸림'), r.check===r.want);
    chk(r.t+' 지표 킬상태 '+(r.want?'붉음':'안 붉음'), r.red===r.want);
  });
  chk('섀넌검토 머리: 킬 보류 '+nKill, new RegExp('킬 보류 '+nKill+' ').test(head));
  chk('검증④: 걸림 '+nKill+'종목', new RegExp('걸림 '+nKill+'종목').test(String(ckLine[1])));
  chk('paintSignals_ 감사: 킬 발동 '+nKill+'종목', auditLog.some(a=>a[0]==='paintSignals_'&&new RegExp('킬 발동 '+nKill+'종목').test(a[2])));
}
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
