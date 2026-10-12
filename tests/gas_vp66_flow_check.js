// GAS v6.6 흐름 검사 — 가짜 Apps Script(시트 · 속성 · Drive · UrlFetch)로 v6.2~v6.6을 이어 붙여
// vpRunAllDaily · vpDaily가 jobs와 actions를 어떻게 남기는지 본다. 인자: <v6.2> <v6.3> <v6.4> <v6.5> <v6.6>
const fs=require('fs');
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};

// ── 가짜 Apps Script ──
const props={}, drive={}, auditLog=[], calls=[];
let WD='Mon', RUNALL_THROWS=false, ACTIONS_CODE=200;
const PropertiesService={getScriptProperties:()=>({getProperty:k=>k in props?props[k]:null,setProperty:(k,v)=>{props[k]=v;},getProperties:()=>Object.assign({},props)})};
let sec=0;
const Utilities={formatDate:(d,tz,f)=>f==='Z'?'+0900':'2026-10-12 10:00:'+String(sec++).padStart(2,'0')};
const sheetOf=v=>({getLastRow:()=>v.length,getDataRange:()=>({getValues:()=>v}),getRange:(r,c,n)=>({getValues:()=>v.slice(r-1,r-1+n)})});
const META=[['키','값'],['지표 불러온 시각','2026-10-12 10:01'],['NAV','123'],['현금','9'],['보유현황 내보낸 시각','x']];
const ss={getSpreadsheetTimeZone:()=>'Asia/Seoul',getSheetByName:n=>n==='_메타'?sheetOf(META):null};
const ss_=()=>ss, stamp_=()=>'2026-10-12 11:00', weekdayShort_=()=>WD, githubPat_=()=>'pat';
const audit_=(fn,res,d)=>auditLog.push([fn,res,String(d)]);
const writeDriveText_=(n,t)=>{drive[n]=t;};
const CFG={SHEET_CONN:'연결상태',SHEET_AUDIT:'감사로그',SHEET_META:'_메타'}, GITHUB_SYNC_CONFIG={REPO:'o/r'};
const WF=['Refresh daily prices','Run pipeline','Condition cards daily','Deploy web','Notify signals','Verify tags','Verify pipeline']
  .map((n,i)=>({id:i+1,name:n})).concat([{id:99,name:'Self diagnosis'}]);   // Rescan ledger는 일부러 뺀다
const UrlFetchApp={fetch:url=>{
  calls.push(url);
  if(/\/workflows\?/.test(url)) return {getResponseCode:()=>ACTIONS_CODE,getContentText:()=>JSON.stringify({workflows:WF})};
  const id=+/workflows\/(\d+)\/runs/.exec(url)[1];
  if(id===4) return {getResponseCode:()=>500,getContentText:()=>''};
  const runs=id===6?[]:[{status:'completed',conclusion:id===2?'failure':'success',created_at:'2026-10-12T0'+id+':00:00Z',html_url:'u'+id,event:'schedule'}];
  return {getResponseCode:()=>200,getContentText:()=>JSON.stringify({workflow_runs:runs})};
}};
function runAll(){calls.push('runAll'); if(RUNALL_THROWS) throw new Error('지표 탭 없음');}
function shannonRefresh(){calls.push('shannonRefresh');}
function mirrorSelfDiagnosis_(){calls.push('mirror');}

