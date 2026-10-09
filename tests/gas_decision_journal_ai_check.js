// 결정함 AI 저널 의견(v5.24) GAS 순수 함수 검사 — tests/test_decision_inbox.py가 node로 부른다.
// 인자: <v5.21> <v5.21.1> <v5.23> <v5.24> <제안 CSV(여러 개는 ;로)> <AI CSV>
const fs=require('fs');
const cut=(p)=>{const s=fs.readFileSync(p,'utf8');const i=s.indexOf('/* ───────── 시트');return i<0?s:s.slice(0,i);};
eval([2,3,4,5].map(i=>cut(process.argv[i])).join('\n'));
function parse(t){t=t.replace(/^﻿/,'');const rows=[];let row=[],f='',q=false;for(let i=0;i<t.length;i++){const c=t[i];if(q){if(c=='"'){if(t[i+1]=='"'){f+='"';i++}else q=false}else f+=c}else if(c=='"')q=true;else if(c==','){row.push(f);f=''}else if(c=='\n'){row.push(f);rows.push(row);row=[];f=''}else if(c!='\r')f+=c}if(f||row.length){row.push(f);rows.push(row)}const h=rows[0];return rows.slice(1).map(r=>Object.fromEntries(h.map((k,i)=>[k,r[i]||''])))}
const props=process.argv[6].split(';').flatMap(p=>parse(fs.readFileSync(p,'utf8')));
const ai=parse(fs.readFileSync(process.argv[7],'utf8'));
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
chk('AI 행 모두 유효', ai.every(a=>djAiInvalid_(a)===''));
chk('확신도 빈칸 거부', djAiInvalid_({...ai[0],ai_confidence:''})!=='');
chk('확신도 6 거부', djAiInvalid_({...ai[0],ai_confidence:'6'})!=='');
chk('예상 두 줄 거부', djAiInvalid_({...ai[0],ai_expected:'a\nb'})!=='');
chk('근거 빈칸 거부', djAiInvalid_({...ai[0],ai_basis:''})!=='');
// 실제 탭 모양: 11열 + 사람 값
const tab=diMerge_([], props).grid; tab[1][6]='승인'; tab[1][9]='4'; tab[1][10]='사람 예상';
tab[2][0]=new Date(props[1].proposed_on+'T00:00:00Z');                // 날짜값 셀
tab[3][2]='바뀐티커';                                                   // 티커가 바뀌어도 같은 행
const before=JSON.stringify(tab.map(r=>r.map(x=>x instanceof Date?'D':x)));
const m=djApplyAi_(tab, ai);
chk('AI 세 열이 오른쪽 끝 L·M·N(11·12·13)', m.cols.ai_confidence===11 && m.cols.ai_expected===12 && m.cols.ai_basis===13 && m.grid[0][11]==='ai_confidence');
chk('모든 AI 행이 탭 행에 붙음 · 고아 0', m.filled===ai.length && m.orphan===0);
chk('사람 열은 그대로', m.grid[1][6]==='승인' && m.grid[1][9]==='4' && m.grid[1][10]==='사람 예상');
chk('앞 11열은 한 칸도 안 바뀜', JSON.stringify(m.grid.map(r=>r.slice(0,11).map(x=>x instanceof Date?'D':x)))===before);
const k0=diKey_(props[0]); const a0=ai.find(a=>diKey_(a)===k0);
chk('첫 행 AI 값', m.grid[1][11]===a0.ai_confidence && m.grid[1][12]===a0.ai_expected);
// 다시 돌리면 같은 열에 덮어쓴다(열이 늘지 않음) · 뒤 파일이 앞을 덮음
const m2=djApplyAi_(m.grid, ai.concat([{...a0,ai_confidence:'2'}]));
chk('재실행 — 열 수 그대로 · 뒤 값이 이김', m2.grid[0].length===14 && m2.grid[1][11]==='2');
chk('탭에 없는 AI 행은 고아로 셈', djApplyAi_(tab, [{...a0,proposal:'없는 제안'}]).orphan===1);
chk('내보내기는 11열 그대로(AI 열 안 나감)', diExportRows_(m.grid,'2026-10-09').rows.every(r=>r.length===11));
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
