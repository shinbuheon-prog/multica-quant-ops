// v7.1.4 — 접을 열을 머리글 이름으로 찾아 그룹+접기 하는지, 스위치 off면 건드리지 않는지, 실패해도 표는 정상 반환하는지 (node tests/gas_v714_fold.js <gs 파일>)
const fs = require('fs'); const src = fs.readFileSync(process.argv[2], 'utf8');
const m = src.match(/var CANDIDATES_FOLD_VALUATION = true;[\s\S]*$/);
if (!m) { console.error('NG v7.1.4 블록 없음'); process.exit(1); }
function run(head, opts) {
  const calls = { grouped: [], collapsed: 0, audit: [] };
  const sheet = {
    getLastColumn: () => head.length, getMaxRows: () => 100,
    getRange: (r, c, nr, nc) => ({ getValues: () => [head], shiftColumnGroupDepth: (d) => { if (opts.throwOn) throw new Error('boom'); calls.grouped.push([c, d]); } }),
    collapseAllColumnGroups: () => { calls.collapsed++; },
  };
  const ctx = { sheet_: () => sheet, CANDIDATES: { SHEET: '투자대기' }, audit_: (a, b, c) => calls.audit.push(b), refreshCandidates_: () => 21 };
  const code = m[0] + (opts.off ? '\nCANDIDATES_FOLD_VALUATION = false;' : '') + '\nreturn refreshCandidates_();';
  const ret = new Function(...Object.keys(ctx), code)(...Object.values(ctx));
  return { ret, calls };
}
const head = ['구분', '티커', '종목명', '태그', '목표주가(보수)', '현재가', '내재가치여력%', '컨센서스목표주가'];
let r = run(head, {});
if (r.ret !== 21) { console.error('NG 반환값', r.ret); process.exit(1); }
if (JSON.stringify(r.calls.grouped) !== '[[5,1],[7,1]]') { console.error('NG 그룹 열', JSON.stringify(r.calls.grouped)); process.exit(1); }
if (r.calls.collapsed !== 1) { console.error('NG 접기 호출', r.calls.collapsed); process.exit(1); }
r = run(['구분', '티커', '태그'], {});
if (r.calls.grouped.length !== 0 || r.calls.collapsed !== 0) { console.error('NG 열 없으면 무변경'); process.exit(1); }
r = run(head, { off: true });
if (r.calls.grouped.length !== 0 || r.calls.collapsed !== 0) { console.error('NG 스위치 off인데 접음'); process.exit(1); }
r = run(head, { throwOn: true });
if (r.ret !== 21 || r.calls.audit.indexOf('주의') < 0) { console.error('NG 실패해도 표는 정상 반환 + 주의 기록', r.ret, r.calls.audit); process.exit(1); }
console.log('OK v7.1.4 — 이름으로 열 찾기 · 그룹+접기 · 스위치 off 무변경 · 실패 시 표 정상');
