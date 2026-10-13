/**
 * ARK 포트폴리오 빌더 v3 — 미국주식 GAS
 * 최초 작성 2026-06-12 (Cowork) · v3 = ARKX 포함(2026-09-08~) | 데이터 출처: ark-funds.com 공식 Holdings PDF
 * 데이터 기준일: ARK_DATA[code].asOf 참조 (파일마다 다름 — 상단 안내문에 표시)
 *
 * v2 추가 기능 (주간 갱신 워크플로):
 *  - ARK_스냅샷(숨김 탭): 실행 시점의 비중을 저장 → 다음 실행 때 비교 기준
 *  - ARK_변동 탭: 직전 스냅샷 대비 신규 편입 / 제외 / 비중 증감(±0.05%p 이상)
 *  - 펀드별 탭·ARK_요약에 Δ(%p) 컬럼 추가
 *
 * 사용법:
 *  1. Apps Script에 전체 붙여넣기 (자동 번역 주의: 메모장에서 복사)
 *  2. buildArkTabs 실행
 *  3. 첫 실행은 비교 기준이 없어 Δ가 비어 있음. 스냅샷만 저장됨.
 *  4. 다음 주 새 Holdings PDF로 재생성한 스크립트로 교체 → 재실행하면 변동 표시
 */

const ARK_SNAP_SHEET = "ARK_스냅샷";

const ARK_DATA = __DATA__;
const ARK_FUND_ORDER = ["ARKK","ARKW","ARKG","ARKF","ARKQ","ARKX","ARKVX"].filter(c => ARK_DATA[c]);  // 2026-09-08: ARKX 추가, 데이터에 없는 펀드는 건너뜀

function buildArkTabs() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const prev = readSnapshot_(ss);
  ARK_FUND_ORDER.forEach(code => buildFundSheet_(ss, code, prev));
  buildSummarySheet_(ss, prev);
  buildChangesSheet_(ss, prev);
  writeSnapshot_(ss);
  ss.toast(prev ? "갱신 완료: ARK_변동 탭에서 직전 대비 변화를 확인하세요"
                : "최초 실행 완료: 스냅샷 저장됨. 다음 갱신부터 변동이 표시됩니다", "ARK 포트폴리오 빌더 v3", 8);
}

function key_(h) { return h[2] || h[1]; }

function getOrReset_(ss, name) {
  let sh = ss.getSheetByName(name);
  if (sh) { sh.clear(); sh.getDataRange().clearFormat(); }
  else sh = ss.insertSheet(name);
  return sh;
}

// ---------- 스냅샷 ----------
function readSnapshot_(ss) {
  const sh = ss.getSheetByName(ARK_SNAP_SHEET);
  if (!sh || sh.getLastRow() < 2) return null;
  const vals = sh.getRange(2, 1, sh.getLastRow() - 1, 5).getValues();
  const data = {}, asOf = {};
  vals.forEach(r => {
    const fund = r[0];
    if (!data[fund]) data[fund] = {};
    data[fund][r[1]] = { name: r[2], w: Number(r[3]) };
    asOf[fund] = r[4];
  });
  return { data: data, asOf: asOf };
}

function writeSnapshot_(ss) {
  let sh = ss.getSheetByName(ARK_SNAP_SHEET);
  if (sh) sh.clear(); else sh = ss.insertSheet(ARK_SNAP_SHEET);
  const rows = [["fund","key","name","weight","asOf"]];
  ARK_FUND_ORDER.forEach(code =>
    ARK_DATA[code].holdings.forEach(h =>
      rows.push([code, key_(h), h[1], h[6], ARK_DATA[code].asOf])));
  sh.getRange(1, 1, rows.length, 5).setValues(rows);
  sh.hideSheet();
}

