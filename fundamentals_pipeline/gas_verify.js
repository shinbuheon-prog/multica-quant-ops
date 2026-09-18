/* GAS 순수 계산부 검증.
 *
 * ★ 중요한 점: 이 파일은 **실제로 배포되는 Code.gs를 읽어서** 그 안의
 *   ==PURE-START== ~ ==PURE-END== 구간을 그대로 실행합니다.
 *   코드를 여기에 복사해 두면 「복사본은 맞는데 원본은 틀린」 상태가 생깁니다.
 *   시트 안에서는 숫자를 눈으로 볼 수밖에 없으니, 밖에서 한 번 대 봅니다.
 */
const fs = require('fs');
const SRC = fs.readFileSync('/home/claude/gas/Code.gs', 'utf8');
const m = SRC.match(/\/\/ ==PURE-START==([\s\S]*?)\/\/ ==PURE-END==/);
if (!m) { console.error('PURE 블록을 찾지 못했다 — Code.gs가 바뀌었다'); process.exit(1); }

const CFG = { TOL_ABS: 0.5, TOL_REL: 1e-9 };
eval(m[1]);   // foldLedger_ · resolvePrice_ · dailyReturn_ · drawdownSeries_ · rebalance_ · num_ · near_

let OK = 0, NG = 0;
function chk(name, a, b, tol) {
  let good;
  if (typeof a === 'number' && typeof b === 'number') good = Math.abs(a - b) <= (tol === undefined ? 1e-6 : tol);
  else good = JSON.stringify(a) === JSON.stringify(b);
  console.log((good ? '  OK ' : '  NG ') + name + (good ? '' : `   (${JSON.stringify(a)} vs ${JSON.stringify(b)})`));
  good ? OK++ : NG++;
}

// ───────────────────────────────── ① 이동평균 + 거래환율 고정
console.log('① 취득원가 — 거래 시점 환율로 굳는가');
const L1 = [
  { row: 2, date: '2026-08-01', id: 'T1', kind: '매수', ticker: 'AAPL', qty: 10, price: 100, fee: 1, fx: 1300 },
  { row: 3, date: '2026-08-05', id: 'T2', kind: '매수', ticker: 'AAPL', qty: 10, price: 120, fee: 1, fx: 1400 },
  { row: 4, date: '2026-08-20', id: 'T3', kind: '매도', ticker: 'AAPL', qty: 5, price: 150, fee: 2, fx: 1500 },
];
const R1 = foldLedger_(L1, 0);
const P1 = R1.pos['AAPL'];
chk('오류 0건', R1.errs, []);
chk('보유수량 15', P1.qty, 15);
chk('평균단가(현지) = 2202/20 = 110.1', P1.costLocal / P1.qty, 110.1);
// 매수 2건의 가중평균 = 2,982,700/20 = 149,135. **매도해도 평단은 그대로**여야 한다 —
// 이동평균법의 정의다. 매도가 평단을 움직이면 실현손익이 두 번 계상된다.
chk('평균단가(원) = 149,135 — 매도 후에도 유지', P1.costBase / P1.qty, 149135, 1e-6);
// ★ 오늘 환율(1500)로 과거 매수를 다시 계산하면 149,135가 아니라 165,150이 나온다.
//   그 차이가 곧 취득원가에 섞여 든 환차손익이다.
chk('오늘 환율로 재계산한 값과 **다르다** (환차가 원가에 섞이지 않았다)',
    Math.abs(P1.costBase / 20 - 110.1 * 1500) > 1000, true);
chk('실현손익 = 1,122,000 − 745,675', P1.realized, 1122000 - 745675, 1e-6);
chk('잔여 취득원가', P1.costBase, 2982700 - 745675, 1e-6);
chk('현금 = −1,301,300 −1,681,400 +1,122,000', R1.cash, -1301300 - 1681400 + 1122000, 1e-6);

