// GAS v6.6 순수 함수 검사 — tests/test_gas_v6.py가 node로 부른다. 인자: <v6.2 gs> <v6.3 gs> <v6.6 gs>
const fs=require('fs');
const cut=p=>{const s=fs.readFileSync(p,'utf8');return s.slice(0,s.indexOf('/* ───────── 시트'));};
eval(cut(process.argv[2])+'\n'+cut(process.argv[3])+'\nvar V63_FRESH=vpFreshness_;\n'+cut(process.argv[4]));
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};

// ① 래퍼 — 시도 · 성공 · 오류, 예외는 다시 던진다
const mem={};const store={get:k=>k in mem?mem[k]:null,set:(k,v)=>{mem[k]=v;}};
let t=0;const clock=()=>'2026-10-12 10:00:0'+(t++);
const got=vpJobRun_('runAll',()=>42,store,clock);
let r=JSON.parse(mem['VP_JOB:runAll']);
chk('정상 → 값 그대로 · 시도/성공 기록 · 오류 빈칸', got===42&&r.last_attempt_at==='2026-10-12 10:00:00'&&r.last_success_at==='2026-10-12 10:00:01'&&r.last_error==='');
let thrown=null;
try{vpJobRun_('runAll',()=>{throw new Error('x'.repeat(300)+'\n줄');},store,clock);}catch(e){thrown=e;}
r=JSON.parse(mem['VP_JOB:runAll']);
chk('예외 → 다시 던진다', thrown&&thrown.message.startsWith('xxx'));
chk('예외 → last_error 앞 200자 · 성공 시각은 이전 값 유지', r.last_error.length===200&&r.last_error.startsWith('Error: x')&&r.last_success_at==='2026-10-12 10:00:01'&&r.last_attempt_at==='2026-10-12 10:00:02');
chk('실패 상태', vpJobState_(r)==='실패');
vpJobRun_('runAll',()=>1,store,clock);
r=JSON.parse(mem['VP_JOB:runAll']);
chk('다시 성공 → 오류 칸 비움 · 성공', r.last_error===''&&vpJobState_(r)==='성공');
const bad={get:()=>{throw new Error('속성 고장');},set:()=>{throw new Error('속성 고장');}};
chk('기록 쓰기가 고장 나도 작업은 돈다', vpJobRun_('a',()=>7,bad,clock)===7);
mem['VP_JOB:b']='{깨진';
vpJobRun_('b',()=>0,store,clock);
chk('깨진 이전 기록은 새로 시작', vpJobState_(JSON.parse(mem['VP_JOB:b']))==='성공');

// ② 상태 — 안 돌았나 / 실패했나 / 끊겼나
chk('기록 없음', vpJobState_(null)==='기록 없음'&&vpJobState_({})==='기록 없음');
chk('중단 의심(시도 뒤 성공·오류 없음 — 6분 한도 등)', vpJobState_({last_attempt_at:'2026-10-12 10:00:00',last_success_at:'2026-10-09 10:03:00',last_error:''})==='중단 의심');
chk('실행 중(자기 자신)', vpJobState_({last_attempt_at:'2026-10-12 11:00:00'},true)==='실행 중');
const jobs=vpJobsList_({'VP_JOB:runAll':mem['VP_JOB:runAll'],'VP_JOB:writeVpStatus_':'{"last_attempt_at":"2026-10-12 11:00:00","last_success_at":"2026-10-11 11:00:05","last_error":""}','VP_JOB:shannonRefresh':'{깨진'},VP_JOBS.NAMES,'writeVpStatus_');
chk('jobs = 명단 순서 · 5개', jobs.map(j=>j.name).join()===VP_JOBS.NAMES.join()&&jobs.length===5);
chk('jobs 필드', jobs.every(j=>['name','last_attempt_at','last_success_at','last_error','state'].every(k=>k in j)));
chk('jobs 상태', jobs[0].state==='기록 없음'&&jobs[1].state==='성공'&&jobs[2].state==='기록 없음'&&jobs[4].state==='실행 중'&&jobs[0].last_attempt_at===null);
chk('jobs에 보유·NAV 계열 이름 없음', !jobs.some(j=>VP_FIX.META_DENY.test(j.name)||Object.keys(j).some(k=>VP_FIX.META_DENY.test(k))));
chk('vpSafeMeta_ 거름망 그대로', !('NAV' in vpSafeMeta_({'NAV':1,'현금':2,'지표 불러온 시각':'x'}))&&!('현금' in vpSafeMeta_({'현금':2})));

// ③ Actions — 명단 이름별 마지막 1건, 못 찾으면 「조회 안 됨」
chk('명단 8개 · 중복 없음', VP_WATCH.WORKFLOWS.length===8&&new Set(VP_WATCH.WORKFLOWS).size===8);
const run={status:'completed',conclusion:'failure',created_at:'2026-10-12T00:10:00Z',html_url:'u',event:'schedule'};
const wa=vpWatchActions_(VP_WATCH.WORKFLOWS,{'Run pipeline':{ok:true,run:run},'Verify tags':{ok:true,run:null},'Deploy web':{ok:false,reason:'HTTP 500'}});
chk('결과도 명단 순서 · 8개', wa.length===8&&wa.map(w=>w.name).join()===VP_WATCH.WORKFLOWS.join());
chk('찾은 이름 → 마지막 1건 그대로', wa[1].conclusion==='failure'&&wa[1].at==='2026-10-12T00:10:00Z'&&wa[1].event==='schedule'&&!('reason' in wa[1]));
chk('목록에 없는 이름 → 조회 안 됨', wa[0].conclusion==='조회 안 됨'&&/목록에 없음/.test(wa[0].reason));
chk('회차 없음 → 조회 안 됨', wa[5].conclusion==='조회 안 됨'&&/main 회차 없음/.test(wa[5].reason));
chk('조회 실패 → 조회 안 됨 + 사유', wa[3].conclusion==='조회 안 됨'&&wa[3].reason==='HTTP 500');
chk('진행 중 회차는 conclusion null · status 유지', vpWatchActions_(['Run pipeline'],{'Run pipeline':{ok:true,run:{status:'in_progress',conclusion:null}}})[0].status==='in_progress');
chk('found 없음 → 전부 조회 안 됨', vpWatchActions_(VP_WATCH.WORKFLOWS,null).every(w=>w.conclusion==='조회 안 됨'));

// ④ 주말 정책 자리 — 기본값은 v6.3과 같은 결과
const now=Date.UTC(2026,9,11,11,57);
const same=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].every(d=>{
  const a=vpFreshness_('2026-10-10 0:24',now,540,d),b=V63_FRESH('2026-10-10 0:24',now,540,d);
  return a.stale===b.stale&&a.limit_hours===b.limit_hours&&a.age_hours===b.age_hours;});
chk('기본 정책 = v6.3 동작(7요일)', same);
chk('기본 한도: 일 50 · 그 밖 26', vpFreshLimit_('Sun')===50&&vpFreshLimit_('Sat')===26&&vpFreshLimit_('Mon')===26);
VP_FRESH_POLICY.BY_WEEKDAY.Mon=80;
chk('정책에 월요일을 넣으면 그 값을 쓴다', vpFreshness_('2026-10-10 0:24',now,540,'Mon').limit_hours===80);
delete VP_FRESH_POLICY.BY_WEEKDAY.Mon;
chk('못 읽은 시각 → 낡음 · 한도 표시', vpFreshness_('',now,540,'Tue').stale===true&&vpFreshness_('',now,540,'Tue').limit_hours===26);
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
