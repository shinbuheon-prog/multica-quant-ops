// v7.1.3 — cdGrid_가 US만 남기고 앞 열을 묶으며 컨센서스여력% 빈 열을 끼우는지 (node tests/gas_v713_layout.js <gs 파일>)
const fs = require('fs'); const src = fs.readFileSync(process.argv[2], 'utf8');
const m = src.match(/var CANDIDATES_ONLY_SEC = \(typeof[\s\S]*?function cdGrid_\(header, rows\) \{[\s\S]*?\n\}/);
if (!m) { console.error('NG cdGrid_ v7.1.3 블록 없음'); process.exit(1); }
eval(m[0]);
const header = ['구분', '티커', '종목명', '투자점수', '내재가치여력%', '목표주가(보수)', 'P/S', '컨센서스목표주가', '컨센서스n', '태그'];
const rows = [{ 구분: 'US', 티커: 'AAPL', 종목명: 'Apple', 투자점수: '7', '내재가치여력%': '-69', '목표주가(보수)': '$109', 'P/S': '9.7', 컨센서스목표주가: '429', 컨센서스n: '40', 태그: '저평가(이력)' },
              { 구분: 'TYO', 티커: '7203', 태그: '관망' }];
const g = cdGrid_(header, rows);
const want = '구분,티커,종목명,태그,목표주가(보수),내재가치여력%,컨센서스목표주가,컨센서스여력%,컨센서스n,투자점수,P/S';
if (g[0].join(',') !== want) { console.error('NG 머리글', g[0].join(',')); process.exit(1); }
if (g.length !== 2 || g[1][1] !== 'AAPL') { console.error('NG 행', JSON.stringify(g)); process.exit(1); }
if (g[1].join('|') !== 'US|AAPL|Apple|저평가(이력)|$109|-69|429||40|7|9.7') { console.error('NG 값 자리', g[1].join('|')); process.exit(1); }
// 머리글에 없는 앞 열(컨센서스n 등)이 빠져도 깨지지 않는다
const g2 = cdGrid_(['구분', '티커', '태그'], [{ 구분: 'US', 티커: 'X', 태그: 't' }]);
if (g2[0].join(',') !== '구분,티커,태그,컨센서스여력%') { console.error('NG 열 없음 처리', g2[0].join(',')); process.exit(1); }
console.log('OK cdGrid_ v7.1.3 — US만 · 앞 열 묶음 · 컨센서스여력% 빈 열 · 값 자리 유지');