const src=process.argv.slice(2).map(p=>fs.readFileSync(p,'utf8')).join('\n');
eval(src.replace(/^function (runAll|shannonRefresh|mirrorSelfDiagnosis_|mirrorVpInputs_)\(/mg,'function __old_$1('));
function mirrorVpInputs_(){calls.push('vpInputs');}
const job=n=>JSON.parse(props['VP_JOB:'+n]||'null');

// 1) 평일 정상
vpRunAllDaily();
chk('평일: runAll · shannonRefresh 둘 다 돈다', calls.includes('runAll')&&calls.includes('shannonRefresh'));
chk('평일: 세 작업 모두 시도·성공 기록', ['vpRunAllDaily','runAll','shannonRefresh'].every(n=>job(n)&&job(n).last_success_at>=job(n).last_attempt_at&&job(n).last_error===''));

// 2) runAll 실패 — shannon은 돌고, vpRunAllDaily는 둘 다 돈 뒤 던진다
RUNALL_THROWS=true; calls.length=0; let thrown=null;
try{vpRunAllDaily();}catch(e){thrown=e;}
chk('runAll 실패: shannonRefresh는 그래도 돈다', calls.includes('shannonRefresh'));
chk('runAll 실패: vpRunAllDaily가 다시 던진다', thrown&&/runAll: Error: 지표 탭 없음/.test(thrown.message));
chk('runAll 실패: last_error 기록 · shannon은 성공', job('runAll').last_error==='Error: 지표 탭 없음'&&job('shannonRefresh').last_error===''&&/runAll/.test(job('vpRunAllDaily').last_error));
chk('runAll 실패: 감사로그 NG 유지', auditLog.some(a=>a[0]==='vpRunAllDaily'&&a[1]==='NG'));

// 3) 주말 — runAll은 시도 안 함, vpRunAllDaily는 성공
RUNALL_THROWS=false; WD='Sat'; calls.length=0; const before=job('runAll').last_attempt_at;
vpRunAllDaily();
chk('주말: runAll 안 부름 · runAll 시도 시각 그대로', !calls.includes('runAll')&&job('runAll').last_attempt_at===before);
chk('주말: vpRunAllDaily 성공(오류 칸 비움)', job('vpRunAllDaily').last_error===''&&vpJobState_(job('vpRunAllDaily'))==='성공');

// 4) 중단 의심 흉내 — runAll 시도만 있고 끝이 없음
props['VP_JOB:runAll']=JSON.stringify({last_attempt_at:'2026-10-12 10:59:59',last_success_at:'2026-10-12 10:00:01',last_error:''});

// 5) vpDaily → vp_status
WD='Mon'; calls.length=0;
vpDaily();
chk('vpDaily: 미러 · 사본 · 상태 모두 돈다', calls.includes('mirror')&&calls.includes('vpInputs'));
const st=JSON.parse(drive['vp_status_latest.json']);
chk('vp_status.jobs 5개 · 필드', st.jobs.length===5&&st.jobs.every(j=>['name','last_attempt_at','last_success_at','last_error','state'].every(k=>k in j)));
const by=Object.fromEntries(st.jobs.map(j=>[j.name,j]));
chk('jobs: runAll 중단 의심 · writeVpStatus_ 실행 중 · mirror 성공', by.runAll.state==='중단 의심'&&by.writeVpStatus_.state==='실행 중'&&by.mirrorSelfDiagnosis_.state==='성공');
chk('meta: NAV · 현금 · 보유 줄 없음', !('NAV' in st.meta)&&!('현금' in st.meta)&&!('보유현황 내보낸 시각' in st.meta)&&st.meta['지표 불러온 시각']);
chk('JSON 어디에도 NAV · 현금 · 보유 키 없음', !/"(NAV|현금|보유[^"]*)":/.test(drive['vp_status_latest.json']));
const aw=st.actions.workflows;
chk('actions: 명단 8개 순서 그대로', aw.length===8&&aw.map(w=>w.name).join()===VP_WATCH.WORKFLOWS.join());
chk('actions: Run pipeline 마지막 1건 failure', aw[1].conclusion==='failure'&&aw[1].at==='2026-10-12T02:00:00Z');
chk('actions: Rescan ledger(목록에 없음) · Verify tags(회차 없음) · Deploy web(500) → 조회 안 됨',
    aw[7].conclusion==='조회 안 됨'&&aw[5].conclusion==='조회 안 됨'&&aw[3].conclusion==='조회 안 됨'&&aw[3].reason==='HTTP 500');
chk('actions: 명단 밖(Self diagnosis)은 조회하지 않는다', !calls.some(u=>/workflows\/99\//.test(u)));
chk('actions: main · PR 제외 · 1건만 묻는다', calls.filter(u=>/\/runs\?/.test(u)).every(u=>/per_page=1&/.test(u)&&/branch=main/.test(u)&&/exclude_pull_requests=true/.test(u)));
chk('sheet_freshness: 기본 정책(월 26h)', st.sheet_freshness.limit_hours===26);
chk('writeVpStatus_ 끝난 뒤 성공 기록', vpJobState_(job('writeVpStatus_'))==='성공');

// 6) Actions 권한 없음 → 8개 모두 조회 안 됨, 멈추지 않는다
ACTIONS_CODE=403; vpDaily();
const st2=JSON.parse(drive['vp_status_latest.json']);
chk('권한 없음: ok false · 8개 모두 조회 안 됨 · 사유', st2.actions.ok===false&&st2.actions.workflows.length===8&&st2.actions.workflows.every(w=>w.conclusion==='조회 안 됨'&&/HTTP 403/.test(w.reason)));
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
