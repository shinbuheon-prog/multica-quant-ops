// GAS v7.0 전체 교체판 대조 — tests/test_gas_v70.py가 node로 부른다.
// 인자: <v7.0> <v6.0> <v6.1> … <v6.8>  (뒤쪽은 시트 편집기에 붙은 순서 그대로)
// 두 경우를 각각 빈 vm 문맥에 한 스크립트로 싣고(시트 · 네트워크는 부르지 않는다 — 맨 바깥 줄만 돈다),
// 남은 전역을 이름 · 종류 · 값(함수는 본문 글자, 객체는 펼친 값)으로 하나씩 대조한다.
const fs = require('fs'), vm = require('vm');
let ok = 0, ng = 0; const chk = (n, c) => { console.log((c ? 'OK ' : 'NG ') + n); c ? ok++ : ng++; };
const [V70, ...SEQ] = process.argv.slice(2).map(p => fs.readFileSync(p, 'utf8'));

function load(src) {
  const ctx = vm.createContext({});
  let err = null;
  try { vm.runInContext(src, ctx, { filename: 'Code.gs' }); } catch (e) { err = e; }
  return { ctx, err };
}
// 값 펼치기: 함수는 본문 글자, 정규식은 글자, 나머지는 키 순서대로
function flat(v, seen = new Set()) {
  if (typeof v === 'function') return 'fn:' + Function.prototype.toString.call(v);
  if (v === null || typeof v !== 'object') return typeof v + ':' + String(v);
  if (seen.has(v)) return '[순환]';
  seen.add(v);
  if (Object.prototype.toString.call(v) === '[object RegExp]') return 're:' + String(v);
  if (Object.prototype.toString.call(v) === '[object Date]') return 'date:' + v.getTime();
  const keys = Object.getOwnPropertyNames(v).sort();
  return (Array.isArray(v) ? 'arr{' : 'obj{') + keys.map(k => k + '=' + flat(v[k], seen)).join(',') + '}';
}

const seq = load(SEQ.join('\n'));
const one = load(V70);
chk('순서대로 실은 것: 맨 바깥 줄이 오류 없이 돈다', seq.err === null);
chk('v7.0: 맨 바깥 줄이 오류 없이 돈다', one.err === null);
if (seq.err) console.log('  ' + seq.err);
if (one.err) console.log('  ' + one.err);

const a = Object.getOwnPropertyNames(seq.ctx).sort(), b = Object.getOwnPropertyNames(one.ctx).sort();
const onlyA = a.filter(n => !b.includes(n)), onlyB = b.filter(n => !a.includes(n));
chk(`전역 이름이 같다 (${a.length}개)`, onlyA.length === 0 && onlyB.length === 0);
if (onlyA.length || onlyB.length) console.log('  순서대로에만:', onlyA.join(','), '/ v7.0에만:', onlyB.join(','));

const fns = a.filter(n => typeof seq.ctx[n] === 'function');
const vals = a.filter(n => typeof seq.ctx[n] !== 'function');
const diffFn = fns.filter(n => flat(seq.ctx[n]) !== flat(one.ctx[n]));
const diffVal = vals.filter(n => flat(seq.ctx[n]) !== flat(one.ctx[n]));
chk(`함수 ${fns.length}개: 이름마다 본문이 글자까지 같다`, diffFn.length === 0);
if (diffFn.length) console.log('  다름:', diffFn.join(','));
chk(`설정값 · 객체 ${vals.length}개: 펼친 값이 같다 (METRIC_TIER_MAP_ · VP_FIX.META_DENY · VP_JOBS.NAMES 포함)`, diffVal.length === 0);
if (diffVal.length) console.log('  다름:', diffVal.join(','));
// v6.7 안전장치가 v6.6 진짜 vpJob_를 덮지 않았는지(순서가 바뀌면 여기서 갈린다)
chk('두 경우 모두 vpJob_는 v6.6 진짜(vpJobRun_을 부른다)', /vpJobRun_/.test(String(seq.ctx.vpJob_)) && /vpJobRun_/.test(String(one.ctx.vpJob_)));
chk('두 경우 모두 VP_JOBS.NAMES에 shannonReview_가 한 번', [seq, one].every(x => x.ctx.VP_JOBS.NAMES.filter(n => n === 'shannonReview_').length === 1));
console.log(`전역 ${a.length} · 함수 ${fns.length} · 값 ${vals.length}`);
console.log(`ok ${ok} ng ${ng}`); process.exit(ng ? 1 : 0);
