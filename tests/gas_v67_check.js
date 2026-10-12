// GAS v6.7 섀넌 검토 브리프 · 보유 정합성 검사 — tests/test_gas_v6.py가 node로 부른다.
// 인자: <v6.0> <v6.3> <v6.5> <v6.6b> <v6.6> <v6.7> <v6.8>   (시트에 붙는 순서 그대로)
// 가짜 스프레드시트 위에서 **진짜** v6.0 rebuildPositions · runChecks, v6.5 shannonRefresh, v6.7 shannonReview_를 이어 돌리고,
// v6.6 vpJob_ 기록(스크립트 속성)까지 본다.
const fs=require('fs');
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
const [V60,V63,V65,V66B,V66,V67,V68]=process.argv.slice(2).map(p=>fs.readFileSync(p,'utf8'));

// ── 가짜 Apps Script ──
class Sheet{
  constructor(name){this.name=name;this.v=[];this.fmt={};}
  cell(r,c){while(this.v.length<r)this.v.push([]);const row=this.v[r-1];while(row.length<c)row.push('');return row;}
  width(){return Math.max(1,...this.v.map(r=>r.length));}
  getLastRow(){for(let i=this.v.length;i>0;i--)if(this.v[i-1].some(x=>x!==''&&x!==null))return i;return 0;}
  getMaxRows(){return Math.max(this.v.length,1000);} getMaxColumns(){return Math.max(this.width(),26);}
  getDataRange(){const n=this.getLastRow(),w=this.width();return this.getRange(1,1,Math.max(n,1),w);}
  getRange(r,c,nr,nc){
    if(typeof r==='string'){const m=/^([A-Z])(\d+)$/.exec(r);c=m[1].charCodeAt(0)-64;r=+m[2];}
    nr=nr||1;nc=nc||1;const sh=this;
    const rg={
      getValues:()=>{const out=[];for(let i=0;i<nr;i++){const row=sh.v[r-1+i]||[];out.push(Array.from({length:nc},(_,j)=>row[c-1+j]===undefined?'':row[c-1+j]));}return out;},
      getValue:()=>rg.getValues()[0][0],
      setValues:a=>{if(a.length!==nr||a.some(x=>x.length!==nc))throw new Error('setValues 크기 '+a.length+'x'+(a[0]||[]).length+' ≠ '+nr+'x'+nc);
        a.forEach((row,i)=>row.forEach((x,j)=>{sh.cell(r+i,c+j)[c-1+j]=x;}));return rg;},
      setValue:x=>{sh.cell(r,c)[c-1]=x;return rg;},
      setFontWeight:()=>rg,setFontSize:()=>rg,setFontColor:()=>rg,setDataValidation:()=>rg,
      setBackground:b=>{for(let i=0;i<nr;i++)sh.fmt[(r+i)+':'+c]=b;return rg;}
    };return rg;}
  clear(){this.v=[];}
  setFrozenRows(){}
  appendRow(a){this.v.splice(this.getLastRow(),0,a.slice());}
  insertRowsBefore(r,n){this.v.splice(r-1,0,...Array.from({length:n},()=>[]));
    const f={};Object.keys(this.fmt).forEach(k=>{const [rr,cc]=k.split(':').map(Number);f[(rr>=r?rr+n:rr)+':'+cc]=this.fmt[k];});this.fmt=f;}
  deleteRows(){}
}
const sheets={};
const SS={getSheetByName:n=>sheets[n]||null,insertSheet:n=>(sheets[n]=new Sheet(n)),getSpreadsheetTimeZone:()=>'Asia/Seoul',toast:()=>{}};
let TODAY='2026-10-13';
const Utilities={formatDate:(d,tz,f)=>f==='yyyy-MM-dd'?TODAY:TODAY+' 10:00'};
const docProps={}, scriptProps={};
const store=o=>({getProperty:k=>k in o?o[k]:null,setProperty:(k,v)=>{o[k]=v;},getProperties:()=>Object.assign({},o)});
const PropertiesService={getDocumentProperties:()=>store(docProps),getScriptProperties:()=>store(scriptProps)};
const auditLog=[];
const SpreadsheetApp={getActiveSpreadsheet:()=>SS,newDataValidation:()=>{const b={requireValueInList:()=>b,setAllowInvalid:()=>b,build:()=>({})};return b;}};