// ───────────────────────────────── ② 회계 항등식
console.log('\n② 항등식 — 현금 + 취득원가 = 시작현금 + 실현손익 + 현금이벤트');
const L2 = L1.concat([
  { row: 5, date: '2026-08-02', id: 'C1', kind: '입금', ticker: '', qty: null, price: 5000000, fee: 0, fx: 1 },
  { row: 6, date: '2026-08-21', id: 'C2', kind: '배당', ticker: '', qty: null, price: 100, fee: 0, fx: 1400 },
  { row: 7, date: '2026-08-22', id: 'C3', kind: '출금', ticker: '', qty: null, price: 200000, fee: 0, fx: 1 },
]);
const R2 = foldLedger_(L2, 1000000);
const sumCost = Object.keys(R2.pos).reduce((a, t) => a + R2.pos[t].costBase, 0);
const sumReal = Object.keys(R2.pos).reduce((a, t) => a + R2.pos[t].realized, 0);
const cashEv = 5000000 + 100 * 1400 - 200000;
chk('항등식 성립', R2.cash + sumCost, 1000000 + sumReal + cashEv, 1e-6);
chk('외부현금흐름은 입·출금만 (배당은 성과다)', R2.flows,
    { '2026-08-02': 5000000, '2026-08-22': -200000 });

// ───────────────────────────────── ③ 원장이 거부해야 하는 것
console.log('\n③ 거부');
const R3 = foldLedger_([
  { row: 2, date: 'd', id: 'X', kind: '매수', ticker: 'A', qty: 1, price: 10, fee: 0, fx: 1 },
  { row: 3, date: 'd', id: 'X', kind: '매수', ticker: 'A', qty: 1, price: 10, fee: 0, fx: 1 },
], 0);
chk('거래ID 중복 1건 잡음', R3.errs.length, 1);
chk('중복 행은 반영되지 않았다 (수량 1)', R3.pos['A'].qty, 1);

const R4 = foldLedger_([
  { row: 2, date: 'd', id: 'a', kind: '매수', ticker: 'A', qty: 1, price: 10, fee: 0, fx: 1 },
  { row: 3, date: 'd', id: 'b', kind: '매도', ticker: 'A', qty: 5, price: 10, fee: 0, fx: 1 },
], 0);
chk('보유 초과 매도 거부', R4.errs.length, 1);
chk('음수 보유수량이 생기지 않았다', R4.pos['A'].qty, 1);

const R5 = foldLedger_([
  { row: 2, date: 'd', id: 'a', kind: '이체', ticker: '', qty: null, price: 1, fee: 0, fx: 1 },
  { row: 3, date: 'd', id: 'b', kind: '매수', ticker: 'A', qty: 1, price: 10, fee: 0, fx: -1 },
], 0);
chk('모르는 구분 거부', R5.errs.filter(e => e.indexOf('구분') >= 0).length, 1);
chk('음수 환율 거부', R5.errs.filter(e => e.indexOf('환율') >= 0).length, 1);

const R6 = foldLedger_([
  { row: 2, date: 'd', id: '', kind: '매수', ticker: 'A', qty: 1, price: 10, fee: 0, fx: 1 },
], 0);
chk('거래ID 없음은 오류가 아니라 주의', [R6.errs.length, R6.warns.length], [0, 1]);

// ───────────────────────────────── ④ 가격 — 0으로 둔갑하지 않는가
console.log('\n④ 가격 해석 — 없는 값이 0원이 되지 않는가');
chk('실시간 우선', resolvePrice_(319.7, 300, '2026-08-28').src, '실시간');
chk('실시간 실패 → CSV 대체', resolvePrice_(null, 300, '2026-08-28').price, 300);
chk('대체 사실이 행에 남는다', resolvePrice_(null, 300, '2026-08-28').fallback, true);
chk('#N/A(빈 문자열) → 대체', resolvePrice_(num_(''), 300, 'd').price, 300);
chk('0은 가격이 아니다 → 대체', resolvePrice_(0, 300, 'd').price, 300);
chk('둘 다 없으면 **null이지 0이 아니다**', resolvePrice_(null, null, '').price, null);
chk('둘 다 없으면 ok=false', resolvePrice_(null, null, '').ok, false);
chk('음수 가격 거부', resolvePrice_(-5, null, '').ok, false);
chk('문자열 오류값 거부', resolvePrice_(num_('#N/A'), null, '').ok, false);

// ───────────────────────────────── ⑤ 성과 — 입금이 수익이 되지 않는가
console.log('\n⑤ 일간수익률 — 외부현금흐름 제거');
chk('입금 500만을 넣은 날, 진짜 수익률은 1%',
    dailyReturn_(10000000, 15100000, 5000000), 0.01, 1e-12);