// ---------- 펀드별 탭 ----------
function buildFundSheet_(ss, code, prev) {
  const fd = ARK_DATA[code];
  const sh = getOrReset_(ss, "ARK_" + code);
  const isVx = code === "ARKVX";
  const old = prev && prev.data[code] ? prev.data[code] : null;
  const prevAsOf = prev && prev.asOf[code] ? prev.asOf[code] : null;

  sh.getRange(1, 1).setValue(code + " — " + fd.fullName + "  (기준일: " + fd.asOf +
      (prevAsOf ? " | 비교: " + prevAsOf : "") + ", 출처: ark-funds.com)")
    .setFontWeight("bold").setFontSize(11);

  const header = isVx
    ? ["순위","종목명","Ticker","CUSIP","비중(%)","Δ(%p)","구분"]
    : ["순위","종목명","Ticker","CUSIP","보유주수","평가액($)","비중(%)","Δ(%p)"];
  sh.getRange(3, 1, 1, header.length).setValues([header])
    .setFontWeight("bold").setBackground("#1a73e8").setFontColor("#ffffff");

  const rows = fd.holdings.map(h => {
    let delta = "";
    if (old) {
      const k = key_(h);
      delta = (k in old) ? Math.round((h[6] - old[k].w) * 100) / 100 : "신규";
    }
    return isVx
      ? [h[0], h[1], h[2], h[3], h[6], delta, h[2] ? "상장" : "비상장/기타"]
      : [h[0], h[1], h[2], h[3], h[4], h[5], h[6], delta];
  });
  sh.getRange(4, 1, rows.length, header.length).setValues(rows);

  const wCol = isVx ? 5 : 7;
  if (!isVx) {
    sh.getRange(4, 5, rows.length, 1).setNumberFormat("#,##0");
    sh.getRange(4, 6, rows.length, 1).setNumberFormat("$#,##0.00");
  }
  sh.getRange(4, wCol, rows.length, 1).setNumberFormat('0.00"%"');
  sh.getRange(4, wCol + 1, rows.length, 1).setNumberFormat('+0.00;-0.00;0.00');
  sh.setFrozenRows(3);
  sh.autoResizeColumns(1, header.length);

  const totW = fd.holdings.reduce((s, h) => s + h[6], 0);
  const last = 4 + rows.length;
  sh.getRange(last, 2).setValue("합계 (" + rows.length + "종목)").setFontWeight("bold");
  sh.getRange(last, wCol).setValue(totW).setNumberFormat('0.00"%"').setFontWeight("bold");
}

// ---------- 요약 탭 ----------
function buildSummarySheet_(ss, prev) {
  const sh = getOrReset_(ss, "ARK_요약");
  sh.getRange(1, 1).setValue("ARK 6개 펀드 교차분석 — 2개 이상 펀드에 중복 편입된 종목")
    .setFontWeight("bold").setFontSize(12);
  sh.getRange(2, 1).setValue("기준일: " + ARK_FUND_ORDER.map(c => c + " " + ARK_DATA[c].asOf).join(" · ") + " | 출처: ark-funds.com | Δ는 직전 스냅샷 대비 비중 합계 증감(%p)");  // 2026-09-08: 날짜를 박지 않고 데이터에서 읽는다

  const map = {};
  ARK_FUND_ORDER.forEach(code => {
    ARK_DATA[code].holdings.forEach(h => {
      const key = key_(h);
      if (!map[key]) map[key] = { name: h[1], ticker: h[2], w: {}, cnt: 0, sum: 0 };
      map[key].w[code] = h[6];
      map[key].cnt++;
      map[key].sum += h[6];
    });
  });

  // 직전 스냅샷의 종목별 비중 합계
  const prevSum = {};
  if (prev) {
    ARK_FUND_ORDER.forEach(code => {
      const old = prev.data[code] || {};
      Object.keys(old).forEach(k => { prevSum[k] = (prevSum[k] || 0) + old[k].w; });
    });
  }

  const items = Object.values(map).filter(x => x.cnt >= 2)
    .sort((a, b) => b.cnt - a.cnt || b.sum - a.sum);

  const header = ["Ticker","종목명","편입 펀드 수"].concat(ARK_FUND_ORDER)
    .concat(["비중 합계","Δ합계(%p)","최대 비중 펀드"]);
  sh.getRange(4, 1, 1, header.length).setValues([header])
    .setFontWeight("bold").setBackground("#0b5394").setFontColor("#ffffff");

  const rows = items.map(x => {
    let maxF = "", maxW = -1;
    ARK_FUND_ORDER.forEach(c => { if ((x.w[c] || 0) > maxW) { maxW = x.w[c] || 0; maxF = c; } });
    const k = x.ticker || x.name;
    let dlt = "";
    if (prev) dlt = (k in prevSum) ? Math.round((x.sum - prevSum[k]) * 100) / 100 : "신규";
    return [x.ticker, x.name, x.cnt]
      .concat(ARK_FUND_ORDER.map(c => x.w[c] !== undefined ? x.w[c] : ""))
      .concat([x.sum, dlt, maxF + " (" + maxW.toFixed(2) + "%)"]);
  });
  sh.getRange(5, 1, rows.length, header.length).setValues(rows);
  sh.getRange(5, 4, rows.length, 7).setNumberFormat('0.00"%"');
  sh.getRange(5, 11, rows.length, 1).setNumberFormat('+0.00;-0.00;0.00');
  sh.setFrozenRows(4);
  sh.autoResizeColumns(1, header.length);

  const rules = sh.getConditionalFormatRules();
  rules.push(SpreadsheetApp.newConditionalFormatRule()
    .setGradientMaxpoint("#34a853").setGradientMinpoint("#ffffff")
    .setRanges([sh.getRange(5, 3, rows.length, 1)]).build());
  sh.setConditionalFormatRules(rules);
}