// ── 코드 싣기: v6.0은 필요한 조각만(설정 · 순수부 · 쓰는 함수), v6.3은 순수부, v6.5 · v6.6 · v6.7은 통째로 ──
const fnOf=(src,name)=>{const i=src.indexOf('\nfunction '+name+'(');if(i<0)throw new Error('없음 '+name);return src.slice(i,src.indexOf('\n}\n',i)+3);};
const v60=[V60.slice(V60.indexOf('var CFG = {'),V60.indexOf('\n};\n',V60.indexOf('var CFG = {'))+4),
  V60.slice(V60.indexOf('var HEAD_POS'),V60.indexOf('var HEAD_FEEDBACK')),
  V60.slice(V60.indexOf('// ==PURE-START=='),V60.indexOf('// ==PURE-END==')),
  ...['ss_','sheet_','need_','ymd_','stamp_','weekdayShort_','labeled_','audit_','writeMeta_','foreignCurMap_','quoteMap_','rebuildPositions','runChecks'].map(n=>fnOf(V60,n))].join('\n');
const cut=s=>s.slice(0,s.indexOf('/* ───────── 시트'));
function metricsMap_(){return {map:{}};}
function githubPat_(){return null;}
eval(v60+'\n'+cut(V63)+'\n'+V65+'\n'+V66B+'\n'+V66+'\n'+V67+'\n'+V68);
// 감사로그는 따로 모은다(가짜 시트 대신)
audit_=(fn,res,d)=>auditLog.push([fn,res,String(d)]);

// ── 순수 함수 ──
chk('다음 정기일: 10-13 → 11-02(월)', shNextRegular_('2026-10-13')==='2026-11-02');
chk('다음 정기일: 정기일 당일(11-02) → 12-01', shNextRegular_('2026-11-02')==='2026-12-01');
chk('다음 정기일: 12월 → 이듬해 1-01(목)', shNextRegular_('2026-12-15')==='2027-01-01');
chk('다음 정기일: 첫날이 토요일인 달(2026-08 → 08-03)', shNextRegular_('2026-07-20')==='2026-08-03');
chk('밴드 판정 세 칸 + 확인 불가', shBandState_(4.9,5,15)==='밴드 안'&&shBandState_(-5,5,15)==='밴드 이탈 · 정기 조정 대상'&&shBandState_(15,5,15)==='밴드 이탈 · 월중 긴급'&&shBandState_(null,5,15)==='확인 불가');
const TX=[{kind:'입금',price:1000000,fx:''},{kind:'매수',ticker:'aaa',qty:10,price:100,fee:1,fx:1300},{kind:'BUY',ticker:'AAA',qty:5,price:110,fee:0,fx:1310},
          {kind:'매도',ticker:'AAA',qty:3,price:120,fee:2,fx:1320},{kind:'배당',price:5,fx:1300},{kind:'기타비용',price:1000},{kind:'매수',ticker:'000001',qty:2,price:50000,fee:100}];
const fold=foldLedger_(TX.map((r,i)=>Object.assign({row:i+2,id:'t'+i,date:'2026-10-0'+(i+1),qty:null,fee:0},r,{fx:r.fx===''||r.fx===undefined?null:r.fx})),5000000,null);
chk('독립 재계산 현금 = foldLedger_ 현금(같은 원장)', Math.abs(hcLedgerCash_(TX,5000000)-fold.cash)<1e-6);
const lq=hcLedgerQty_(TX);
chk('독립 재계산 수량: AAA 12 · 000001 2 (소문자 티커 합침)', lq.AAA===12&&lq['000001']===2&&fold.pos.AAA.qty===12);
const mm=hcQtyMismatch_({AAA:12,BBB:0},{AAA:11,CCC:3,BBB:0});
chk('수량 불일치: AAA · CCC 둘, 둘 다 0인 BBB는 안 셈', mm.length===2&&mm[0].t==='AAA'&&mm[1].t==='CCC');
const R=hcRows_({ledgerErrs:0,ledgerQty:{AAA:12},posQty:{AAA:11},cashCalc:1000,cashCell:900,shannon:null});
chk('정합성 NG 두 줄: 검사 칸에는 건수 · 일치 여부만', R[0][0]==='NG'&&/불일치 1종목\)$/.test(R[0][1])&&!/AAA|12|11/.test(R[0][1])&&R[1][0]==='NG'&&/\(불일치\)$/.test(R[1][1])&&!/\d{3}/.test(R[1][1]));
chk('정합성 상세: 종목 · 수량 · 차이 금액은 상세 칸에', /AAA 원장 12 · 보유현황 11/.test(R[0][2])&&/차이 100/.test(R[1][2]));
const R2=hcRows_({ledgerErrs:2,ledgerQty:{AAA:1},posQty:{},cashCalc:1,cashCell:0,shannon:null});
chk('원장 파싱 오류가 있으면 이중 NG 대신 주의(판정 보류)', R2[0][0]==='주의'&&R2[1][0]==='주의');
chk('건수 문자열', hcCount_(R)==='NG 2 · 주의 0 · OK 2');
chk('META_DENY: 섀넌 · 수량 · 금액 키를 거르고 정합성 점검은 남긴다',
    (m=>!('섀넌 조정 금액' in m)&&!('검토 수량' in m)&&!('NAV' in m)&&m['정합성 점검']==='NG 0 · 주의 1 · OK 3')(vpSafeMeta_({'섀넌 조정 금액':1,'검토 수량':2,NAV:3,'정합성 점검':'NG 0 · 주의 1 · OK 3'})));