chk('흐름을 안 빼면 51%가 된다 (그래서 빼야 한다)',
    dailyReturn_(10000000, 15100000, 0), 0.51, 1e-12);
chk('출금도 대칭', dailyReturn_(10000000, 5100000, -5000000), 0.01, 1e-12);
chk('전일 NAV가 없으면 null (0으로 나누지 않는다)', dailyReturn_(null, 100, 0), null);
chk('전일 NAV 0이면 null', dailyReturn_(0, 100, 0), null);

const D = drawdownSeries_([0.10, -0.20, 0.05]);
chk('누적지수 1.1 → 0.88 → 0.924', D[2].idx, 1.1 * 0.8 * 1.05, 1e-12);
chk('최고점은 1.1에서 굳는다', D[2].hwm, 1.1, 1e-12);
chk('드로다운 = 0.924/1.1 − 1', D[2].dd, 1.1 * 0.8 * 1.05 / 1.1 - 1, 1e-12);
chk('결측 수익률은 지수를 건너뛴다', drawdownSeries_([0.1, null, 0.1])[2].idx, 1.21, 1e-12);

// ───────────────────────────────── ⑥ 리밸런싱 단위
console.log('\n⑥ 리밸런싱 — 단위가 하나인가');
const RB = rebalance_([
  { ticker: 'A', target: 12.5, current: 15.0, band: 1 },
  { ticker: 'B', target: 12.5, current: 13.0, band: 1 },
  { ticker: 'C', target: 12.5, current: null, band: 1 },
  { ticker: 'D', target: null, current: 8.0, band: 1 },
], 100000000);
chk('편차 2.5%p > 밴드 1 → 축소', RB[0].act, '축소');
chk('금액 = −2.5% × NAV', RB[0].amount, -2500000, 1e-6);
chk('편차 0.5%p ≤ 밴드 → 유지 (무거래 밴드)', RB[1].act, '유지');
chk('가격 없는 종목은 조치를 만들지 않는다', RB[2].act, '가격없음');
// ★ 목표비중을 비율(0.125)로 적었을 때 1250%가 찍히던 부류의 버그.
//   단위가 하나면 이 검사가 성립한다.
chk('현재비중과 목표비중이 같은 단위 (합이 100 근처)',
    RB[0].target + RB[1].target + RB[2].target, 37.5, 1e-9);
// ★ 실사용자 코드 검수에서 발견: 목표비중 없는 종목(D)이 그냥 사라지면
//   호출부 주석("보유 중인데 전략에 없는 종목은 추가만 합니다. 지우지 않습니다")과
//   실제 동작이 어긋난다. 배열 길이가 그대로인지, 사라지지 않고 표시만 되는지를 검증한다.
chk('목표 없는 종목이 배열에서 사라지지 않는다', RB.length, 4);
chk('목표 없는 종목은 「목표없음」으로 표시된다 (조용히 삭제되지 않는다)', RB[3].act, '목표없음');
chk('목표 없는 종목은 금액을 만들지 않는다', RB[3].amount, null);

// ───────────────────────────────── ⑦ 허용오차
console.log('\n⑦ 허용오차 — 설정에서 오는가');
chk('near_는 CFG를 쓴다 (하드코딩 아님)', near_(1000000, 1000000.4), true);
chk('0.6원 차이는 잡는다', near_(1000000, 1000000.6), false);
chk('null은 통과시키지 않는다', near_(null, 0), false);

// ───────────────────────────────── ⑧ Shin Invest 성격 분류 — 새 판단을 만들지 않는가
console.log('\n⑧ characterOf_ — 기존 판정·건전성등급만으로 분류하는가');
chk('판정이 「고위험 투기」면 공격적', characterOf_('고위험 투기', 'C'), '공격적(비주류)');
chk('판정이 「투기적」이면 공격적 (건전성등급과 무관)', characterOf_('투기적', 'A'), '공격적(비주류)');
chk('판정 중립상단 + 건전성 A면 장기', characterOf_('중립 상단', 'A'), '장기(마켓체인저 후보)');
chk('판정 중립 + 건전성 B면 장기', characterOf_('중립', 'B'), '장기(마켓체인저 후보)');
chk('판정 중립이어도 건전성 C면 장기가 아니라 관망 (등급까지 봐야 한다)',
    characterOf_('중립', 'C'), '관망');
