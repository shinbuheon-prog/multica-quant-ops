// GAS v6.4 순수 함수 검사 — tests/test_gas_v6.py가 node로 부른다. 인자: <v6.2 gs> <v6.4 gs> <vp_mirror.json>
const fs=require('fs');
const cut=p=>{const s=fs.readFileSync(p,'utf8');return s.slice(0,s.indexOf('/* ───────── 시트'));};
eval(cut(process.argv[2])+'\n'+cut(process.argv[3]));
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
const FB=VP_MIRROR.FILES;
const real=vpMirrorList_(fs.readFileSync(process.argv[4],'utf8'),FB);
chk('레포 목록을 쓴다', real.from==='repo'&&real.skipped.length===0);
chk('레포 목록 전부 · 헤드라인 포함', real.files.length===JSON.parse(fs.readFileSync(process.argv[4],'utf8')).length&&real.files.some(f=>f[1]==='headlines_latest.csv'));
chk('v6.2 고정 6개가 레포 목록에 다 있다', FB.every(f=>real.files.some(g=>g[0]===f[0]&&g[1]===f[1])));
chk('BOM 붙어도 읽음', vpMirrorList_('﻿'+fs.readFileSync(process.argv[4],'utf8'),FB).from==='repo');
for (const [n,t] of [['null',null],['빈 문자열',''],['깨진 JSON','[{"src":'],['객체','{"src":"a"}'],['빈 배열','[]']]) {
  const r=vpMirrorList_(t,FB); chk('폴백: '+n, r.from==='fallback'&&r.files.length===6&&r.reason);
}
const mix=vpMirrorList_(JSON.stringify([
  {src:'ops/quant/candidates.csv',dst:'candidates_latest.csv'},
  {src:'ops/ledgers/positions.csv',dst:'positions_latest.csv'},
  {src:'ops/x/보유현황.csv',dst:'x_latest.csv'},
  {src:'../secret.txt',dst:'s_latest.csv'},
  {src:'ops/a.csv',dst:'a.csv'},
  {src:'ops/b.csv',dst:'candidates_latest.csv'},
  {src:'ops/c.md',dst:'c_latest.md'},
  {dst:'n_latest.csv'}]),FB);
chk('규칙 어긴 항목만 뺀다', mix.from==='repo'&&mix.files.length===1&&mix.skipped.length===7);
chk('보유·positions 거름', !mix.files.some(f=>/positions|보유/.test(f[0])));
const allBad=vpMirrorList_(JSON.stringify([{src:'ops/ledgers/positions.csv',dst:'p_latest.csv'}]),FB);
chk('유효 0이면 폴백', allBad.from==='fallback'&&allBad.files.length===6&&allBad.skipped.length===1);
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