// ── 가짜 시트 채우기 ──
const put=(name,rows)=>{const s=SS.insertSheet(name);rows.forEach((r,i)=>{s.cell(i+1,r.length);s.v[i]=r.slice();});return s;};
put('시세',[['티커','구글심볼','통화','현재가','조회시각'],['(환율)','','KRW',1300,''],['AAA','','USD',100,'2026-10-13 09:55'],
           ['000001','','KRW',50000,'2026-10-13 09:55'],['CCC','','USD',20,'2026-10-13 09:55'],['DDD','','USD',100,''],['EEE','','USD',100,'']]);
put('지표',[['티커','투자점수','코어상태','킬상태'],['AAA',90,'보유',''],['000001',80,'편입','정상'],['CCC',70,'보유',''],['DDD',60,'보유','발동'],['EEE',50,'','']]);
const tx=[['일자','거래ID','구분','티커','수량','단가','수수료','거래환율','메모'],
  ['2026-09-01','t1','매수','AAA',100,100,0,1300,''],['2026-09-01','t2','매수','000001',100,50000,0,'',''],
  ['2026-09-01','t3','매수','CCC',50,20,0,1300,''],['2026-09-01','t4','매수','DDD',10,100,0,1300,''],['2026-09-01','t5','매수','EEE',1,100,0,1300,'']];
put('원장',tx);
const pos=put('보유현황',[['시작현금',100000000]]);
rebuildPositions();
// 평가는 computeValuation 대신 손으로(가격 · 환율 · 평가금액)
const PX={AAA:[100,1300],'000001':[50000,1],CCC:[20,1300],DDD:[100,1300],EEE:[100,1300]};
pos.v.slice(3).forEach(r=>{const [p,f]=PX[r[COL['티커']]];r[COL['현재가(현지)']]=p;r[COL['적용환율']]=f;r[COL['평가금액']]=r[COL['보유수량']]*p*f;});
const cashCell=pos.v[0][3];
chk('rebuildPositions: 5종목 · 현금 = 시작현금 − 매수', pos.v.length===8&&cashCell===100000000-(13000000+5000000+1300000+1300000+130000));
// 섀넌설정(대표 소유) — 시작일 10-01 이후 거래가 없어 슬리브 현금 = 시작현금
// v6.6b G열 「상태」 · H열 「배정금액」 — 여기서는 전부 「적용」으로 시작(빈칸이면 v6.6b가 「관찰」로 채운다)
const CFGROWS=[[1,'AAA',50,1,13000000,'','적용',''],[2,'CCC',40,10,1200000,'','적용','']];
const ALLROWS=CFGROWS.concat([[3,'000001',50,1,15000000,'','적용',''],[4,'DDD',50,1,2700000,'','적용',''],[5,'EEE',100,1,260000,'','적용','']]);
const setCfg=rows=>{delete sheets['섀넌설정'];put('섀넌설정',[['전략 원금(원)',50000000,'시작일','2026-10-01','밴드(%p)',5,'월중 긴급(%p)',15,'수수료율(%)',0.25],['※'],SHANNON.HEAD_CFG.concat(['상태','배정금액(원)','반영된 거래 수'])].concat(rows.map(r=>r.slice())));};
const cfgSnap=()=>JSON.stringify(sheets['섀넌설정'].v);