chk('판정 자체가 없으면(미채점) 분류불가 — 억지로 관망에 넣지 않는다',
    characterOf_('', ''), '분류불가(미채점)');
chk('판정이 「중립 하단」이면 장기도 공격적도 아닌 관망', characterOf_('중립 하단', 'B'), '관망');

// ───────────────────────────────── ⑨ 바구니매핑 표 배치 — 3열 격자 좌표가 어긋나지 않는가
console.log('\n⑨ bmapGrid_ / columnToLetter_ — 3개씩 줄바꿈하는 격자 좌표가 맞는가');
// 바구니 5개(게임·금융·리츠·방산·테크) — 3개는 한 줄에, 나머지 2개는 다음 줄로 넘어가는지 확인.
const BMG = bmapGrid_({
  AAPL: '테크', MRVL: '테크',
  ATI: '방산', AVAV: '방산',
  HOOD: '금융',
  O: '리츠',
  NCTY: '게임', TTWO: '게임',
});
chk('바구니 5개를 이름순으로 정렬한다 (가나다순)', BMG.map(g => g.basket),
    ['게임', '금융', '리츠', '방산', '테크']);
chk('바구니마다 종목도 이름순 정렬', BMG.find(g => g.basket === '테크').tickers, ['AAPL', 'MRVL']);
chk('종목 없는 바구니는 만들지 않는다 (빈 배열 취급 없음)', BMG.every(g => g.tickers.length > 0), true);

// 한 줄에 3개(BMAP_BLOCKS_PER_ROW) — 첫 3개(게임·금융·리츠)는 같은 titleRow를 공유.
chk('첫 줄 3개 바구니는 titleRow가 같다 (1행)',
    [BMG[0].titleRow, BMG[1].titleRow, BMG[2].titleRow], [1, 1, 1]);
chk('4번째 바구니(방산)부터 다음 줄로 넘어간다 (titleRow가 달라짐)',
    BMG[3].titleRow > BMG[2].titleRow, true);
chk('같은 줄의 5번째(테크)는 4번째(방산)와 titleRow가 같다', BMG[4].titleRow, BMG[3].titleRow);

// 열(가로) 배치 — 블록당 4칸(종목·종목명·목표비중%·여백), 줄이 바뀌면 1열부터 다시 시작.
chk('첫 바구니(게임)는 1·2·3열(종목·종목명·목표비중)',
    [BMG[0].tickerCol, BMG[0].nameCol, BMG[0].weightCol], [1, 2, 3]);
chk('둘째 바구니(금융)는 여백 한 칸 건너 5·6·7열', [BMG[1].tickerCol, BMG[1].nameCol, BMG[1].weightCol], [5, 6, 7]);
chk('셋째 바구니(리츠)는 9·10·11열', [BMG[2].tickerCol, BMG[2].nameCol, BMG[2].weightCol], [9, 10, 11]);
chk('넷째 바구니(방산)는 줄이 바뀌어 다시 1·2·3열', [BMG[3].tickerCol, BMG[3].nameCol, BMG[3].weightCol], [1, 2, 3]);
chk('다섯째 바구니(테크)는 5·6·7열', [BMG[4].tickerCol, BMG[4].nameCol, BMG[4].weightCol], [5, 6, 7]);

// 세로(행) 배치 — 첫 줄은 게임(2종목)이 가장 커서 그 높이에 맞춰 dataStartRow/sumRow가 정해진다.
chk('첫 줄: titleRow 1 · headRow 2 · dataStartRow 3', [BMG[0].titleRow, BMG[0].headRow, BMG[0].dataStartRow], [1, 2, 3]);
chk('첫 줄 sumRow는 가장 큰 바구니(게임, 2종목) 기준 — 3+2=5행', BMG[0].sumRow, 5);
chk('첫 줄 모든 바구니가 같은 sumRow를 공유한다', [BMG[1].sumRow, BMG[2].sumRow], [5, 5]);
chk('둘째 줄은 첫 줄 sumRow(5) 다음 빈 행(BMAP_ROW_GAP=2)만큼 띄우고 시작 — titleRow 8',
    BMG[3].titleRow, 8);
