// GAS v6.2 부대표 순수 함수 검사 — tests/test_gas_v6.py가 node로 부른다. 인자: <v6.2 gs>
const fs=require('fs');
const s=fs.readFileSync(process.argv[2],'utf8'); eval(s.slice(0,s.indexOf('/* ───────── 시트')));
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
// 시각: KST(+540분) '2026-10-10 0:24' = UTC 2026-10-09 15:24
chk('KST 문자열 → UTC', vpParseStamp_('2026-10-10 0:24',540)===Date.UTC(2026,9,9,15,24));
chk('Date 그대로', vpParseStamp_(new Date(Date.UTC(2026,0,1)),540)===Date.UTC(2026,0,1));
chk('못 읽으면 null', vpParseStamp_('어제',540)===null);
const now=Date.UTC(2026,9,10,0,0); // KST 10-10 09:00
const rows=[['2026-10-09 8:00','a','OK',''],   // KST 10-09 08:00 = 25시간 전 → 제외
            ['2026-10-09 10:00','b','OK',''],
            ['2026-10-09 23:00','c','주의',''],
            ['2026-10-10 0:30','d','NG','x'.repeat(300)],
            ['2026-10-10 0:31','e','WARN',''],
            ['2026-10-10 0:32','f','?',''],
            ['2026-10-11 9:00','g','NG','미래']];   // 미래 → 제외
const a=vpAuditSummary_(rows,now,24,540,10);
chk('24시간 창 · 결과 분류', a.ok===1&&a.warn===2&&a.ng===1&&a.other===1);
chk('NG 상세 200자 자름', a.ngItems.length===1&&a.ngItems[0].fn==='d'&&a.ngItems[0].detail.length===200);
const many=Array.from({length:15},(_,i)=>['2026-10-10 0:'+(10+i),'n'+i,'NG','']);
chk('NG는 최근 keep건만', vpAuditSummary_(many,now,24,540,10).ngItems.length===10);
const runs=[{name:'Run pipeline',head_branch:'main',status:'completed',conclusion:'success',created_at:'t3',html_url:'u3',event:'schedule'},
            {name:'Deploy web',head_branch:'main',status:'completed',conclusion:'failure',created_at:'t2'},
            {name:'Run pipeline',head_branch:'main',status:'completed',conclusion:'failure',created_at:'t1'},
            {name:'Run pipeline',head_branch:'feature',status:'completed',conclusion:'failure',created_at:'t0'}];
const w=vpLatestRuns_(runs);
chk('워크플로별 최신 · main만', w.length===2&&w[0].name==='Run pipeline'&&w[0].last.conclusion==='success'&&w[0].seen===2);
chk('최근 실패 수', w[0].fails===1&&w[1].fails===1);
chk('빈 입력', vpLatestRuns_(null).length===0);
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
