// GAS v6.3 순수 함수 검사 — tests/test_gas_v6.py가 node로 부른다. 인자: <v6.2 gs> <v6.3 gs>
const fs=require('fs');
const cut=p=>{const s=fs.readFileSync(p,'utf8');return s.slice(0,s.indexOf('/* ───────── 시트'));};
eval(cut(process.argv[2])+'\n'+cut(process.argv[3]));
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
const m=vpSafeMeta_({'NAV':'1','현금':'0','보유현황 내보낸 시각':'x','평가 시각':'x','평가불가 종목':'없음',
  '지표 불러온 시각':'2026-10-10 0:24','환율 USDKRW':'1341','결정함 새로고침':'13행','실행기록 행수':'400'});
chk('보유·NAV 계열 제거', !('NAV' in m)&&!('현금' in m)&&!('보유현황 내보낸 시각' in m)&&!('평가 시각' in m));
chk('나머지 유지', m['지표 불러온 시각']&&m['환율 USDKRW']&&m['결정함 새로고침']&&m['실행기록 행수']);
chk('빈 입력', Object.keys(vpSafeMeta_(null)).length===0);
const now=Date.UTC(2026,9,11,11,57); // KST 10-11(일) 20:57
const f=vpFreshness_('2026-10-10 0:24',now,540,'Sun');
chk('나이 계산(44.55h)', Math.abs(f.age_hours-44.55)<0.06);
chk('일요일 50h 이내 → 낡음 아님', f.stale===false);
chk('월요일 26h 초과 → 낡음', vpFreshness_('2026-10-10 0:24',now,540,'Mon').stale===true);
chk('못 읽으면 낡음', vpFreshness_('',now,540,'Tue').stale===true&&vpFreshness_('',now,540,'Tue').age_hours===null);
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