chk('둘째 줄 dataStartRow는 titleRow+2, sumRow는 그 위에 2종목(방산·테크)만큼', [BMG[3].dataStartRow, BMG[3].sumRow], [10, 12]);

chk('열 1 → A', columnToLetter_(1), 'A');
chk('열 2 → B', columnToLetter_(2), 'B');
chk('열 11 → K (셋째 블록 목표비중열)', columnToLetter_(11), 'K');
chk('열 26 → Z, 27 → AA (두 자리 경계)', [columnToLetter_(26), columnToLetter_(27)], ['Z', 'AA']);

// ───────────────────────────────── ⑩ 리스크 지표 — 변동성·샤프·소르티노·MDD
console.log('\n⑩ riskMetrics_ / riskRegimeOf_ — 지어내지 않고, drawdownSeries_를 재사용하는가');

chk('표본 2개 미만이면 전부 null (표준편차를 정의할 수 없다)',
    riskMetrics_([0.01], 252, 0),
    { n: 1, avgDaily: null, volAnnual: null, sharpeAnnual: null, sortinoAnnual: null, mdd: null });
chk('표본이 아예 없어도 죽지 않고 null', riskMetrics_([], 252, 0).volAnnual, null);
chk('null·undefined가 섞여도 표본에서 제외될 뿐 죽지 않는다',
    riskMetrics_([0.01, null, 0.02, undefined, -0.01], 252, 0).n, 3);

// 손으로 계산 가능한 단순한 수열로 대조 검증 (매일 +1%, −1% 반복 4일)
const RM1 = riskMetrics_([0.01, -0.01, 0.01, -0.01], 252, 0);
const meanExpect = 0;                                          // 평균 0
const varExpect = ((0.01 - 0) ** 2 * 2 + (-0.01 - 0) ** 2 * 2) / 3;  // 표본분산(n−1=3)
chk('평균 수익률이 손계산과 일치', RM1.avgDaily, meanExpect, 1e-12);
chk('연율화 변동성 = std × √252 (표본분산, n−1)',
    RM1.volAnnual, Math.sqrt(varExpect) * Math.sqrt(252), 1e-9);
chk('무위험수익률 0이면 샤프 = (평균/표준편차) × √252',
    RM1.sharpeAnnual, (meanExpect / Math.sqrt(varExpect)) * Math.sqrt(252), 1e-9);

// 전부 양수면 하방편차가 0 → 소르티노는 무한대가 아니라 null (0으로 나누지 않는다)
chk('하락일이 하나도 없으면 소르티노는 null (0으로 나누지 않는다)',
    riskMetrics_([0.01, 0.02, 0.005], 252, 0).sortinoAnnual, null);
// 하락일이 정확히 1개면 표본분산을 못 구하므로(n−1=0) 그 값 자체를 분산으로 쓴다는 규칙 확인
chk('하락일이 1개뿐이면 그 값의 제곱을 그대로 하방분산으로 쓴다 (n−1=0 회피)',
    riskMetrics_([0.01, -0.02, 0.01], 252, 0).sortinoAnnual !== null, true);

// MDD는 drawdownSeries_를 그대로 재사용하는지 — 같은 수열로 직접 비교
const seq = [0.10, -0.20, 0.05, -0.10];
const ddDirect = drawdownSeries_(seq).reduce((m, x) => Math.min(m, x.dd), 0);
chk('★ riskMetrics_의 mdd가 drawdownSeries_ 직접 계산과 정확히 같다 (계산은 한 곳에서만)',
    riskMetrics_(seq, 252, 0).mdd, ddDirect, 1e-12);

chk('무위험수익률을 올리면 샤프가 낮아진다 (같은 수익률이라도 기준이 높아지면 초과수익이 준다)',
    riskMetrics_([0.001, 0.002, -0.001, 0.0015, 0.0005], 252, 0.05).sharpeAnnual <
    riskMetrics_([0.001, 0.002, -0.001, 0.0015, 0.0005], 252, 0).sharpeAnnual, true);

