// 결정함 프리모템(v5.25) GAS 순수 함수 검사 — tests/test_decision_inbox.py가 node로 부른다.
// 인자: <v5.21> <v5.21.1> <v5.23> <v5.24> <v5.25> <제안 CSV(;로 여럿)> <AI CSV> <프리모템 CSV>
const fs=require('fs');
const cut=(p)=>{const s=fs.readFileSync(p,'utf8');const i=s.indexOf('/* ───────── 시트');return i<0?s:s.slice(0,i);};
eval([2,3,4,5,6].map(i=>cut(process.argv[i])).join('\n'));
function parse(t){t=t.replace(/^﻿/,'');const rows=[];let row=[],f='',q=false;for(let i=0;i<t.length;i++){const c=t[i];if(q){if(c=='"'){if(t[i+1]=='"'){f+='"';i++}else q=false}else f+=c}else if(c=='"')q=true;else if(c==','){row.push(f);f=''}else if(c=='\n'){row.push(f);rows.push(row);row=[];f=''}else if(c!='\r')f+=c}if(f||row.length){row.push(f);rows.push(row)}const h=rows[0];return rows.slice(1).map(r=>Object.fromEntries(h.map((k,i)=>[k,r[i]||''])))}
const props=process.argv[7].split(';').flatMap(p=>parse(fs.readFileSync(p,'utf8')));
const ai=parse(fs.readFileSync(process.argv[8],'utf8'));
const pm=parse(fs.readFileSync(process.argv[9],'utf8'));
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
chk('프리모템 행 모두 유효', pm.length>0 && pm.every(p=>pmInvalid_(p)===''));
chk('kind 확인요청 거부', pmInvalid_({...pm[0],kind:'확인요청'})!=='');
chk('이유 빈칸 거부', pmInvalid_({...pm[0],reason_3:''})!=='');
chk('check_by 날짜 아님 거부', pmInvalid_({...pm[0],check_by:'다음 주'})!=='');
// 실제 탭 모양: 11열 + 사람 값 + AI 세 열(v5.24)
const tab0=diMerge_([], props).grid;
const k0=diKey_(pm[0]); const r0=tab0.findIndex((r,i)=>i>0&&diKey_({proposed_on:r[0],source:r[1],kind:r[3],proposal:r[4]})===k0);
tab0[r0][6]='승인';
const tab=djApplyAi_(tab0, ai).grid;
const before=JSON.stringify(tab);
const m=pmApply_(tab, pm, '2026-10-09');
chk('두 열이 AI 열 뒤 14·15', m.cols.premortem===14 && m.cols.check_by===15 && m.grid[0][14]==='premortem');
chk('프리모템 행 모두 탭에 붙음 · 고아 0', m.filled===pm.length && m.orphan===0);
chk('앞 14열은 한 칸도 안 바뀜', JSON.stringify(m.grid.map(r=>r.slice(0,14)))===JSON.stringify(JSON.parse(before).map(r=>r.slice(0,14))));
chk('세 이유가 번호 붙은 세 줄', m.grid[r0][14].split('\n').length===3 && m.grid[r0][14].startsWith('① '));
chk('check_by 그대로', m.grid[r0][15]===pm[0].check_by);
chk('check_by 전이면 다시 볼 때 아님', m.due.length===0);
const later=pmApply_(tab, pm, '2099-01-01');
chk('승인 행만 다시 볼 때(기한 지남)', later.due.length===1 && later.due[0]===r0);
chk('같은 날도 다시 볼 때', pmDue_('2026-10-23','2026-10-23','승인') && !pmDue_('2026-10-23','2026-10-22','승인') && !pmDue_('2026-10-23','2026-10-30','보류'));
const m2=pmApply_(m.grid, pm.concat([{...pm[0],reason_1:'바뀐 이유'}]), '2026-10-09');
chk('재실행 — 열 수 그대로 · 뒤 파일이 이김', m2.grid[0].length===16 && m2.grid[r0][14].startsWith('① 바뀐 이유'));
chk('편입·규칙이 아닌 행은 비어 있음', m.grid.slice(1).filter(r=>r[3]==='확인요청').every(r=>r[14]===''));
chk('내보내기는 11열 그대로', diExportRows_(m.grid,'2026-10-09').rows.every(r=>r.length===11));
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
