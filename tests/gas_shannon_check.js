// GAS v6.5 섀넌 리밸런싱 순수 함수 검사 — tests/test_gas_v6.py가 node로 부른다. 인자: <v6.5 gs>
const fs=require('fs');
const s=fs.readFileSync(process.argv[2],'utf8'); eval(s.slice(0,s.indexOf('/* ───────── 시트')));
let ok=0,ng=0;const chk=(n,c)=>{console.log((c?'OK ':'NG ')+n);c?ok++:ng++};
chk('첫 평일: 2026-11-02(월)', shIsFirstWeekday_('2026-11-02')===true);
chk('첫 평일 아님: 2026-11-01(일)', shIsFirstWeekday_('2026-11-01')===false);
chk('첫 평일: 2026-10-01(목)', shIsFirstWeekday_('2026-10-01')===true&&shIsFirstWeekday_('2026-10-02')===false);
const ser=[{d:'2026-09-01',c:100},{d:'2026-09-30',c:110},{d:'2026-10-01',c:110},{d:'2026-10-09',c:99}];
const mv=shMonthMoves_(ser,'2026-10');
chk('이번 달 -10%', mv.thisMonth.pct===-10);
chk('지난달 +10%', mv.lastMonth.pct===10);
chk('1월의 지난달=전년 12월', shMonthMoves_([{d:'2025-12-01',c:10},{d:'2025-12-31',c:12}],'2026-01').lastMonth.pct===20);
const tx=[{date:'2026-10-01',kind:'BUY',ticker:'aapl',qty:2,price:100,fee:1,fx:1300},
          {date:'2026-09-30',kind:'BUY',ticker:'AAPL',qty:9,price:100,fee:0,fx:1300},
          {date:'2026-10-05',kind:'SELL',ticker:'AAPL',qty:1,price:110,fee:1,fx:1300},
          {date:'2026-10-06',kind:'DIV',ticker:'AAPL',qty:0,price:2,fee:0,fx:1300}];
const sc=shSleeveCash_(1000000,tx,'AAPL','2026-10-01');
chk('슬리브 현금: 시작일 이전 거래 제외 · 매수/매도/배당 반영', Math.abs(sc.cash-(1000000-201*1300+109*1300+2*1300))<1e-6&&sc.n===3);
// 50:50, 주식 1,200,000 / 현금 800,000 → 주식 60% (+10%p)
const base={ratio:50,stockVal:1200000,cash:800000,priceKrw:100000,lot:1,band:5,urgent:15,feePct:0.25,regular:true,killHold:false};
let d=shDecide_(base);
chk('정기일 · 이탈 +10%p → 매도(현금화) 2주', d.drift===10&&d.now.action==='매도(현금화)'&&d.now.qty===2&&d.now.amount===200000);
d=shDecide_(Object.assign({},base,{regular:false}));
chk('정기일 아님 · 10%p < 긴급 15%p → 유지, 정기일이면 매도', d.now.action==='유지'&&/^매도/.test(d.ifRegular.action));
d=shDecide_(Object.assign({},base,{stockVal:600000,cash:1400000}));
chk('주식 30% → 매수 4주', d.now.action==='매수'&&d.now.qty===4);
d=shDecide_(Object.assign({},base,{stockVal:600000,cash:1400000,killHold:true}));
chk('킬 발동 → 매수 보류', d.now.action==='매수 보류(킬 발동)');
d=shDecide_(Object.assign({},base,{ratio:100,stockVal:0,cash:20000,priceKrw:10000}));
chk('매수는 수수료 포함 슬리브 현금 한도까지(2주→1주)', d.now.action==='매수'&&d.now.qty===1);
d=shDecide_(Object.assign({},base,{stockVal:1040000,cash:960000}));
chk('이탈 2%p < 밴드 → 유지', d.now.action==='유지');
d=shDecide_(Object.assign({},base,{lot:100,stockVal:1200000,cash:800000}));
chk('로트 100주 → 최소 단위 미만이면 유지', d.now.action==='유지'&&/최소 단위/.test(d.reason));
chk('가격 없음 → 확인 불가', shDecide_(Object.assign({},base,{priceKrw:null})).now.action==='확인 불가');
chk('슬리브 0 → 확인 불가', shDecide_(Object.assign({},base,{stockVal:0,cash:0})).now.action==='확인 불가');
const pick=shPickDefault_([{ticker:'A',score:9,core:'대기'},{ticker:'B',score:8,core:'편입'},{ticker:'C',score:7,core:'보유'},{ticker:'D',score:NaN,core:'편입'}],3,['편입','보유']);
chk('기본 종목: 코어 먼저, 모자라면 점수순', pick.join()==='B,C,A');
const csv='﻿ticker,timestamp,open,high,low,close,adj_close,volume\nAAPL,2026-10-02,1,1,1,10,9.5,1\nMSFT,2026-10-02,1,1,1,20,20,1\nAAPL,2026-10-01,1,1,1,11,,1\n';
const hh=shParseHistory_(csv,['AAPL']);
chk('이력: 원하는 티커만 · 날짜순 · adj 우선(없으면 close)', hh.AAPL.length===2&&hh.AAPL[0].c===11&&hh.AAPL[1].c===9.5&&!hh.MSFT);
console.log(`ok ${ok} ng ${ng}`); process.exit(ng?1:0);