console.log('\n⑪ riskRegimeOf_ — 문턱값 경계가 정확한가');
chk('데이터 없으면(null) 판정불가 — 0%로 지어내지 않는다', riskRegimeOf_(null), '판정불가(데이터없음)');
chk('드로다운 0%는 정상', riskRegimeOf_(0), '정상');
chk('−4.9%는 정상 (경계 바로 안쪽)', riskRegimeOf_(-4.9), '정상');
chk('−5.0%는 주의로 넘어간다 (경계값 자체는 다음 구간)', riskRegimeOf_(-5.0), '주의');
chk('−14.9%는 주의', riskRegimeOf_(-14.9), '주의');
chk('−15.0%는 경고', riskRegimeOf_(-15.0), '경고');
chk('−24.9%는 경고', riskRegimeOf_(-24.9), '경고');
chk('−25.0%는 심각', riskRegimeOf_(-25.0), '심각');
chk('−50%도 심각 (하한 없음)', riskRegimeOf_(-50), '심각');

// ───────────────────────────────── ⑫ 기여도 — ARK식 상위·하위 표, 계산은 한 곳에서만
console.log('\n⑫ contributionTable_ — 실현+미실현을 NAV로 나눌 뿐, 새 계산이 없는가');

chk('NAV가 없거나(null) 0 이하면 빈 결과 (0으로 나누지 않는다)',
    [contributionTable_([{ ticker: 'A', realized: 100, unrealized: 0 }], null, 5),
     contributionTable_([{ ticker: 'A', realized: 100, unrealized: 0 }], 0, 5),
     contributionTable_([{ ticker: 'A', realized: 100, unrealized: 0 }], -100, 5)]
      .every(r => r.rows.length === 0 && r.top.length === 0 && r.bottom.length === 0), true);
chk('종목이 없으면 빈 결과', contributionTable_([], 1000000, 5).rows.length, 0);

const CT1 = contributionTable_([
  { ticker: 'A', realized: 100000, unrealized: 400000 },   // pnl 500,000
  { ticker: 'B', realized: -50000, unrealized: -150000 },  // pnl -200,000
  { ticker: 'C', realized: 0, unrealized: 300000 },
  { ticker: 'D', realized: null, unrealized: undefined },  // null·undefined는 0 취급
], 10000000, 5);
chk('기여도% = (실현+미실현)/NAV*100 — 손계산과 일치',
    CT1.rows.find(r => r.ticker === 'A').contributionPct, 5, 1e-9);
chk('null·undefined 실현·미실현은 0으로 취급 (지어내지 않되, 없는 건 0으로 다룬다)',
    CT1.rows.find(r => r.ticker === 'D').pnl, 0);
chk('상위 1위는 기여도가 가장 큰 종목', CT1.top[0].ticker, 'A');
chk('하위 1위(최악)는 기여도가 가장 작은 종목', CT1.bottom[0].ticker, 'B');
chk('상위는 내림차순으로 정렬된다', CT1.top.map(r => r.contributionPct),
    [...CT1.top.map(r => r.contributionPct)].sort((a, b) => b - a));
chk('하위는 최악부터(오름차순) 정렬된다', CT1.bottom.map(r => r.contributionPct),
    [...CT1.bottom.map(r => r.contributionPct)].sort((a, b) => a - b));

const CT2 = contributionTable_([
  { ticker: 'X', realized: 10, unrealized: 0 },
  { ticker: 'Y', realized: -10, unrealized: 0 },
  { ticker: 'Z', realized: 5, unrealized: 0 },
], 1000, 5);
chk('topN보다 종목이 적으면 top·bottom이 있는 만큼만 (억지로 5개를 채우지 않는다)',
    [CT2.top.length, CT2.bottom.length], [3, 3]);
chk('종목이 topN보다 적으면 상위·하위가 서로 겹칠 수 있다(같은 종목 집합, 순서만 반대)',
    CT2.top.map(r => r.ticker).sort(), CT2.bottom.map(r => r.ticker).sort());

// ───────────────────────────────── ⑨ 50일 이동평균 (task #119) — 0으로 둔갑하지 않는가
console.log('\n⑨ 50일선 — closes가 비면 실패지 0이 아니다');
chk('정상 — 종가 평균을 계산한다',
    ma50_([10, 20, 30]).ma, 20, 1e-9);