// ── 1) 비정기일 · 긴급 없음 → 상태 줄만 ──
setCfg(CFGROWS); TODAY='2026-10-13'; let snap=cfgSnap();
shannonReview();
const rv=()=>sheets['섀넌검토'];
chk('비정기일 · 긴급 없음: 1행만 「다음 정기일 2026-11-02 · 지금 긴급 없음」', rv().v[0][0]==='다음 정기일 2026-11-02 · 지금 긴급 없음'&&rv().getLastRow()===1);
chk('섀넌설정은 읽기만(한 글자도 안 바뀜)', cfgSnap()===snap);
const out1=sheets['섀넌리밸런싱'].v;
chk('v6.6b: 섀넌리밸런싱 아래에 「보유 중 · 섀넌 미적용」 표가 있다(000001 · DDD · EEE)', out1.some(r=>r[0]==='보유 중 · 섀넌 미적용')&&['000001','DDD','EEE'].every(t=>out1.some(r=>r[0]===t)));
chk('아래쪽 표를 섀넌 종목으로 읽지 않는다(AAA · CCC 두 줄만)', shReadOutTab_().map(x=>x.t).join()==='AAA,CCC');

// ── 2) 비정기일 · 긴급 → 블록 ──
setCfg(ALLROWS); TODAY='2026-10-14'; snap=cfgSnap();
shannonReview();
const V=()=>rv().v;
chk('긴급: 1행 상태 줄에 긴급 3종목', /^다음 정기일 2026-11-02 · 지금 긴급 3종목\(000001, DDD, EEE\)$/.test(V()[0][0]));
chk('긴급: 블록 머리 ① 기준시각(시세 · 원장)', V()[2][0]==='검토 블록'&&V()[2][1]==='2026-10-14'&&/^월중 긴급/.test(V()[2][2])&&V()[2][4]==='시세 2026-10-13 09:55 · 원장 2026-09-01');
chk('긴급: 블록 머리 ② 결정은 대표', V()[3][0]==='※ 이 표는 규칙 계산 결과이며 결정은 대표가 합니다.');
chk('긴급: 블록 머리 ③ 조정 없음 2종목(AAA 밴드 안 · CCC 긴급 아님)', /^규칙상 조정 없음 2종목 \/ 전체 5종목 \(킬 보류 1 · 확인 불가 0 · 관찰 0\)$/.test(V()[4][0]));
chk('긴급: 머리글 12열 · 검토 메모 끝', V()[5].join()===SH_REVIEW.HEAD.join()&&V()[5][11]==='검토 메모');
const row=t=>V().find(r=>r[0]===t&&typeof r[1]==='number');
chk('긴급: 000001 −25%p 긴급 · +100주 · 비용 12,500', row('000001')[3]===-25&&row('000001')[4]==='밴드 이탈 · 월중 긴급'&&row('000001')[8]===100&&row('000001')[9]===12500);
chk('킬 발동: DDD 「킬 발동 — 매수 쪽 보류」', row('DDD')[7]==='킬 발동 — 매수 쪽 보류'&&row('DDD')[8]>0);
chk('현금 한도: EEE 규칙 2주 → 슬리브 현금 안 1주 「걸림」', row('EEE')[8]===1&&/^걸림 \(규칙 2주 → 슬리브 현금 안 1주\)$/.test(row('EEE')[10]));
chk('비정기일: CCC 이탈 12%p는 밴드 이탈이지만 수량 0(긴급 기준)', row('CCC')[4]==='밴드 이탈 · 정기 조정 대상'&&row('CCC')[8]===0);
chk('섀넌리밸런싱과 같은 수량(000001 · EEE)', (()=>{const o=sheets['섀넌리밸런싱'].v;const q=t=>o.find(r=>r[1]===t)[13];return q('000001')===100&&q('EEE')===1;})());
const words=V().flat().join(' ');
chk('권유 문장 없음(상태 어휘만)', !/(사|팔|매수하|매도하|사들이)(세요|십시오|라\b)|추천|권유|하는 것이 좋/.test(words));
chk('검토 메모 칸 색칠(대표가 쓰는 칸)', rv().fmt['7:12']==='#fff8dc');
// 대표가 메모를 쓴다
row('DDD')[11]='킬 해소 뒤 다시 본다';
// 같은 날 다시 → 추가 없음
const n1=rv().getLastRow(); shannonReview();
chk('같은 날 두 번째 실행: 블록을 또 만들지 않음', rv().getLastRow()===n1);
TODAY='2026-10-15'; shannonReview();
chk('같은 달 같은 긴급 묶음: 다음 날에도 추가 없음 · 상태 줄은 갱신', rv().getLastRow()===n1&&/긴급 3종목/.test(V()[0][0])&&V()[0][1]==='갱신 2026-10-15 10:00');
chk('섀넌설정은 읽기만(블록을 써도)', cfgSnap()===snap);

