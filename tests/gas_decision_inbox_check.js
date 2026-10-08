// 결정함(v5.21) GAS 순수 함수 검사 — tests/test_decision_inbox.py가 node로 부른다. 인자: <gs 파일> <제안 CSV>
const fs=require('fs');
const src=fs.readFileSync(process.argv[2],'utf8');
const pure=src.slice(0, src.indexOf('/* ───────── 시트·네트워크'));
eval(pure);
function parse(t){t=t.replace(/^\uFEFF/,'');const rows=[];let row=[],f='',q=false;for(let i=0;i<t.length;i++){const c=t[i];if(q){if(c=='"'){if(t[i+1]=='"'){f+='"';i++}else q=false}else f+=c}else if(c=='"')q=true;else if(c==','){row.push(f);f=''}else if(c=='\n'){row.push(f);rows.push(row);row=[];f=''}else f+=c}if(f||row.length){row.push(f);rows.push(row)}const h=rows[0];return rows.slice(1).map(r=>Object.fromEntries(h.map((k,i)=>[k,r[i]||''])))}
const props=parse(fs.readFileSync(process.argv[3],'utf8'));
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
chk('제안 4행 모두 유효', props.every(p=>diInvalid_(p)===''));
chk('근거 빈칸 거부', diInvalid_({...props[0],evidence_path:''})!=='');
chk('C: 경로 거부', diInvalid_({...props[0],evidence_path:'C:/x'})!=='');
chk('kind 어휘 밖 거부', diInvalid_({...props[0],kind:'잡담'})!=='');
let m=diMerge_([], props);
const N=props.length;
chk('빈 탭 → 제안 행 전부 추가', m.added===N && m.grid.length===N+1 && m.grid[0].length===9);
// 사람이 첫 행 승인 + 덧붙인 열 + 날짜값 셀
const old=m.grid.map(r=>r.slice()); old[0].push('내메모'); for(let i=1;i<old.length;i++) old[i].push('');
old[1][6]='승인'; old[1][9]='x'; old[2][0]=new Date('2026-10-08T00:00:00Z');
let m2=diMerge_(old, props);
chk('다시 새로고침 → 새 행 0 (날짜값 셀도 같은 열쇠)', m2.added===0 && m2.grid.length===N+1);
chk('사람 열·덧붙인 열 보존', m2.grid[1][6]==='승인' && m2.grid[0][9]==='내메모' && m2.grid[1][9]==='x');
let m3=diMerge_(old, props.concat([{...props[0],proposal:'새 제안'}]));
chk('새 제안 1행만 아래에', m3.added===1 && m3.grid[N+1][4]==='새 제안' && m3.grid[N+1][6]==='');
const ex=diExportRows_(m2.grid,'2026-10-08');
chk('내보내기 9열 · 제안 행 수', ex.rows.length===N+1 && ex.rows[0].length===9 && ex.rows[0].join()==='proposed_on,source,ticker,kind,proposal,evidence_path,decision,decided_on,note');
chk('decided_on 채움 1건(2행 8열)', ex.fill.length===1 && ex.fill[0].join()==='2,8,2026-10-08' && ex.rows[1][7]==='2026-10-08');
chk('키 규칙 = python row_key', diKey_(props[0])===[props[0].proposed_on,props[0].source,props[0].kind,props[0].proposal].join('|'));
const old2=m.grid.map(r=>r.slice()); old2[2][2]='8306';   // 탭에서 MUFG가 8306으로 바뀐 실제 첫 회차
chk('티커가 바뀌어도 같은 행 — 새 행 0', diMerge_(old2, props).added===0);
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