chk('정상 — n은 실제로 쓴 개수', ma50_([10, 20, 30]).n, 3);
chk('정상 — ok=true', ma50_([10, 20, 30]).ok, true);
chk('창(window)보다 데이터가 많으면 최근 것만 쓴다',
    ma50_([100, 100, 100, 10, 20, 30], 3).ma, 20, 1e-9);
chk('창보다 적어도 있는 만큼만 쓴다(억지로 50개를 채우지 않는다)',
    ma50_([10, 20, 30], 50).n, 3);
chk('빈 배열 → ok=false (실패지 0이 아니다)', ma50_([]).ok, false);
chk('빈 배열 → ma는 null', ma50_([]).ma, null);
chk('closes가 없어도(undefined) 죽지 않고 실패로 처리', ma50_(undefined).ok, false);
chk('0·음수·문자열 섞인 배열은 유효한 값만 걸러 쓴다',
    ma50_([10, 0, -5, 'NaN', 30]).n, 2);   // 10, 30만 유효

chk('여력(%) = (가격/50일선-1)*100 — 대시보드 ST.mo와 같은 정의',
    momentumVsMa50_(110, 100), 10, 1e-9);
chk('가격이 50일선보다 낮으면 음수', momentumVsMa50_(90, 100), -10, 1e-9);
chk('50일선이 없으면(null) 계산하지 않고 null', momentumVsMa50_(100, null), null);
chk('가격이 없으면(null) 계산하지 않고 null', momentumVsMa50_(null, 100), null);
chk('50일선이 0이면(있을 수 없지만) 0으로 나누지 않고 null', momentumVsMa50_(100, 0), null);

// ───────────────────────────────── ⑩ 매력도 (task 2026-09-02) — 규칙표대로 강등·승격되는가
console.log('\n⑩ 매력도 — attractivenessOf_() 규칙표');
chk('미채점(빈 점수)는 평가불가', attractivenessOf_('', '미채점', '', '', ''), '평가불가');
chk('점수 8.5 이상·신뢰도 높음·건전성 A → S', attractivenessOf_(8.7, '중립 상단', 'A', 0.9, null), 'S');
chk('점수 7.0·신뢰도 높음·건전성 B → A', attractivenessOf_(7.2, '중립', 'B', 0.8, null), 'A');
chk('고위험 투기 판정이면 점수가 높아도 C 상한', attractivenessOf_(9.0, '고위험 투기', 'A', 0.9, null), 'C');
chk('신뢰도 0.5 미만이면 한 단계 강등 (A→B)', attractivenessOf_(7.2, '중립', 'B', 0.4, null), 'B');
chk('건전성 D면 한 단계 강등 (A→B)', attractivenessOf_(7.2, '중립', 'D', 0.8, null), 'B');
chk('신뢰도·건전성 둘 다 걸리면 두 단계 강등 (A→C)', attractivenessOf_(7.2, '중립', 'F', 0.3, null), 'C');
chk('여력 -20% 이하면 한 단계 강등 (B→C)', attractivenessOf_(6.2, '중립', 'B', 0.8, -25), 'C');
chk('여력 +30% 이상·신뢰도 충분·비고위험이면 한 단계 승격 (B→A)', attractivenessOf_(6.2, '중립', 'B', 0.8, 35), 'A');
chk('등급은 S를 넘어 올라가지 않는다', attractivenessOf_(9.5, '중립 상단', 'A', 0.95, 50), 'S');
chk('등급은 D 아래로 안 내려간다', attractivenessOf_(3.0, '고위험 투기', 'F', 0.2, -30), 'D');
chk('건전성 공란(업종상 부적용)은 강등 사유가 아니다', attractivenessOf_(7.2, '중립', '', 0.8, null), 'A');
chk('매력도+매매기간성향 표시 — 판단보류는 괄호 생략', attractivenessLabel_('B', '판단보류'), 'B');
chk('매력도+매매기간성향 표시 — 그 외는 괄호 병기', attractivenessLabel_('B', '장기보유형'), 'B(장기보유형)');