// ── 3) 정기일 → 새 블록이 맨 위, 옛 블록 · 메모는 아래로 ──
TODAY='2026-11-02'; shannonReview();
chk('정기일: 상태 줄 다음 정기일 2026-12-01', /^다음 정기일 2026-12-01 · /.test(V()[0][0]));
chk('정기일: 맨 위 블록이 오늘 정기일', V()[2][1]==='2026-11-02'&&/^정기일\(매월 첫 평일\) · 밴드 5%p 기준$/.test(V()[2][2]));
const top=V().slice(6,11), rt=t=>top.find(r=>r[0]===t);
chk('로트: CCC 로트 10 → 규칙 11.5주가 −10주', rt('CCC')[8]===-10&&rt('CCC')[4]==='밴드 이탈 · 정기 조정 대상');
chk('정기일: AAA 밴드 안 · 수량 0', rt('AAA')[4]==='밴드 안'&&rt('AAA')[8]===0&&rt('AAA')[10]==='—');
chk('정기일: 조정 없음 1종목(AAA)', /^규칙상 조정 없음 1종목 \/ 전체 5종목/.test(V()[4][0]));
const oldHead=V().findIndex((r,i)=>i>2&&r[0]==='검토 블록');
chk('옛 블록이 아래로 밀림 · 대표 메모 그대로', oldHead>10&&V()[oldHead][1]==='2026-10-14'&&V().some(r=>r[0]==='DDD'&&r[11]==='킬 해소 뒤 다시 본다'));
chk('메모 칸 색칠도 같이 밀림', rv().fmt[(oldHead+1+4+3)+':12']==='#fff8dc');
chk('감사로그에는 건수만(금액 · 수량 없음)', auditLog.filter(a=>a[0]==='shannonReview_').every(a=>!/\d{4,}|주\b/.test(a[2])));

// ── 4) 보유 정합성 — 일치 ──
writeMeta_({NAV:1});
runChecks();
const ck=()=>sheets['검증'].v, line=k=>ck().find(r=>String(r[1]).indexOf(k)===0);
chk('runChecks: v6.0 줄 + 정합성 4줄이 검증 탭에', line('원장 파싱 오류 0건')&&line('보유 정합성: 원장 수량 합')&&line('보유 정합성: 원장 현금')&&line('섀넌 슬리브 합')&&line('섀넌 대상 종목'));
chk('일치: 수량 OK · 현금 OK(일치)', line('보유 정합성: 원장 수량 합')[0]==='OK'&&line('보유 정합성: 원장 현금')[0]==='OK'&&/\(일치\)$/.test(line('보유 정합성: 원장 현금')[1]));
chk('섀넌 대상: EEE 코어 아님 · DDD 킬 발동 → 주의 2종목', line('섀넌 대상 종목')[0]==='주의'&&/걸림 2종목/.test(line('섀넌 대상 종목')[1])&&/DDD 킬 발동/.test(line('섀넌 대상 종목')[2])&&/EEE 코어 아님\(빈칸\)/.test(line('섀넌 대상 종목')[2]));
chk('슬리브 합 32.2M ≤ 원장 현금 + 대상 평가 → OK', line('섀넌 슬리브 합')[0]==='OK');
const meta=()=>Object.fromEntries(sheets['_메타'].v.slice(1).map(r=>[r[0],r[1]]));
chk('_메타 「정합성 점검」은 건수만', meta()['정합성 점검']==='NG 0 · 주의 1 · OK 3');

