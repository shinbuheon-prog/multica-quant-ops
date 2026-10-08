// 자기진단 Drive 복사(v5.22) GAS 순수 함수 검사 — tests/test_gas_self_diag_mirror.py가 node로 부른다. 인자: <gs 파일> <ops/analysis 이름들(줄바꿈)>
const fs=require('fs');
const src=fs.readFileSync(process.argv[2],'utf8');
eval(src.slice(0, src.indexOf('/* ───────── 시트·네트워크')));
const real=fs.readFileSync(process.argv[3],'utf8').split('\n').filter(Boolean);
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
const C=SELF_DIAG_MIRROR;
chk('보고 없음 → null', sdPickLatest_(['deep','street','x.md'],C.REPORT_RE)===null);
const p=sdPickLatest_(['self_diagnosis_20261008.md','self_diagnosis_20261015.md','self_diagnosis_20260930.md','deep'],C.REPORT_RE);
chk('가장 최근 날짜를 고른다', p && p.name==='self_diagnosis_20261015.md' && p.ymd==='20261015');
chk('비슷한 이름은 받지 않는다', sdPickLatest_(['self_diagnosis_20261008.md.bak','self_diagnosis_2026108.md'],C.REPORT_RE)===null);
chk('같은 날짜 제안 파일 이름', sdProposedName_('20261015')==='decision_inbox_proposed_20261015.csv');
const b=sdBanner_('ops/analysis/self_diagnosis_20261015.md','2026-10-16 10:00');
chk('주석 한 줄 · 원천 경로 포함', b.startsWith('<!--') && b.endsWith('-->\n') && b.split('\n').length===2 && b.includes('self_diagnosis_20261015.md'));
const r=sdPickLatest_(real,C.REPORT_RE);
chk('실제 ops/analysis 목록에서 보고를 찾는다', r!==null && /^self_diagnosis_\d{8}\.md$/.test(r.name));
chk('출력 이름 셋이 서로 다르고 결정함 내보내기와 겹치지 않는다', new Set([C.OUT_REPORT,C.OUT_PROPOSED,C.OUT_SIGNALS,'decision_inbox.csv']).size===4);
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
