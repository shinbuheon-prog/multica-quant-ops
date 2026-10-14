// v7.1.1 — cdGrid_가 구분 'US'만 남기는지 (node tests/gas_v711_only_sec.js <gs 파일>)
const fs = require('fs'); const src = fs.readFileSync(process.argv[2], 'utf8');
const m = src.match(/var CANDIDATES_ONLY_SEC = true;[\s\S]*?function cdGrid_\(header, rows\) \{[\s\S]*?\n\}/);
if (!m) { console.error('NG cdGrid_ v7.1.1 블록 없음'); process.exit(1); }
eval(m[0]);
const header = ['구분', '티커'];
const rows = [{ 구분: 'US', 티커: 'AAPL' }, { 구분: 'TYO', 티커: '7203' }, { 구분: 'NASDAQ', 티커: 'ARQQ' }, { 구분: ' US ', 티커: 'MSFT' }, { 티커: 'NOCOL' }];
const g = cdGrid_(header, rows);
const got = g.slice(1).map(r => r[1]).join(',');
if (got !== 'AAPL,MSFT') { console.error('NG 남은 행', got); process.exit(1); }
if (g[0].join(',') !== '구분,티커') { console.error('NG 머리글'); process.exit(1); }
console.log('OK cdGrid_ v7.1.1 — US만 남김 · 공백 trim · 구분 없는 행 제외');