// ── 5) 정합성 불일치 — 보유현황 수량 · 현금을 손으로 바꿈 · 슬리브 과다 ──
pos.v.find(r=>r[0]==='AAA')[COL['보유수량']]=99; pos.v.find(r=>r[0]==='DDD')[COL['보유수량']]=11; pos.v[0][3]=cashCell-777;
sheets['섀넌설정'].v[7][4]=900000000;
runChecks();
const q=line('보유 정합성: 원장 수량 합'), c=line('보유 정합성: 원장 현금'), sl=line('섀넌 슬리브 합');
chk('불일치: 수량 NG · 메시지는 「불일치 2종목」만', q[0]==='NG'&&q[1]==='보유 정합성: 원장 수량 합 = 보유현황 (불일치 2종목)');
chk('불일치: 종목 · 수량은 상세 칸에만', /AAA 원장 100 · 보유현황 99/.test(q[2])&&/DDD 원장 10 · 보유현황 11/.test(q[2]));
chk('불일치: 현금 NG · 메시지는 「불일치」 · 차이 금액은 상세에', c[0]==='NG'&&c[1]==='보유 정합성: 원장 현금 = 시작현금 ± 거래 합 (불일치)'&&/차이 777$/.test(c[2]));
chk('슬리브 합이 원장 현금 + 대상 평가를 넘으면 주의', sl[0]==='주의'&&/초과/.test(sl[2]));
chk('_메타 「정합성 점검」 건수만 갱신', meta()['정합성 점검']==='NG 2 · 주의 2 · OK 0');
chk('_메타 어디에도 종목 · 금액 상세 없음', !Object.entries(meta()).some(([k,v])=>/AAA|DDD|777|99/.test(String(k)+String(v))&&k!=='NAV'));
chk('vp_status 거름망 뒤 _메타: 정합성 점검만 남고 NAV 빠짐', (m=>!('NAV' in m)&&m['정합성 점검']==='NG 2 · 주의 2 · OK 0')(vpSafeMeta_(meta())));

// ── 5b) v6.6b 상태 — EEE 「관찰」 · 000001 「해제」 ──
const cfgRow=t=>sheets['섀넌설정'].v.find(r=>r[1]===t);
cfgRow('EEE')[6]='관찰'; cfgRow('000001')[6]='해제';
TODAY='2026-11-03'; shannonReview();
chk('관찰 · 해제: 긴급은 「적용」 종목만(DDD) — 관찰 EEE · 해제 000001은 블록을 부르지 않는다', V()[0][0]==='다음 정기일 2026-12-01 · 지금 긴급 1종목(DDD)');
chk('관찰 · 해제: 새 긴급 블록이 맨 위', V()[2][1]==='2026-11-03'&&/^월중 긴급\(15%p 이상\) — DDD$/.test(V()[2][2]));
const t5=V().slice(6,V().findIndex((r,i)=>i>6&&r.every(x=>x===''))), r5=t=>t5.find(r=>r[0]===t);
chk('해제 000001은 블록에 없다 · 4종목', t5.length===4&&!t5.some(r=>/^000001/.test(r[0])));
chk('관찰 EEE: 「EEE (관찰)」 · 밴드 판정은 보이고 수량 · 비용 비움', r5('EEE (관찰)')&&r5('EEE (관찰)')[4]==='밴드 이탈 · 월중 긴급'&&r5('EEE (관찰)')[8]===''&&r5('EEE (관찰)')[9]===''&&r5('EEE (관찰)')[10]==='관찰 — 수량 없음');
chk('관찰은 조정 없음에 안 세고 따로 센다', /^규칙상 조정 없음 2종목 \/ 전체 4종목 \(킬 보류 1 · 확인 불가 0 · 관찰 1\)$/.test(V()[4][0]));
runChecks();
chk('정합성 ④: 「적용」만 — DDD 킬 1종목, EEE(관찰)는 안 셈 · 제외 건수는 상세에', line('섀넌 대상 종목')[0]==='주의'&&/걸림 1종목/.test(line('섀넌 대상 종목')[1])&&!/EEE/.test(line('섀넌 대상 종목')[2])&&/관찰 1 · 해제 1 제외/.test(line('섀넌 대상 종목')[2]));
chk('정합성 ③: 관찰 EEE의 시작현금 9억은 안 센다 → OK', line('섀넌 슬리브 합')[0]==='OK'&&/「적용」 3종목만 셈/.test(line('섀넌 슬리브 합')[2]));
chk('v6.6b 없이 읽던 v6.5 동작: shStatus_가 없으면 전부 「적용」', (()=>{const keep=shStatus_;shStatus_=undefined;const r=shReadConfig_().rows.every(x=>x.state==='적용');shStatus_=keep;return r;})());

