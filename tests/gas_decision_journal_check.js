// 결정함 v5.23(signal 출처 · 결정 저널 두 열) GAS 순수 함수 검사 — tests/test_gas_decision_journal.py가 node로 부른다.
// 인자: <v5.21 gs> <v5.21.1 gs> <v5.23 gs> <제안 CSV> <파이썬 INBOX_HEADER(쉼표)>
const fs=require('fs');
const cut=(p)=>{const s=fs.readFileSync(p,'utf8');const i=s.indexOf('/* ───────── 시트');return i<0?s:s.slice(0,i);};
eval(cut(process.argv[2])+'\n'+cut(process.argv[3])+'\n'+cut(process.argv[4]));
function parse(t){t=t.replace(/^﻿/,'');const rows=[];let row=[],f='',q=false;for(let i=0;i<t.length;i++){const c=t[i];if(q){if(c=='"'){if(t[i+1]=='"'){f+='"';i++}else q=false}else f+=c}else if(c=='"')q=true;else if(c==','){row.push(f);f=''}else if(c=='\n'){row.push(f);rows.push(row);row=[];f=''}else if(c!='\r')f+=c}if(f||row.length){row.push(f);rows.push(row)}const h=rows[0];return rows.slice(1).map(r=>Object.fromEntries(h.map((k,i)=>[k,r[i]||''])))}
const props=parse(fs.readFileSync(process.argv[5],'utf8'));
const PYH=process.argv[6];
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
const sig={...props[0],source:'signal',kind:'확인요청',proposal:'신호 확인 요청 — 시험',evidence_path:'ops/signals/local_change_events.csv'};
chk('source=signal 받음', diInvalid_(sig)==='');
chk('어휘 밖 source 거부', diInvalid_({...sig,source:'bot'})!=='');
chk('기존 제안 행 모두 유효', props.every(p=>diInvalid_(p)===''));
// v5.21 탭(9열 + 사람이 덧붙인 열) 그대로 → v5.23 새로고침
const H9=['proposed_on','source','ticker','kind','proposal','evidence_path','decision','decided_on','note'];
const old=[H9.concat(['내메모'])];
props.forEach((p,i)=>old.push(H9.map(c=>p[c]||'').concat([i===0?'x':''])));
old[1][6]='승인'; old[1][7]='2026-10-08'; old[1][8]='메모'; old[2][0]=new Date(props[1].proposed_on+'T00:00:00Z');
const N=props.length;
const m=diMerge_(old, props.concat([sig]));
chk('머리글 11열 + 덧붙인 열은 뒤로', m.grid[0].slice(0,11).join()===PYH && m.grid[0][11]==='내메모');
chk('옛 행 보존(승인 · 날짜 · 메모 · 덧붙인 값)', m.grid[1][6]==='승인' && m.grid[1][7]==='2026-10-08' && m.grid[1][8]==='메모' && m.grid[1][11]==='x');
chk('옛 행 새 저널 칸은 빈칸', m.grid[1][9]==='' && m.grid[1][10]==='');
chk('날짜값 셀도 같은 열쇠 — signal 1행만 새로', m.added===1 && m.grid.length===N+2 && m.grid[N+1][1]==='signal');
// 사람이 저널을 적고 내보낸다
const g=m.grid.map(r=>r.slice()); g[1][9]='4'; g[1][10]='다음 분기 매출총이익률 41% 위 유지'; g[2][6]='보류'; g[2][7]='';
const ex=diExportRows_(g,'2026-10-09');
chk('내보내기 11열 = 파이썬 INBOX_HEADER', ex.rows[0].join()===PYH && ex.rows.every(r=>r.length===11));
chk('저널 값이 내보내기에 실림', ex.rows[1][9]==='4' && ex.rows[1][10]==='다음 분기 매출총이익률 41% 위 유지');
chk('덧붙인 열은 내보내지 않음', ex.rows[0].indexOf('내메모')<0);
chk('decided_on 채움은 그대로(3행 8열)', ex.fill.length===1 && ex.fill[0].join()==='3,8,2026-10-09');
chk('숫자 셀 확신도도 "3"', diExportRows_([PYH.split(','), ['2026-10-09','session','','규칙','p','ops/x','','','',3,'']],'2026-10-09').rows[1][9]==='3');
// 저널 검사 = python journal_problem
['','1','5',' 3 '].forEach(c=>chk('confidence 허용 '+JSON.stringify(c), diJournalProblem_({confidence:c})===''));
['0','6','3.5','-1','abc'].forEach(c=>chk('confidence 거부 '+c, diJournalProblem_({confidence:c})!==''));
chk('expected 120자 허용', diJournalProblem_({expected:'가'.repeat(120)})==='');
chk('expected 121자 거부', diJournalProblem_({expected:'가'.repeat(121)})!=='');
chk('expected 두 줄 거부', diJournalProblem_({expected:'두\n줄'})!=='');
chk('빈 객체 허용', diJournalProblem_({})==='');
chk('검사 수식', diExpectedFormula_('K')==='=OR(K2="",AND(LEN(K2)<=120,ISERROR(FIND(CHAR(10),K2))))');
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