// ---------- 변동 탭 ----------
function buildChangesSheet_(ss, prev) {
  const sh = getOrReset_(ss, "ARK_변동");
  sh.getRange(1, 1).setValue("ARK 변동 리포트 — 직전 스냅샷 대비 (신규 편입 / 제외 / ±0.05%p 이상 비중 변화)")
    .setFontWeight("bold").setFontSize(12);

  if (!prev) {
    sh.getRange(3, 1).setValue("첫 실행: 비교 기준 스냅샷이 없습니다. 이번 실행으로 스냅샷이 저장되었으니, 다음 갱신 실행부터 변동이 여기에 표시됩니다.");
    return;
  }

  const catOrder = { "신규 편입": 0, "제외": 1, "비중 증가": 2, "비중 감소": 3 };
  const rows = [];
  ARK_FUND_ORDER.forEach(code => {
    const old = prev.data[code];
    if (!old) return;
    const cur = {};
    ARK_DATA[code].holdings.forEach(h => {
      const k = key_(h);
      cur[k] = true;
      if (!(k in old)) {
        rows.push([code, "신규 편입", h[2], h[1], "", h[6], ""]);
      } else {
        const dlt = Math.round((h[6] - old[k].w) * 100) / 100;
        if (Math.abs(dlt) >= 0.05)
          rows.push([code, dlt > 0 ? "비중 증가" : "비중 감소", h[2], h[1], old[k].w, h[6], dlt]);
      }
    });
    Object.keys(old).forEach(k => {
      if (!cur[k]) rows.push([code, "제외", "", old[k].name, old[k].w, "", ""]);
    });
  });

  rows.sort((a, b) =>
    ARK_FUND_ORDER.indexOf(a[0]) - ARK_FUND_ORDER.indexOf(b[0]) ||
    catOrder[a[1]] - catOrder[b[1]] ||
    Math.abs(b[6] || b[4] || 0) - Math.abs(a[6] || a[4] || 0));

  sh.getRange(2, 1).setValue("비교 기준: " + ARK_FUND_ORDER.map(c => c + " " + (prev.asOf[c] || "-")).join(" · ") +
    " → 현재: " + ARK_FUND_ORDER.map(c => ARK_DATA[c].asOf).join(" · "));

  const header = ["펀드","구분","Ticker","종목명","이전 비중(%)","현재 비중(%)","Δ(%p)"];
  sh.getRange(4, 1, 1, header.length).setValues([header])
    .setFontWeight("bold").setBackground("#b45309").setFontColor("#ffffff");

  if (rows.length === 0) {
    sh.getRange(5, 1).setValue("직전 스냅샷과 동일 — 변동 없음");
  } else {
    sh.getRange(5, 1, rows.length, header.length).setValues(rows);
    sh.getRange(5, 5, rows.length, 2).setNumberFormat('0.00"%"');
    sh.getRange(5, 7, rows.length, 1).setNumberFormat('+0.00;-0.00;0.00');
    // 구분 색상
    const colors = { "신규 편입": "#d9ead3", "제외": "#f4cccc", "비중 증가": "#d0e0e3", "비중 감소": "#fff2cc" };
    rows.forEach((r, i) => sh.getRange(5 + i, 2).setBackground(colors[r[1]] || null));
  }
  sh.setFrozenRows(4);
  sh.autoResizeColumns(1, header.length);
}