// ── 5c) v6.8 — 시작일(10-01) 뒤에 산 종목을 나중에 옮겨 온다 · 같은 날 뒤이은 거래 ──
chk('v6.8 순수: 원장 종목별 매수 · 매도 · 배당 건수(입금 · 소문자 티커)', (c=>c.GGG===2&&c.AAA===1&&!('X' in c))(shTickerTxCount_([{kind:'매수',ticker:'ggg'},{kind:'SELL',ticker:'GGG'},{kind:'입금',ticker:'X'},{kind:'BUY',ticker:'AAA'}])));
const gtx=[{date:'2026-10-20',kind:'BUY',ticker:'GGG',qty:10,price:100,fee:0,fx:1300},{date:'2026-11-04',kind:'SELL',ticker:'GGG',qty:2,price:120,fee:0,fx:1300}];
chk('v6.8 순수: 반영된 1건을 건너뛰고 같은 날 뒤 매도는 센다 · 없으면 D1 규칙', shSleeveCash_(1560000,gtx,'GGG','2026-10-01',1).cash===1560000+312000&&shSleeveCash_(1560000,gtx,'GGG','2026-10-01',null).cash===260000+312000);
sheets['원장'].v.push(['2026-10-20','t9','매수','GGG',10,100,0,1300,'']);
const gRow=Array(HEAD_POS.length).fill(''); gRow[COL['티커']]='GGG'; gRow[COL['보유수량']]=10; gRow[COL['현재가(현지)']]=120; gRow[COL['적용환율']]=1300; gRow[COL['평가금액']]=1560000;
pos.v.push(gRow);
sheets['섀넌설정'].v.push([6,'GGG',50,1,'','','적용','']);
const other=JSON.stringify(sheets['섀넌설정'].v.slice(3,8).map(r=>r.slice(0,9)));
TODAY='2026-11-04'; SH_ROW_START=null; shannonReview();
const gCfg=cfgRow('GGG');
chk('v6.8: 옮긴 행 I열 = 반영된 거래 수 1 · 시작현금은 v6.6b가 평가금액으로', gCfg[8]===1&&gCfg[4]===1560000);
chk('v6.8: 다른 행 I열 · 값은 건드리지 않는다', JSON.stringify(sheets['섀넌설정'].v.slice(3,8).map(r=>r.slice(0,9)))===other);
const gOut=sheets['섀넌리밸런싱'].v.find(r=>r[1]==='GGG');
chk('v6.8: 섀넌리밸런싱 GGG 슬리브 현금 1,560,000 · 주식 50% · 이탈 0(이전엔 260,000 · 85.7%)', gOut[8]===1560000&&gOut[10]===50&&gOut[11]===0);
const gRv=V().find(r=>r[0]==='GGG');
chk('v6.8: 브리프에 가짜 「줄임」 없음(밴드 안 · 수량 0)', !gRv||(gRv[4]==='밴드 안'&&gRv[8]===0));
runChecks();
chk('v6.8: 정합성 ③ 슬리브 현금도 같은 집계(적용 4종목 18,460,000 — v6.8 없으면 17,160,000)', /슬리브 현금 18460000\)/.test(line('섀넌 슬리브 합')[2]));
// 첫 v6.8(I열 = 날짜 「거래 집계 시작일」)을 붙였던 시트에서 올라온 경우(#152 리뷰 P1) — 날짜를 같은 뜻의 건수로
chk('v6.8 순수: 날짜 → 그 날짜 전 그 종목 건수 · 날짜가 아니면 null', shDateToSkip_('2026-11-05',[{date:'2026-10-20',kind:'매수',ticker:'GGG'},{date:'2026-11-05',kind:'매도',ticker:'GGG'},{date:'2026-10-01',kind:'입금',ticker:''}],'ggg')===1&&shDateToSkip_('x',[],'GGG')===null);
cfgRow('GGG')[8]='2026-11-05'; SH_ROW_START=null;
chk('업그레이드: 날짜가 남은 칸도 읽을 때 건수로(1) — D1 규칙으로 떨어지지 않는다', shRowStartOf_('GGG')===1);
shannonReview();
chk('업그레이드: shannonRefresh가 날짜 칸을 건수로 바꿔 적고 슬리브 현금은 그대로 1,560,000', cfgRow('GGG')[8]===1&&sheets['섀넌리밸런싱'].v.find(r=>r[1]==='GGG')[8]===1560000);
// 옮긴 같은 날, 그 뒤에 매도 2주 · 배당 — 「다음 날부터」였다면 영구히 빠졌을 거래(#151 리뷰 P1)
sheets['원장'].v.push(['2026-11-04','t10','매도','GGG',2,120,0,1300,''],['2026-11-04','t11','배당','GGG','',5,0,1300,'']);
gRow[COL['보유수량']]=8; gRow[COL['평가금액']]=8*120*1300;
SH_ROW_START=null; shannonReview();
const gOut2=sheets['섀넌리밸런싱'].v.find(r=>r[1]==='GGG');
chk('v6.8: 같은 날 뒤이은 매도 · 배당은 센다(1,560,000 + 312,000 + 6,500)', gOut2[8]===1560000+312000+6500&&cfgRow('GGG')[8]===1);