// ───────────────────────────────── ⑬ 절대금액 자본계획 (2026-09-11) — capitalPlan_()
console.log('\n⑬ 자본계획 — capitalPlan_() : 뺄셈·나눗셈·정렬뿐인가, 임계값이 없는가');
const CP = capitalPlan_([
  { ticker: 'AAPL', plan: 10000000, invested: 4229097.5, style: '가치' },   // 집행중 42.3%
  { ticker: 'ATI',  plan: 1000000,  invested: 1386385,   style: '트레이딩' }, // 계획도달(초과 386,385)
  { ticker: 'PLTR', plan: 5000000,  invested: 0,         style: '트레이딩' }, // 미집행
  { ticker: 'ZZZ',  plan: null,     invested: 700000,    style: '' },        // 계획없음(보유만)
  { ticker: 'PTC',  plan: 0,        invested: 0,         style: '가치' },     // 0 = 계획없음
], 3000000);
const byT = {}; CP.rows.forEach(r => byT[r.ticker] = r);
chk('AAPL 부족금액 = 10,000,000 - 4,229,097.5', byT.AAPL.gap, 5770902.5, 1e-6);
chk('AAPL 달성률 42.3% (소수 첫째자리)', byT.AAPL.pct, 42.3);
chk('AAPL 상태 집행중', byT.AAPL.state, '집행중');
chk('ATI 초과분은 부족금액 음수로 그대로 (지우거나 0으로 안 만듦)', byT.ATI.gap, -386385, 1e-6);
chk('ATI 상태 계획도달 (초과에 별도 임계값 없음)', byT.ATI.state, '계획도달');
chk('PLTR 상태 미집행', byT.PLTR.state, '미집행');
chk('계획이 null이면 계획없음 · 달성률 null', [byT.ZZZ.state, byT.ZZZ.pct], ['계획없음', null]);
chk('계획 0도 계획없음 (0 = 지금은 자본 안 붙임이라는 사람의 뜻)', byT.PTC.state, '계획없음');
chk('★ 정렬: 남은 집행액 큰 순 → AAPL(5,770,902) > PLTR(5,000,000) > ATI(음수), 그 뒤 계획없음(티커순 PTC, ZZZ)',
    CP.rows.map(r => r.ticker), ['AAPL', 'PLTR', 'ATI', 'PTC', 'ZZZ']);
chk('목표금액 합 = 계획 있는 3종목만 16,000,000', CP.total.plan, 16000000);
chk('투자누적 합 = 같은 3종목만 (ZZZ 700,000은 제외)', CP.total.invested, 5615482.5, 1e-6);
chk('★ 남은 집행액 = 부족>0만 합산 5,770,902.5+5,000,000 (ATI 초과분으로 상쇄하지 않음)',
    CP.total.remaining, 10770902.5, 1e-6);
chk('계획 초과분 합 386,385', CP.total.over, 386385, 1e-6);
chk('계획 밖 투자누적 = ZZZ 700,000', CP.total.unplannedInvested, 700000);
chk('현금 - 남은 집행액 = 3,000,000 - 10,770,902.5', CP.total.cashMinusRemaining, -7770902.5, 1e-6);
chk('상태별 종목수 미집행1·집행중1·계획도달1·계획없음2',
    [CP.total.nUnstarted, CP.total.nInProgress, CP.total.nReached, CP.total.nNoPlan], [1, 1, 1, 2]);
chk('투자스타일별 트레이딩 = ATI+PLTR (계획 6,000,000 · 누적 1,386,385 · 남은 5,000,000)',
    [CP.byStyle['트레이딩'].plan, CP.byStyle['트레이딩'].invested, CP.byStyle['트레이딩'].remaining],
    [6000000, 1386385, 5000000]);
chk('투자스타일별 가치 = AAPL만 (PTC는 계획없음이라 집계 제외)', CP.byStyle['가치'].n, 1);
chk('현금이 null이면 현금 비교도 null (지어내지 않음)', capitalPlan_([], null).total.cashMinusRemaining, null);
chk('빈 입력이면 빈 결과, 합계 0, 달성률 null', [capitalPlan_([], 0).rows.length, capitalPlan_([], 0).total.pct], [0, null]);

console.log('\n' + '='.repeat(60));
console.log(`  OK ${OK} · NG ${NG}`);
process.exit(NG ? 1 : 0);


