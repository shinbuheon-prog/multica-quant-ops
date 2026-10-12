// GAS v7.0 대조용 — node --require로 싣는다(tests/test_gas_v70.py가 NODE_OPTIONS로 건다).
// GAS_V70_MAP(JSON {절대경로: 내용})에 있는 gas 파일은 읽을 때 그 내용을 돌려준다 — 함수 본문만
// 「순서대로 실은 것의 마지막 정의」 또는 「v7.0의 정의」로 바꾼 사본이다. 시험 스크립트는 고치지 않는다.
// GAS_V70_LOG가 있으면 이 프로세스가 찍는 줄을 「<스크립트 인자>\t<줄>」로 덧붙이고, 끝에 종료코드를 적는다.
const fs = require('fs'), path = require('path');
const readOrig = fs.readFileSync;
const map = process.env.GAS_V70_MAP ? JSON.parse(readOrig(process.env.GAS_V70_MAP, 'utf8')) : {};
fs.readFileSync = function (p, ...rest) {
  const k = typeof p === 'string' ? path.resolve(p) : null;
  if (k && Object.prototype.hasOwnProperty.call(map, k)) {
    const enc = typeof rest[0] === 'string' ? rest[0] : rest[0] && rest[0].encoding;
    return enc ? map[k] : Buffer.from(map[k], 'utf8');
  }
  return readOrig.call(this, p, ...rest);
};
if (process.env.GAS_V70_LOG && process.argv[1]) {
  const key = [process.argv[1], ...process.argv.slice(2)].map(a => path.basename(a)).join(' ');
  const put = s => fs.appendFileSync(process.env.GAS_V70_LOG, String(s).split('\n').filter(Boolean).map(l => key + '\t' + l + '\n').join(''));
  const write = process.stdout.write.bind(process.stdout);
  process.stdout.write = (chunk, ...rest) => { put(chunk); return write(chunk, ...rest); };
  // 잡히지 않은 예외는 첫 줄만 「#err」로 남긴다(처리 방식은 바꾸지 않는다 — 그대로 죽는다)
  process.on('uncaughtExceptionMonitor', e => put('#err ' + String(e && e.message || e).split('\n')[0]));
  process.on('exit', code => put('#exit ' + code));
}