// ── 6) vpRunAllDaily — runAll → shannonRefresh → shannonReview_ 순서 · v6.6 작업 기록 · 주말 건너뜀 ──
const calls=[], job=n=>JSON.parse(scriptProps['VP_JOB:'+n]||'null');
chk('v6.6 작업 명단에 shannonReview_가 한 번만 더해진다', VP_JOBS.NAMES.filter(n=>n==='shannonReview_').length===1&&VP_JOBS.NAMES.length===6);
runAll=()=>calls.push('runAll');
shannonRefresh=()=>{calls.push('shannonRefresh');}; shannonReview_=()=>{calls.push('shannonReview_');};
weekdayShort_=()=>'Mon'; vpRunAllDaily();
chk('평일: runAll → shannonRefresh → shannonReview_', calls.join()==='runAll,shannonRefresh,shannonReview_');
chk('평일: 네 작업 모두 「성공」 기록', ['vpRunAllDaily','runAll','shannonRefresh','shannonReview_'].every(n=>vpJobState_(job(n))==='성공'));
calls.length=0; shannonReview_=()=>{calls.push('shannonReview_');throw new Error('섀넌리밸런싱 탭 없음');}; let th=null;
try{vpRunAllDaily();}catch(e){th=e;}
chk('브리프 실패: 기록 「실패」 · vpRunAllDaily가 다시 던짐 · 섀넌 계산은 성공', vpJobState_(job('shannonReview_'))==='실패'&&/섀넌리밸런싱 탭 없음/.test(job('shannonReview_').last_error)&&th&&/shannonReview_:/.test(th.message)&&vpJobState_(job('shannonRefresh'))==='성공');
calls.length=0; shannonReview_=()=>{calls.push('shannonReview_');}; const rvAt=job('shannonReview_').last_attempt_at;
shannonRefresh=()=>{calls.push('shannonRefresh');throw new Error('x');}; th=null;
try{vpRunAllDaily();}catch(e){th=e;}
chk('섀넌 계산 실패: 브리프는 시도조차 안 함(기록 그대로) · 다시 던진다', calls.join()==='runAll,shannonRefresh'&&th&&/shannonRefresh/.test(th.message)&&job('shannonReview_').last_attempt_at===rvAt&&vpJobState_(job('shannonReview_'))==='실패');
calls.length=0; weekdayShort_=()=>'Sat'; vpRunAllDaily();
chk('주말: 아무것도 안 돈다', calls.length===0);

// ── 7) v6.6 없이 붙였을 때 — 파일이 불리고(맨 바깥 줄이 안 던진다) vpRunAllDaily가 기록 없이 돈다 ──
{
  const vm=require('vm'), seen=[];
  const ctx=vm.createContext({console, weekdayShort_:()=>'Mon', ss_:()=>({getSpreadsheetTimeZone:()=>'Asia/Seoul'}), audit_:()=>{}});
  let loadErr=null;
  try { vm.runInContext(cut(V63)+'\n'+V67, ctx); } catch(e){ loadErr=e; }
  chk('v6.6 없이: 파일 불러오기에서 오류 없음(트리거 전체가 멈추지 않는다)', loadErr===null);
  if(!loadErr){
    ctx.runAll=()=>seen.push('runAll'); ctx.shannonRefresh=()=>seen.push('ref'); ctx.shannonReview_=()=>seen.push('rev');
    vm.runInContext('vpRunAllDaily()', ctx);
    chk('v6.6 없이: runAll → shannonRefresh → shannonReview_가 그대로 돈다', seen.join()==='runAll,ref,rev');
    chk('v6.6 없이: META_DENY는 넓어진다', vm.runInContext("VP_FIX.META_DENY.test('섀넌 수량')", ctx)===true);
  }
}
chk('v6.6과 함께면 v6.6의 vpJob_가 그대로 쓰인다(대체 함수가 덮지 않음)', /put\('attempt'\)/.test(String(vpJobRun_))&&String(vpJob_).indexOf('vpJobRun_')>=0);
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
